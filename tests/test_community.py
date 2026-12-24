"""Check role boundaries and retries with real SQLite and p1 recipes."""
import base64
import sqlite3
import unittest

from server.community import SCHEMA, handle
from server.errors import ApiError


KIND = "denim"
CODE = "p1." + base64.urlsafe_b64encode(b'["denim",1,3,[],[2]]').decode().rstrip("=")
POSTS = "/api/community/posts"
OFFERS = "/api/community/offers"
TICKETS = "/api/workshop/requests"


class CollaborationTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE users (id INTEGER PRIMARY KEY,username TEXT,role TEXT);
            INSERT INTO users VALUES (1,'reader','user'),(2,'artist','user'),(3,'maker','workshop');
        """ + SCHEMA)
        self.owner, self.artist, self.staff = [dict(row) for row in self.db.execute("SELECT * FROM users")]
        self.payload = {"code": CODE, "kind": KIND, "clientId": "1234abcd"}

    def call(self, user, path, body=None, query=None):
        with self.db:
            return handle(self.db, user, "GET" if body is None else "POST", path, body or {}, query or {})

    def test_posts_are_opt_in_and_do_not_include_private_fields(self):
        with self.assertRaisesRegex(ApiError, "login_required"):
            self.call(None, POSTS, self.payload)
        with self.assertRaisesRegex(ApiError, "invalid_recipe"):
            self.call(self.owner, POSTS, {**self.payload, "kind": "toy"})
        created = self.call(self.owner, POSTS, {**self.payload, "note": "private", "history": ["secret"]})
        self.assertEqual(self.call(self.owner, POSTS, self.payload), created)
        public = self.call(None, POSTS)["posts"]
        self.assertEqual(len(public), 1)
        self.assertEqual(set(public[0]), {"id", "kind", "code", "created", "author", "mine", "comments"})
        self.assertFalse(public[0]["mine"])
        path = POSTS + "/" + str(created["id"])
        first = {"text": "保留明线", "clientId": "note_1234"}
        comment = self.call(self.artist, path + "/comments", first)
        self.assertEqual(self.call(self.artist, path + "/comments", first), comment)
        self.assertEqual(self.call(None, POSTS)["posts"][0]["comments"], 1)
        self.assertEqual(self.call(None, path + "/comments")["total"], 1)
        with self.assertRaisesRegex(ApiError, "duplicate_request"):
            self.call(self.artist, path + "/comments", {**first, "text": "重放"})
        remove = f"/api/community/comments/{comment['id']}/delete"
        with self.assertRaisesRegex(ApiError, "not_found"):
            self.call(self.owner, remove, {})
        self.call(self.artist, remove, {})
        self.call(self.artist, path + "/comments", first)
        with self.assertRaisesRegex(ApiError, "not_found"):
            self.call(self.artist, path + "/withdraw", {})
        self.call(self.owner, path + "/withdraw", {})
        self.assertEqual(self.call(None, POSTS)["posts"], [])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM community_comments").fetchone()[0], 0)

    def test_material_claim_is_exclusive(self):
        item = {"title": "旧木框", "description": "一只，周六工作坊交接", "clientId": "offer_123"}
        listing = self.call(self.owner, OFFERS, item)
        self.assertEqual(self.call(self.owner, OFFERS, item), listing)
        path = f"{OFFERS}/{listing['id']}/"
        with self.assertRaisesRegex(ApiError, "offer_unavailable"):
            self.call(self.owner, path + "claim", {})
        self.call(self.artist, path + "claim", {})
        with self.assertRaisesRegex(ApiError, "offer_unavailable"):
            self.call(self.staff, path + "claim", {})
        self.assertEqual(self.call(self.staff, OFFERS)["offers"], [])
        self.assertEqual(self.call(self.owner, OFFERS)["offers"][0]["claimant"], "artist")
        self.call(self.artist, path + "release", {})
        self.assertEqual(self.call(None, OFFERS)["offers"][0]["status"], "open")
        self.call(self.artist, path + "claim", {})
        self.call(self.owner, path + "complete", {})
        with self.assertRaisesRegex(ApiError, "offer_unavailable"):
            self.call(self.artist, path + "release", {})

    def test_pagination_and_withdrawal(self):
        for i in range(22):
            self.call(self.owner, OFFERS, {"title": "旧布", "description": "班级教室",
                                            "clientId": f"listing_{i}"})
        first = self.call(None, OFFERS)
        rest = self.call(None, OFFERS, query={"before": [str(first["next"])]})
        self.assertIsNone(rest["next"])
        self.assertEqual(len({row["id"] for row in first["offers"] + rest["offers"]}), 22)
        self.call(self.owner, OFFERS + "/1/withdraw", {})
        self.assertEqual(len(self.call(None, OFFERS, query={"before": ["3"]})["offers"]), 1)

    def test_private_review_and_owner_followup(self):
        data = {**self.payload, "note": "检查尺寸"}
        created = self.call(self.owner, TICKETS, data)
        self.assertEqual(created, self.call(self.owner, TICKETS, data))
        self.assertEqual(self.call(self.artist, TICKETS)["requests"], [])
        with self.assertRaisesRegex(ApiError, "login_required"):
            self.call(None, TICKETS)
        action = f"{TICKETS}/{created['id']}/status"
        with self.assertRaisesRegex(ApiError, "not_found"):
            self.call(self.artist, action, {"status":"reviewing","version":1})
        with self.assertRaisesRegex(ApiError, "invalid_transition"):
            self.call(self.owner, action, {"status":"reviewing","version":1})
        self.call(self.staff, action, {"status":"reviewing","version":1})
        with self.assertRaisesRegex(ApiError, "stale_request"):
            self.call(self.staff, action, {"status":"replied","version":1,"note":"过期反馈"})
        with self.assertRaisesRegex(ApiError, "invalid_field"):
            self.call(self.staff, action, {"status":"needs_info","version":2})
        self.call(self.staff, action, {"status":"needs_info","version":2,"note":"请量宽度"})
        self.call(self.owner, action, {"status":"submitted","version":3,"note":"15 cm"})
        self.call(self.staff, action, {"status":"replied","version":4,"note":"可试装"})
        self.call(self.owner, action, {"status":"closed","version":5})
        final = self.call(self.owner, TICKETS)["requests"][0]
        self.assertEqual(final["status"], "closed")
        self.assertEqual(final, dict(self.call(self.staff, TICKETS)["requests"][0], mine=1))
        self.assertEqual([event["version"] for event in final["events"]], list(range(1, 7)))
        self.assertEqual(final["events"][3]["note"], "15 cm")

    def test_cancelled_request_is_terminal(self):
        created = self.call(self.owner, TICKETS, self.payload)
        path = f"{TICKETS}/{created['id']}/status"
        self.call(self.owner, path, {"status":"cancelled", "version":1})
        with self.assertRaisesRegex(ApiError, "invalid_transition"):
            self.call(self.staff, path, {"status":"reviewing","version":2})
