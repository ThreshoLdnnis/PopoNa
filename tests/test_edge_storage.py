"""Exercise the packaged EdgeOne adapter without credentials or network access."""
import base64
from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

from server.errors import ApiError


source = Path(__file__).resolve().parents[1] / "deploy" / "edgeone" / "persistence.py"
spec = spec_from_file_location("server.persistence", source)
edge = module_from_spec(spec)
spec.loader.exec_module(edge)


def encode(raw):
    return base64.b64encode(zlib.compress(raw)).decode("ascii")


class Makers:
    """In-process HTTPSConnection double implementing the version check in schema.sql."""

    def __init__(self):
        self.calls = []
        self.state = {"version": 0, "snapshot": None}
        self.reply = None
        self.closed = 0

    def connect(self, host, port, timeout):
        self.destination = (host, port, timeout)
        return self

    def request(self, method, path, body, headers):
        self.calls.append((method, path, json.loads(body), headers))

    def getresponse(self):
        _, path, body, _ = self.calls[-1]
        if isinstance(self.reply, Exception):
            raise self.reply
        if self.reply is not None:
            status, raw = self.reply
        elif path.endswith("/popona_load"):
            status, raw = 200, json.dumps(self.state).encode()
        else:
            assert path.endswith("/popona_save")
            saved = self.state["version"] == body["expected_version"]
            if saved:
                self.state = dict(version=self.state["version"] + 1, snapshot=body["new_snapshot"])
            status, raw = 200, json.dumps(dict(saved=saved, version=self.state["version"])).encode()
        return SimpleNamespace(status=status, read=BytesIO(raw).read)

    def close(self):
        self.closed += 1


