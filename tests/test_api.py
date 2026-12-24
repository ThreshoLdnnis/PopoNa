"""End-to-end API tests. All databases, sessions and model calls are isolated."""
import json
from pathlib import Path
import subprocess
import tempfile
from threading import Event, Thread
import unittest

from server import storage
from server.app import ROOT, create_app
from server.recipes import validate_recipe

BRIEF = {"designerId": "weave", "basket": [{"id": "denim"}], "phase": "brief", "text": "留下后袋"}
ACCOUNT = {"username": "设计友", "password": "only-in-this-test"}


class Provider:
    model = "fake"

    def __init__(self):
        self.calls = []

    def complete(self, system, packet):
        self.calls.append(packet)
        if packet["text"] == "超时":
            raise TimeoutError("sensitive diagnostic")
        if packet["text"] == "格式异常":
            return {"reply": {}, "ideas": []}
        return {"reply": "试试深蓝色的布边。", "ideas": ["denim", "speaker"], "edit": "改成深蓝色"}


class ApiTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = dict(DATABASE=Path(directory.name) / "test.db", ORIGIN="http://localhost", TESTING=True)
        self.provider = Provider()
        self.app = create_app(self.config, provider=self.provider)
        self.client = self.open(self.app)

    @staticmethod
    def open(app):
        client = app.test_client()
        status = client.get("/api/status")
        assert status.status_code == 200
        client.environ_base["HTTP_X_CSRF_TOKEN"] = status.json["csrf"]
        return client

    def register(self, client, name="设计友"):
        response = client.post("/api/auth/register", json=dict(ACCOUNT, username=name, role="workshop"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["user"]["role"], "user")
        return response.json["user"]["id"]

    def test_public_files_and_cookie_policy(self):
        client = self.client
        for path in ("/", "/make/", "/community/workshop.html", "/shared/api.js", "/mine/"):
            with client.get(path) as r:
                self.assertEqual(r.status_code, 200, path)
        for path in ("/.env", "/.env.example", "/instance/popona.sqlite3", "/server/app.py",
                     "/../server/app.py", "/%2E%2E/.env", "/.git/config"):
            self.assertEqual(client.get(path).status_code, 404)
        self.assertEqual(client.get("/api/status", headers={"Host": "other.example"}).status_code, 400)
        status = client.get("/api/status")
        self.assertIn("no-store", status.headers["Cache-Control"])
        self.assertIn("HttpOnly", status.headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", status.headers["Set-Cookie"])
        self.assertIsNone(status.json["user"])

    def test_bad_requests_are_rejected_before_billing(self):
        for header in ({"Origin": "https://other.example"}, {"Sec-Fetch-Site": "cross-site"},
                       {"X-CSRF-Token": ""}):
            self.assertEqual(self.client.post("/api/design", json=BRIEF, headers=header).status_code, 403)
        self.assertEqual(self.client.post("/api/design", data="no").status_code, 415)
        for raw in ("[]", '{"text":NaN}', '{"text":"\\ud800"}', '{"text":{}}'):
            r = self.client.post("/api/design", data=raw, content_type="application/json")
            self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.post("/api/design", json={"text": "x" * 65536}).status_code, 413)
        self.assertEqual(self.client.post("/api/design", json=dict(BRIEF, localOnly="false")).status_code, 400)
        self.assertFalse(self.provider.calls)

    def test_roles_auth_and_private_workspaces(self):
        a, b = self.client, self.open(self.app)
        self.assertEqual(a.get("/api/workspace").status_code, 401)
        uid = self.register(a)
        self.assertEqual(b.post("/api/auth/register", json=ACCOUNT).status_code, 409)
        other = self.register(b, "Other")
        self.assertNotEqual(uid, other)
        payload = dict(version=0, ownerId=uid, data={"speedwell.bag.v1": '[{"id":"phone"}]'})
        self.assertEqual(a.put("/api/workspace", json=payload).json["version"], 1)
        self.assertEqual(b.get("/api/workspace").json["data"], {})
        self.assertEqual(b.put("/api/workspace", json=payload).json["error"], "owner_changed")
        self.assertEqual(a.put("/api/workspace", json=payload).json["error"], "conflict")
        invalid = dict(payload, version=1, data={"secret": "value"})
        self.assertEqual(a.put("/api/workspace", json=invalid).status_code, 400)
        self.assertEqual(a.put("/api/workspace", json=dict(payload, version=1)).json["version"], 2)
        a.post("/api/auth/logout", json={})
        self.assertEqual(a.get("/api/workspace").status_code, 401)
        another = self.open(create_app(self.config))
        self.assertEqual(another.post("/api/auth/login", json=dict(ACCOUNT, password="wrong-test")).status_code, 401)
        self.assertEqual(another.post("/api/auth/login", json=ACCOUNT).status_code, 200)
        self.assertEqual(another.get("/api/workspace").json["data"], payload["data"])
        with self.app.app_context():
            db = storage.connect(self.config["DATABASE"])
            try:
                row = db.execute("SELECT password_hash FROM users WHERE id=?", (uid,)).fetchone()
                self.assertNotIn(ACCOUNT["password"], row[0])
                db.execute("UPDATE sessions SET expires=1")
            finally:
                db.close()
        self.assertIsNone(another.get("/api/status").json["user"])

    def test_compare_all_six_without_provider_and_no_key_fallback(self):
        self.assertEqual(len(self.client.get("/api/designers").json["designers"]), 6)
        r = self.client.post("/api/design/compare", json={"basket": BRIEF["basket"]})
        self.assertEqual(len({p["designerId"] for p in r.json["proposals"]}), 6)
        self.assertTrue(all(p["mode"] == "local" for p in r.json["proposals"]))
        self.assertEqual(self.client.post("/api/design", json=dict(BRIEF, localOnly=True)).json["mode"], "local")
        self.assertFalse(self.provider.calls)
        client = self.open(create_app(self.config))
        self.assertFalse(client.get("/api/status").json["ready"])
        self.assertEqual(client.post("/api/design", json=BRIEF).json["ideas"], ["denim"])

    def test_adapter_output_and_fallback(self):
        for phase in ("brief", "chat", "edit"):
            body = dict(BRIEF, phase=phase, text="布料换成深蓝色")
            if phase == "edit":
                body["selected"] = {"kind": "denim", "options": {"shell": "#496383"}}
            result = self.client.post("/api/design", json=body).json
            self.assertEqual(result["mode"], "model")
            self.assertEqual(result["ideas"], ["denim"])
            self.assertEqual(bool(result["edit"]), phase == "edit")
        for message, code in (("超时", "model_timeout"), ("格式异常", "invalid_design")):
            result = self.client.post("/api/design", json=dict(BRIEF, text=message))
            self.assertNotIn(b"sensitive diagnostic", result.data)
            self.assertEqual(result.json["mode"], "local")
            self.assertEqual(result.json["fallback"], code)

    def test_https_requires_account_for_billed_calls(self):
        origin = "https://studio.example"
        app = create_app(dict(self.config, ORIGIN=origin), provider=self.provider)
        client = app.test_client()
        status = client.get("/api/status", base_url=origin)
        self.assertIn("Secure", status.headers["Set-Cookie"])
        self.assertTrue(status.json["modelLoginRequired"])
        options = {"base_url": origin, "headers": {"X-CSRF-Token": status.json["csrf"], "Origin": origin}}
        self.assertEqual(client.post("/api/design", json=BRIEF, **options).json["fallback"], "model_login_required")
        self.assertFalse(self.provider.calls)
        self.assertEqual(client.post("/api/auth/register", json=ACCOUNT, **options).status_code, 200)
        self.assertEqual(client.post("/api/design", json=BRIEF, **options).json["mode"], "model")

    def test_changing_disassembly_intent_does_not_restore_power(self):
        body = dict(BRIEF, limit="outer", text="都可以拆", localOnly=True)
        self.assertEqual(self.client.post("/api/design", json=body).json["ideas"], [])
        body["text"] = "可以接电"
        self.assertEqual(self.client.post("/api/design", json=body).json["ideas"], ["denim"])

    def test_model_budget_cannot_be_exceeded_by_restart(self):
        def call(limit):
            app = create_app(dict(self.config, MODEL_CALLS_PER_DAY=limit), provider=self.provider)
            return self.open(app).post("/api/design", json=BRIEF).json
        self.assertEqual(call(0)["fallback"], "too_many_requests")
        self.assertEqual(call(1)["mode"], "model")
        self.assertEqual(call(1)["fallback"], "too_many_requests")
        self.assertEqual(len(self.provider.calls), 1)

    def test_model_wait_does_not_lock_other_writers(self):
        waiting, release = Event(), Event()
        complete = self.provider.complete

        def slow(system, packet):
            waiting.set()
            release.wait(5)
            return complete(system, packet)

        self.provider.complete = slow
        app = create_app(dict(self.config, MODEL_CONCURRENCY=1), provider=self.provider)
        first, second = self.open(app), self.open(app)
        results = []
        worker = Thread(target=lambda: results.append(first.post("/api/design", json=BRIEF).json))
        worker.start()
        try:
            self.assertTrue(waiting.wait(2))
            self.assertEqual(second.post("/api/design", json=BRIEF).json["fallback"], "model_busy")
            self.register(second)
        finally:
            release.set()
            worker.join()
        self.assertEqual(results[0]["mode"], "model")
        self.assertEqual(len(self.provider.calls), 1)

    def test_frontend_snapshots_publish_and_workshop(self):
        script = """
          import {snapshot} from './public/make/recipe-code.js';
          import {defaults} from './public/make/edits.js';
          import catalog from './public/box/items.json' with {type:'json'};
          console.log(JSON.stringify(Object.keys(defaults).map(kind=>({
            kind, code:snapshot(kind,{kind,version:2,designer:'Tess',basket:catalog,
              options:{...defaults[kind], shell:'#24468e'}})
          }))));
        """
        recipes = json.loads(subprocess.check_output(["node", "--input-type=module", "-e", script], cwd=ROOT))
        self.assertEqual(len(recipes), 10)
        for recipe in recipes:
            decoded = validate_recipe(**recipe)
            self.assertEqual(len(decoded[4]), 45)
        owner, staff = self.client, self.open(self.app)
        self.register(owner)
        sid = self.register(staff, "maker")
        post = next(r for r in recipes if r["kind"] == "denim")
        self.assertEqual(owner.post("/api/community/posts", json=post).status_code, 200)
        self.assertEqual(len(staff.get("/api/community/posts").json["posts"]), 1)
        payload = dict(post, note="请核对袋口宽度", clientId="request1234")
        path = "/api/workshop/requests"
        ticket = owner.post(path, json=payload).json
        self.assertEqual(owner.post(path, json=payload).json, ticket)
        self.assertFalse(staff.get(path).json["requests"])
        db = storage.connect(self.config["DATABASE"])
        try:
            db.execute("UPDATE users SET role='workshop' WHERE id=?", (sid,))
        finally:
            db.close()
        url = f"{path}/{ticket['id']}/status"
        self.assertEqual(staff.post(url, json={"version": 1, "status": "replied", "note": "请带样品"}).status_code, 200)
        self.assertEqual(owner.post(url, json={"version": 2, "status": "closed"}).json["status"], "closed")
        self.assertEqual(len(owner.get(path).json["requests"][0]["events"]), 3)
