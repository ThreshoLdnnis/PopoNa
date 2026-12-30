"""Validate the actual upload tree, its handler, cookies, grants and stateless requests."""
import ast
import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from deploy.edgeone.package import package, ROOT, FUNCTIONS, HOSTS


class Upload(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        directory = Path(cls.temp.name)
        cls.token = "integration-guest-with-test-code"
        archive = directory/"edgeone.zip"
        package(archive, ROOT/"public", cls.token)
        with ZipFile(archive) as z:
            z.extractall(directory)
            cls.names = z.namelist()
        spec = importlib.util.spec_from_file_location("popo_handler",directory/FUNCTIONS/"[[default]].py")
        cls.h = importlib.util.module_from_spec(spec)
        with patch.object(sys,"path",sys.path.copy()):
            spec.loader.exec_module(cls.h)

    def setUp(self):
        env = patch.dict("os.environ", {"DEEPSEEK_API_KEY":"testing"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.cookies = {}
        self.h.WINDOWS.clear()
        self.headers = {"Origin":HOSTS[0]}
        self.refresh()

    def request(self, method, path, payload=None):
        self.headers["Cookie"] = "; ".join(f"{k}={v}" for k,v in self.cookies.items())
        return self.h.dispatch(method,path,{},self.headers,dict(payload or {}),"test",
                               lambda k,v,t:self.cookies.update({k:v}))

    def refresh(self):
        status=self.request("GET","/api/status")
        self.headers["X-CSRF-Token"]=status["csrf"]
        return status

    def test_root_and_six_designers(self):
        self.assertIn("index.html",self.names)
        self.assertNotIn("public/index.html", self.names)
        self.assertIn("cloud-functions/api/[[default]].py",self.names)
        self.assertFalse(any(".env" in n or ".sqlite" in n for n in self.names))
        self.assertEqual(self.refresh()["storage"],"browser")
        self.assertTrue(self.refresh()["inviteRequired"])
        compare=self.request("POST","/api/design/compare",{"basket":[{"id":"denim"}]})
        self.assertEqual(len({p["designerId"] for p in compare["proposals"]}),6)

    def test_cloud_handler_has_explicit_http_methods(self):
        tree=ast.parse(Path(self.h.__file__).read_text(encoding="utf-8"))
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="handler")
        methods={n.name for n in cls.body if isinstance(n,ast.FunctionDef)}
        self.assertTrue({"do_GET","do_HEAD","do_POST","do_PUT"} <= methods)
        self.assertEqual(self.refresh()["release"],"popona-hackbridge-1")

    def test_production_grant_and_fallback(self):
        body={"text":"日常用","designerId":"drift","basket":[{"id":"phone"}]}
        with patch.object(self.h.DeepSeek,"complete",return_value={"ideas":["clock"],"reply":"看钟面。","edit":None}) as mock:
            self.assertEqual(self.request("POST","/api/design",body)["mode"],"local")
            body["localOnly"]=False
            self.assertEqual(self.request("POST","/api/design",body)["fallback"],"invite_required")
            with self.assertRaisesRegex(self.h.ApiError,"invite_invalid"):
                self.request("POST","/api/design/access",{"code":"wrong"})
            mock.assert_not_called()
            self.request("POST","/api/design/access",{"code":self.token})
            self.assertFalse(self.refresh()["inviteRequired"])
            self.headers["Origin"]=HOSTS[1]
            answer=self.request("POST","/api/design",body)
            self.assertEqual(answer["mode"],"model")
            self.assertNotIn(self.token,json.dumps(mock.call_args.args))
            mock.side_effect=TimeoutError()
            self.assertEqual(self.request("POST","/api/design",body)["fallback"],"model_timeout")

    def test_all_designers_brief_and_edit_in_packaged_handler(self):
        self.request("POST", "/api/design/access", {"code": self.token})
        with patch.object(self.h.DeepSeek, "complete") as complete:
            for identity in ("guang", "sen", "fang", "weave", "fold", "drift"):
                with self.subTest(designer=identity):
                    # Represent a separate team member per pair. Keep the per-minute
                    # model budget intact for the existing quota test.
                    self.h.WINDOWS.clear()
                    packet = {"designerId": identity, "basket": [{"id": "denim"}], "localOnly": False}
                    complete.return_value = {"reply": "先保留袋口。", "ideas": ["denim"],
                                             "designBrief": {"structure": "先比对布罩和后袋的宽度。"}}
                    first = self.request("POST", "/api/design",
                                         {**packet, "phase": "brief", "text": "后袋要保留，做一盏灯"})
                    self.assertEqual((first["mode"], first["briefKind"]), ("model", "denim"))
                    self.assertEqual(first["designBrief"]["structure"], "先比对布罩和后袋的宽度。")
                    complete.return_value = {"reply": "暖光能衬出明线。", "ideas": [], "edit": "光暖一点"}
                    edit = self.request("POST", "/api/design", {
                        **packet, "phase": "edit", "selected": {"kind": "denim"}, "text": "光暖一点",
                        "history": [{"role": "assistant", "text": first["reply"]}],
                    })
                    self.assertEqual((edit["designerId"], edit["mode"], edit["edit"]),
                                     (identity, "model", "光暖一点"))
                    self.assertEqual(edit["designBrief"]["stage"], "改稿推敲")
                    self.assertTrue(edit["designBrief"]["safety"])
                    self.assertEqual(complete.call_args.args[1]["designerId"], identity)
            self.assertEqual(complete.call_count, 12)

    def test_cross_site_and_quota(self):
        self.headers["Origin"]="https://other.example"
        with self.assertRaisesRegex(self.h.ApiError,"origin_rejected"):
            self.request("POST","/api/design",{})
        self.headers["Origin"]=HOSTS[0]
        with self.assertRaisesRegex(self.h.ApiError,"storage_not_bound"):
            self.request("GET","/api/workspace")
        self.headers["X-CSRF-Token"]="wrong"
        with self.assertRaisesRegex(self.h.ApiError,"csrf_required"):
            self.request("POST","/api/design",{})
        self.h.throttle("hour","id",1,3600)
        with self.assertRaisesRegex(self.h.ApiError,"too_many_requests"):
            self.h.throttle("hour","id",1,3600)

    def test_bound_account_and_workspace_across_instances(self):
        remote={"version":0,"snapshot":None}

        def rpc(store,action,data):
            if action=="popona_load":
                return remote.copy()
            self.assertEqual(data["expected_version"],remote["version"])
            remote.update(version=remote["version"]+1,snapshot=data["new_snapshot"])
            return {"saved":True,"version":remote["version"]}

        settings={"MY_PG_URL":"https://pg.example","MY_PG_SECRET_KEY":"test"}
        with patch.dict("os.environ",settings), patch.object(self.h.Database,"_rpc",rpc):
            self.assertTrue(self.refresh()["modelLoginRequired"])
            account={"username":"测试账号","password":"testing-password"}
            uid=self.request("POST","/api/auth/register",account)["user"]["id"]
            data={"speedwell.bag.v1":'[{"id":"toy"}]'}
            payload={"data":data,"ownerId":uid,"version":0}
            self.request("PUT","/api/workspace",payload)
            with self.assertRaisesRegex(self.h.ApiError,"conflict"):
                self.request("PUT","/api/workspace",payload)
            self.assertEqual(self.refresh()["user"]["id"],uid)
            self.request("POST","/api/auth/logout")
            self.assertIsNone(self.refresh()["user"])
            self.request("POST","/api/auth/login",account)
            self.assertEqual(self.request("GET","/api/workspace")["data"],data)
            offer={"clientId":"demo-tester","title":"干花","description":"两束"}
            self.request("POST","/api/community/offers",offer)
            self.assertEqual(self.request("GET","/api/community/offers")["offers"][0]["title"],"干花")