class EdgeStorageTests(unittest.TestCase):
    def setUp(self):
        self.remote = Makers()
        self.config = {"MY_PG_URL": "https://db.example.invalid/rest/v1/",
                       "MY_PG_SECRET_KEY": "sk_test_placeholder"}
        for mock in (patch.object(edge, "os", SimpleNamespace(environ=self.config)),
                     patch.object(edge.http.client, "HTTPSConnection", self.remote.connect)):
            mock.start()
            self.addCleanup(mock.stop)

    def database(self):
        instance = edge.Database.from_env()
        db = instance.open()
        self.addCleanup(db.close)
        return instance, db

    def error(self, fn, code="database_unavailable", status=503):
        with self.assertRaises(ApiError) as raised:
            fn()
        self.assertEqual((raised.exception.code, raised.exception.status), (code, status))
        self.assertEqual(str(raised.exception), code)

    def test_opt_in_and_strict_endpoint(self):
        original = dict(self.config)
        self.config.clear()
        self.assertIsNone(edge.Database.from_env())
        for name, value in original.items():
            self.config.clear()
            self.config[name] = value
            self.error(edge.Database.from_env)
        self.config.update(original)
        for url in ("http://db.invalid", "https://", "https://name@example.invalid",
                    "https://db.invalid/?arg=1", "https://db.invalid:99999", "https://bad host"):
            self.config["MY_PG_URL"] = url
            self.error(edge.Database.from_env)
        self.assertEqual(self.remote.calls, [])
        for suffix in ("", "/", "/rest/v1", "/rest/v1/"):
            self.config["MY_PG_URL"] = "https://db.example.invalid:8443" + suffix
            instance, db = self.database()
            instance.commit(db)
            self.assertEqual(self.remote.destination, ("db.example.invalid", 8443, edge.TIMEOUT))
            self.assertEqual(self.remote.calls[-1], ("POST", "/rest/v1/rpc/popona_load", {}, {
                "apikey": original["MY_PG_SECRET_KEY"], "Authorization": "Bearer sk_test_placeholder",
                "Content-Type": "application/json", "Accept": "application/json",
            }))
        self.assertEqual(len(self.remote.calls), 4)

    def test_round_trip_all_tables_and_preserve_deleted_ids(self):
        instance, db = self.database()
        db.executescript("""
            INSERT INTO users VALUES(1, '甲方', 'hash1', 'user', 1), (2, '工坊', 'hash2', 'workshop', 2);
            INSERT INTO sessions VALUES ('token_digest', 1, 99);
            INSERT INTO workspaces VALUES (1, 3, '{"材料":"棉布"}', 15);
            INSERT INTO rate_limits VALUES ('design', 'site', 20, 1);
            INSERT INTO community_posts(owner, kind, code) VALUES (1,'denim','one'), (1,'toy','two');
            DELETE FROM community_posts WHERE id=2;
            INSERT INTO community_comments(post,owner,text,client_id) VALUES (1,2,'喜欢','message-id');
            INSERT INTO material_offers(owner,title,description,client_id) VALUES (1,'旧布','可用','offer-id');
            INSERT INTO workshop_requests(owner,kind,code,client_id) VALUES (1,'denim','abc','inquiry');
            INSERT INTO workshop_events(request,version,actor,status,note) VALUES (1,1,1,'submitted','请看图');
        """)
        instance.commit(db)
        _, path, body, _ = self.remote.calls[-1]
        self.assertEqual(path, "/rest/v1/rpc/popona_save")
        self.assertEqual(body, dict(expected_version=0, new_snapshot=self.remote.state["snapshot"]))
        raw = zlib.decompress(base64.b64decode(body["new_snapshot"])).decode()
        self.assertNotIn("CREATE TABLE", raw)
        tables = json.loads(raw)["tables"]
        self.assertEqual(len(tables), 10)
        second, other = self.database()
        self.assertIsNot(other, db)
        self.assertEqual(other.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertEqual(other.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(other.execute("SELECT * FROM users WHERE id=2").fetchone()["role"], "workshop")
        self.assertEqual(edge._dump(db, instance._schema), edge._dump(other, second._schema))
        other.execute("UPDATE users SET username=username")
        second.commit(other)
        self.assertEqual(len(self.remote.calls), 3)
        row = other.execute("INSERT INTO community_posts(owner,kind,code) VALUES (1,'toy','next')")
        self.assertEqual(row.lastrowid, 3)
        second.commit(other)
        other.execute("DELETE FROM sessions")
        second.commit(other)
        self.assertEqual(self.remote.state["version"], 3)
        self.assertEqual(self.remote.closed, len(self.remote.calls))

    def test_conflicting_writer_is_not_retried(self):
        a, first = self.database()
        b, second = self.database()
        first.execute("INSERT INTO users VALUES (1,'first','test','user',1)")
        second.execute("INSERT INTO users VALUES (1,'second','test','user',1)")
        a.commit(first)
        saved = dict(self.remote.state)
        self.error(lambda: b.commit(second), "conflict", 409)
        self.assertEqual(len(self.remote.calls), 4)
        self.assertEqual(self.remote.state, saved)
        self.error(lambda: b.commit(first))

    def test_no_write_after_rollback_but_counter_only_changes_survive(self):
        instance, db = self.database()
        db.execute("INSERT INTO users VALUES (1,'owner','test','user',1)")
        sql = "INSERT INTO community_posts(owner,kind,code) VALUES (1,'denim',?) ON CONFLICT DO NOTHING"
        db.execute(sql, ("first",))
        instance.commit(db)
        db.execute("BEGIN")
        db.execute(sql, ("second",))
        self.error(lambda: instance.commit(db))
        db.rollback()
        instance.commit(db)
        self.assertEqual(self.remote.state["version"], 1)
        db.execute(sql, ("first",))
        instance.commit(db)
        _, reopened = self.database()
        self.assertEqual(reopened.execute(sql, ("third",)).lastrowid, 3)

    def test_invalid_rows_or_tables_cannot_change_local_schema(self):
        instance, db = self.database()
        db.execute("INSERT INTO users VALUES (1,'名前','test','user',1)")
        db.execute("INSERT INTO community_posts(owner,kind,code) VALUES (1,'denim','one')")
        instance.commit(db)
        baseline = json.loads(zlib.decompress(base64.b64decode(self.remote.state["snapshot"])))
        cases = (
            {"unknown_table": []},
            {"users": []},  # foreign-key violation
            {"users": [[1, "broken"]]},
            {"users": [[1, "missing", "test", "unexpected_role", 1]]},
            {"users": [[True, "wrong_type", "test", "user", 1]]},
            {"users": [[1, None, "test", "user", 1]]},
            {"sqlite_sequence": [["community_posts", 0]]},
            {"sqlite_sequence": [["community_posts", 1], ["users", 3]]},
            {"sqlite_sequence": [["community_posts", 1], ["community_posts", 2]]},
        )
        for patch_data in cases:
            changed = deepcopy(baseline)
            changed["tables"].update(patch_data)
            self.remote.state["snapshot"] = encode(json.dumps(changed).encode())
            self.error(self.database)
        self.assertEqual(self.remote.state["version"], 1)

    def test_size_limits_corrupt_snapshots_and_bounded_inflate(self):
        for state in ({"version": 0}, {"version": True, "snapshot": None},
                      {"version": 0, "snapshot": "unexpected"}, {"version": 1, "snapshot": None}):
            self.remote.state = state
            self.error(self.database)
        compressed = zlib.compress(b"{}")
        for data in ("not-base64", encode(b"malformed"), encode(b"{}"),
                     base64.b64encode(compressed[:-1]).decode(),
                     base64.b64encode(compressed + compressed).decode()):
            self.remote.state = dict(version=1, snapshot=data)
            self.error(self.database)
        with patch.object(edge, "MAX_JSON", 1024):
            self.remote.state = dict(version=1, snapshot=encode(b"x" * 100_000))
            self.error(self.database)
        self.remote.state = dict(version=0, snapshot=None)
        instance, db = self.database()
        db.execute("INSERT INTO users VALUES(1,'user','test','user',1)")
        count = len(self.remote.calls)
        with patch.object(edge, "MAX_SNAPSHOT", 16):
            self.error(lambda: instance.commit(db))
            self.remote.state = dict(version=1, snapshot="A" * 20)
            self.error(self.database)
        self.assertEqual(len(self.remote.calls), count + 1)

    def test_upstream_errors_are_sanitized_and_never_replayed(self):
        instance, db = self.database()
        db.execute("INSERT INTO users VALUES (1,'owner','test','user',1)")
        for failure in (TimeoutError("private diagnostic"), (302, b"redirect"), (403, b"secret"),
                        (200, b"bad JSON"), (200, b"x" * 5000),
                        (200, b'{"saved":true,"version":8}'), (200, b'{"saved":1,"version":1}')):
            self.remote.reply = failure
            count = len(self.remote.calls)
            self.error(lambda: instance.commit(db))
            self.assertEqual(len(self.remote.calls), count + 1)
            self.assertEqual(self.remote.closed, len(self.remote.calls))
        self.remote.reply = (409, b"private conflict details")
        self.error(lambda: instance.commit(db), "conflict", 409)
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO sessions VALUES ('x', 99, 42)")
