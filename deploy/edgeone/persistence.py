"""Optional, per-request persistence for a small EdgeOne Makers deployment.

The database holds a single versioned, compressed JSON document. Only rows
cross the network. SQLite schema and SQL statements always come from this code.
"""
import base64
import hashlib
import http.client
import json
import os
import sqlite3
from urllib.parse import urlsplit
import zlib

from . import community, storage
from .errors import ApiError

MAX_SNAPSHOT = 8 * 1024 * 1024  # PostgreSQL octet_length, including base64
MAX_JSON = 16 * 1024 * 1024
TIMEOUT = 5


def _require(condition):
    if not condition:
        raise ApiError(503, "database_unavailable")


def _json(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _decode(snapshot):
    _require(isinstance(snapshot, str) and 0 < len(snapshot) <= MAX_SNAPSHOT)
    compressed = base64.b64decode(snapshot, validate=True)
    decoder = zlib.decompressobj()
    raw = decoder.decompress(compressed, MAX_JSON + 1)
    _require(len(raw) <= MAX_JSON and decoder.eof and not decoder.unused_data)
    data = json.loads(raw.decode("utf-8"))
    _require(isinstance(data, dict) and type(data.get("format")) is int and data["format"] == 1)
    return data.get("tables")


def _schema(db):
    # Enumerate only the fresh, locally created database, before importing
    # anything from the network. Keep the sequence table for the final step.
    db.executescript(storage.SCHEMA + "\n" + community.SCHEMA)
    tables = {}
    counters = set()
    for name, sql in db.execute("SELECT name, sql FROM sqlite_master WHERE type='table' ORDER BY rowid"):
        if name == "sqlite_sequence":
            continue
        if "AUTOINCREMENT" in sql.upper():
            counters.add(name)
        tables[name] = [
            (kind, not (required or primary))
            for _, _, kind, required, _, primary in db.execute(f'PRAGMA table_info("{name}")')
        ]
    tables["sqlite_sequence"] = [("TEXT", False), ("INTEGER", False)]
    return tables, counters


def _rows(records, fields):
    _require(isinstance(records, list))
    for row in records:
        _require(isinstance(row, list) and len(row) == len(fields))
        for value, (kind, nullable) in zip(row, fields):
            _require((value is None and nullable) or
                     (kind == "TEXT" and isinstance(value, str)) or
                     (kind == "INTEGER" and type(value) is int and -(2**63) <= value < 2**63))
        yield row


def _restore(db, schema, counters, records):
    _require(isinstance(records, dict) and records.keys() == schema.keys())
    with db:
        db.execute("BEGIN")
        for name, fields in schema.items():
            rows = _rows(records[name], fields)
            if name == "sqlite_sequence":
                # Explicit IDs advance the counters. Deleted rows may have
                # advanced them further, so restore their high-water marks.
                current = dict(db.execute("SELECT name, seq FROM sqlite_sequence"))
                rows = list(rows)
                saved = dict(rows)
                _require(len(saved) == len(rows) and saved.keys() <= counters)
                _require(all(seq >= 0 for seq in saved.values()))
                _require(all(saved.get(table, -1) >= seq for table, seq in current.items()))
                db.execute("DELETE FROM sqlite_sequence")
            placeholders = ",".join("?" for _ in fields)
            db.executemany(f'INSERT INTO "{name}" VALUES ({placeholders})', rows)


def _dump(db, schema):
    tables = {name: [tuple(row) for row in db.execute(f'SELECT * FROM "{name}" ORDER BY rowid')]
              for name in schema}
    raw = _json({"format": 1, "tables": tables})
    _require(len(raw) <= MAX_JSON)
    return raw


def _revision(db):
    # INSERT ... ON CONFLICT DO NOTHING can advance an AUTOINCREMENT counter
    # without incrementing total_changes. A read-only request needs neither a
    # second export of every row nor a network write.
    counters = tuple(tuple(row) for row in db.execute("SELECT name, seq FROM sqlite_sequence ORDER BY name"))
    return db.total_changes, counters


class Database:
    """Use a new instance per request and close the returned connection after commit."""

    @classmethod
    def from_env(cls):
        url = os.environ.get("MY_PG_URL", "").strip()
        key = os.environ.get("MY_PG_SECRET_KEY", "").strip()
        if not url and not key:
            return None
        _require(url and key)
        return cls(url, key)

    def __init__(self, url, key):
        _require(all(32 < ord(char) < 127 for char in url + key))
        try:
            parsed = urlsplit(url)
            _require(parsed.scheme == "https" and parsed.hostname and parsed.username is None
                     and not parsed.query and not parsed.fragment and "\\" not in url and parsed.port != 0)
            self._host, self._port = parsed.hostname, parsed.port
            self._prefix = parsed.path.rstrip("/").removesuffix("/rest/v1") + "/rest/v1/rpc/"
        except ValueError:
            raise ApiError(503, "database_unavailable") from None
        self._key = key
        self._db = None

    def _rpc(self, action, body):
        # HTTPSConnection neither follows redirects nor replays a failed POST.
        # Never include URLs, headers, RPC bodies or upstream errors in logs.
        try:
            conn = http.client.HTTPSConnection(self._host, self._port, timeout=TIMEOUT)
            try:
                conn.request("POST", self._prefix + action, _json(body), {
                    "apikey": self._key,
                    "Authorization": "Bearer " + self._key,
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                })
                response = conn.getresponse()
                if response.status == 409 and action == "popona_save":
                    raise ApiError(409, "conflict")
                _require(response.status == 200)
                limit = MAX_SNAPSHOT + 4096 if action == "popona_load" else 4096
                raw = response.read(limit + 1)
                _require(len(raw) <= limit)
            finally:
                conn.close()
            data = json.loads(raw.decode("utf-8"))
            _require(isinstance(data, dict) and type(data.get("version")) is int
                     and 0 <= data["version"] < 2**63)
            return data
        except (http.client.HTTPException, OSError, ValueError, RecursionError):
            raise ApiError(503, "database_unavailable") from None

    def open(self):
        response = self._rpc("popona_load", {})
        version = response["version"]
        _require("snapshot" in response and (response["snapshot"] is None) == (version == 0))
        db = storage.connect(":memory:")
        try:
            schema, counters = _schema(db)
            if version:
                _restore(db, schema, counters, _decode(response["snapshot"]))
            self._digest = hashlib.sha256(_dump(db, schema)).digest()
            self._revision = _revision(db)
            self._schema, self._version, self._db = schema, version, db
            return db
        except (ApiError, sqlite3.Error, zlib.error, ValueError, RecursionError, OverflowError):
            db.close()
            raise ApiError(503, "database_unavailable") from None

    def commit(self, db):
        _require(db is self._db and db is not None and not db.in_transaction)
        revision = _revision(db)
        if revision == self._revision:
            return
        raw = _dump(db, self._schema)
        digest = hashlib.sha256(raw).digest()
        if digest == self._digest:
            self._revision = revision
            return
        snapshot = base64.b64encode(zlib.compress(raw)).decode("ascii")
        _require(len(snapshot) <= MAX_SNAPSHOT)
        result = self._rpc("popona_save", {
            "expected_version": self._version, "new_snapshot": snapshot,
        })
        _require(type(result.get("saved")) is bool)
        if not result["saved"]:
            raise ApiError(409, "conflict")
        _require(result["version"] == self._version + 1)
        self._digest, self._version, self._revision = digest, result["version"], revision
