"""No network calls or user keys are needed for these contract tests."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import Mock, patch

from server.agents import DESIGNERS, RECIPES, allowed_edits, design, normalize
from server.deepseek import DEFAULT_MODEL, MAX_RESPONSE_BYTES, DeepSeek
from server.errors import ApiError


ROOT = Path(__file__).resolve().parents[1]


def inspiration_catalog():
    """Snapshot public notes so the Python runtime does not need a JS engine."""
    script = """
        import {readFileSync} from 'node:fs';
        import {inspirations} from './public/make/inspiration.js';
        const items = JSON.parse(readFileSync('public/box/items.json', 'utf8'));
        const objects = items.filter(i => inspirations([i]).length);
        const data = {};
        const row = n => [n.title, n.text, n.first, n.needs, n.check];
        for (const i of objects) data[i.id] = inspirations([i]).map(row);
        const titles = new Set(Object.values(data).flat().map(n => n[0]));
        for (const [index, a] of objects.entries()) {
          for (const b of objects.slice(index+1)) {
            const pair = inspirations([a,b]).filter(n => !titles.has(n.title));
            if (pair.length) data[a.id+'+'+b.id] = pair.map(row);
          }
        }
        console.log(JSON.stringify(data));
    """
    result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT,
                            capture_output=True, encoding="utf-8", check=True, timeout=12)
    return json.loads(result.stdout)


def save_catalog():
    """Run from the repo via python -c "import runpy; runpy.run_path('tests/test_agents.py')['save_catalog']()"."""
    lines = [json.dumps(key) + ": " + json.dumps(value, ensure_ascii=False)
             for key, value in inspiration_catalog().items()]
    (ROOT / "server/inspiration.json").write_text("{\n  " + ",\n  ".join(lines) + "\n}\n", encoding="utf-8")


def basket(*ids):
    return [{"id": key} for key in ids]


BRIEF = {"phase": "brief", "basket": basket("phone", "toy", "denim", "headphone")}
EDIT = {"phase": "edit", "text": "改成深蓝色", "selected": {"kind": "frame"},
        "basket": basket("phone")}


class AgentsTest(unittest.TestCase):
    def test_six_specialists(self):
        result = {"guang": "lamp", "sen": "moss", "fang": "speaker",
                  "weave": "denim", "fold": "accordion", "drift": "clock"}
        self.assertEqual(DESIGNERS.keys(), result.keys())
        for key, expected in result.items():
            with self.subTest(designer=key):
                packet = {**BRIEF, "designerId": key}
                local = design(packet)
                self.assertEqual(local["mode"], "local")
                self.assertEqual(local["designerId"], key)
                self.assertEqual(local["ideas"][0], expected)
                self.assertIn(RECIPES[expected][1], local["reply"])
                self.assertTrue(local["check"])
                provider = Mock()
                provider.complete.return_value = {"reply": "先试一张纸样。", "ideas": [expected]}
                self.assertEqual(design(packet, provider)["mode"], "model")
                system, data = provider.complete.call_args.args
                self.assertIn(DESIGNERS[key]["focus"], system)
                self.assertEqual(data["available"][0]["kind"], expected)

    def test_legacy_names_and_material_alias(self):
        old = {"text": "先看看", "designer": "短波", "basket": [{"name": "头戴耳机"}]}
        self.assertEqual(design(old)["ideas"][0], "speaker")
        self.assertEqual(design({**old, "designer": "Miles"})["designerId"], "fang")

    def test_user_intent_beats_style_and_supported_options_only(self):
        self.assertEqual(design({**BRIEF, "designerId": "sen", "text": "我想做相框"})["ideas"][0], "frame")
        packet = {"text": "做个小音箱", "basket": basket("phone"),
                  "available": [{"kind": "speaker"}, {"kind": "frame"}]}
        self.assertEqual(design(packet)["ideas"], ["frame"])
        self.assertEqual(design({**packet, "available": []})["ideas"], [])

    def test_compatible_components_and_selected_material_matter(self):
        self.assertEqual(design({**BRIEF, "text": "这部手机呢"})["ideas"][0], "nightlight")
        packet = {"phase": "brief", "basket": basket("headphone", "box", "bluetooth")}
        self.assertEqual(design(packet)["ideas"][0], "speaker")
        prompt = {**EDIT, "text": "要另外准备什么材料？", "basket": basket("phone", "box")}
        self.assertIn("篮里已有木盒", design(prompt)["reply"])
        self.assertIn("另配木盒", design({**prompt, "basket": basket("phone")})["reply"])
        self.assertIn("开口", design({**prompt, "designerId": "drift"})["check"])

    def test_no_power_and_no_disassembly(self):
        self.assertEqual(design({**BRIEF, "text": "我不想拆"})["ideas"], [])
        outer = {**BRIEF, "text": "不通电"}
        self.assertLessEqual(set(design(outer)["ideas"]), {"frame", "moss", "garden", "toy"})
        self.assertEqual(design({**BRIEF, "text": "保留旋钮", "limit": "outer"})["ideas"], [])
        self.assertNotIn("speaker", design({**BRIEF, "designerId": "fang", "text": "喇叭坏了"})["ideas"])
        toy = {**EDIT, "basket": basket("toy"), "selected": {"kind": "toy"}, "text": "不要接电"}
        self.assertEqual(design(toy)["edit"], "木盖")
        self.assertEqual(design({**toy, "text": "不可以接电，底座改成深蓝"})["edit"], "木盖，改成深蓝色")

    def test_no_illustration_for_other_objects(self):
        suggestions = set()
        for identity in DESIGNERS:
            advice = design({"basket": basket("mug"), "designerId": identity, "text": "不拆"})
            self.assertIn("马克杯", advice["reply"])
            self.assertFalse(advice["ideas"])
            self.assertTrue(advice["check"])
            suggestions.add(advice["reply"])
        self.assertEqual(len(suggestions), 6)

    def test_paper_notes_paired_and_follow_up(self):
        packet = {"basket": basket("mug", "moss"), "designerId": "sen", "text": "小花园"}
        answer = design(packet)
        self.assertEqual(answer["ideas"], [])
        self.assertIn("杯里的苔藓坡", answer["reply"])
        self.assertIn("托盘", answer["check"])
        follow = {**packet, "history": [{"role": "assistant", "text": answer["reply"]}]}
        self.assertIn("空托", design({**follow, "text": "怎么做？"})["reply"])
        self.assertIn("浅托", design({**follow, "text": "要准备什么？"})["reply"])
        self.assertNotIn("杯里的苔藓坡", design({**follow, "text": "下一个"})["reply"])
        provider = Mock()
        provider.complete.return_value = {"reply": "试试杯里的苔藓坡。", "ideas": ["garden"]}
        self.assertFalse(design(packet, provider)["ideas"])
        system = provider.complete.call_args.args[0]
        self.assertIn("杯里的苔藓坡", system)
        self.assertNotIn("钥匙风铃", system)

    def test_specialty_influences_paper_choices_and_drawing_checks(self):
        mug = {"basket": basket("mug"), "text": "有想法吗"}
        self.assertIn("水插瓶", design({**mug, "designerId": "sen"})["reply"])
        self.assertIn("首饰架", design({**mug, "designerId": "weave"})["reply"])
        self.assertNotEqual(design({**EDIT, "designerId": "weave"})["check"],
                            design({**EDIT, "designerId": "fold"})["check"])

    def test_six_perspectives_when_there_is_only_one_supported_design(self):
        for material in ("denim", "toy", "clip"):
            with self.subTest(object=material):
                packet = {"phase": "brief", "basket": basket(material)}
                advice = [design({**packet, "designerId": identity}) for identity in DESIGNERS]
                self.assertEqual(len({item["reply"] for item in advice}), 6)
                self.assertTrue(all(item["check"] for item in advice))
                if material == "clip":
                    self.assertTrue(all(not item["ideas"] for item in advice))
                else:
                    self.assertEqual(len({item["check"] for item in advice}), 6)
                    self.assertTrue(all(item["ideas"] == [material] for item in advice))

    def test_second_brief_respects_prior_wish_unless_user_changes_direction(self):
        packet = {**BRIEF, "history": [{"role": "user", "text": "想要相框"}]}
        self.assertEqual(design({**packet, "text": "都看看"})["ideas"][0], "frame")
        self.assertEqual(design({**packet, "text": "听歌"})["ideas"][0], "speaker")

    def test_follows_recent_limit_and_minimizes_context(self):
        lines = [{"role": "user", "text": "之前的话" * 100}] * 7
        lines += [{"role": "user", "text": "不要接电"}, {"role": "assistant", "text": "可以接电吗？"}]
        data = normalize({**BRIEF, "history": lines, "basket": [{"id": "phone", "name": "other", "private": 1}]})
        self.assertEqual(len(data["history"]), 6)
        self.assertEqual(len(data["history"][0]["text"]), 250)
        self.assertEqual(data["basket"], [{"id": "phone", "name": "旧手机"}])
        self.assertEqual(data["limit"], "outer")
        self.assertEqual(normalize({**data, "text": "可以接电"})["limit"], "full")

    def test_rejects_invalid_payload_before_provider(self):
        invalid = [
            {"designerId": "other"}, {"designerId": "sen", "designer": "Nora"},
            {"phase": "edit"}, {"phase": "other"}, {"text": "x" * 651},
            {"text": "\ud800"}, {"text": ""}, {"limit": []}, {"basket": [{}]},
            {"history": [{"role": "system", "text": "test"}]}, {"available": [{"kind": "other"}]},
            {"selected": {"kind": "lamp", "options": {"brightness": False}}},
            {"selected": {"kind": "lamp", "options": {"light": "anything"}}},
            {"selected": {"kind": "lamp", "options": {"tilt": 90}}}, {"apiKey": "fake"},
        ]
        provider = Mock()
        for mutation in invalid:
            with self.subTest(mutation=mutation), self.assertRaises(ApiError) as raised:
                design({"text": "看看", **mutation}, provider)
            self.assertEqual(raised.exception.status, 400)
        provider.complete.assert_not_called()

    def test_edits_are_whitelisted_and_questions_do_not_trigger_changes(self):
        self.assertEqual(design(EDIT)["edit"], EDIT["text"])
        provider = Mock()
        provider.complete.return_value = {
            "reply": "深蓝色能衬出浅色照片。", "ideas": ["lamp", "frame", "frame", "url"],
            "edit": "改成深蓝色，加几朵白色小花",
        }
        result = design(EDIT, provider)
        self.assertEqual(result["ideas"], ["frame"])
        self.assertEqual(result["edit"], "改成深蓝色，加几朵白色小花")
        self.assertEqual(design({**EDIT, "text": "还需要什么材料？"}, provider)["edit"], "")
        self.assertEqual(design({**EDIT, "phase": "chat"}, provider)["edit"], "")
        self.assertEqual(design({**EDIT, "limit": "intact"}, provider)["edit"], "")
        self.assertEqual(design({**EDIT, "text": "先不要改成深蓝色"}, provider)["edit"], "")

    def test_model_echo_of_candidate_objects_is_reduced_to_allowed_ids(self):
        provider = Mock()
        provider.complete.return_value = {
            "reply": "把苔藓围在脚边。", "edit": "",
            "ideas": [{"kind": "toy", "name": "星穹舱"}, {"kind": "clock"},
                      {"kind": "unknown"}, "toy"],
        }
        packet = {"phase": "brief", "designerId": "sen", "basket": basket("toy")}
        result = design(packet, provider)
        self.assertEqual(result["mode"], "model")
        self.assertEqual(result["ideas"], ["toy"])
        for item in [{"name": "星穹舱"}, {"kind": []}]:
            provider.complete.return_value["ideas"] = [item]
            with self.assertRaises(ApiError):
                design(packet, provider)

    def test_natural_language_offline_edit_and_material_fact_guard(self):
        payload = {"phase": "edit", "text": "灯头低一点，光暖一些，旋钮放大一点",
                   "basket": basket("stereo"), "selected": {"kind": "lamp"}}
        self.assertEqual(design(payload)["edit"], "压低灯头，光暖一点，旋钮放大")
        provider = Mock()
        provider.complete.return_value = {"reply": "耳语灯的旋钮可以控制音量。", "ideas": []}
        with self.assertRaises(ApiError):
            design(payload, provider)
        self.assertEqual(design({**EDIT, "text": "换成夜灯"})["ideas"][0], "nightlight")

    def test_adapter_errors_do_not_expose_details(self):
        provider = Mock()
        provider.complete.side_effect = RuntimeError("private-configuration")
        with self.assertRaises(ApiError) as raised:
            design(EDIT, provider)
        self.assertEqual(raised.exception.status, 502)
        self.assertNotIn("private", str(raised.exception))

    def test_invalid_model_output(self):
        provider = Mock()
        for mutation in [
            {"reply": None}, {"reply": "请看 https://example.com"}, {"reply": "<script>"},
            {"reply": "已联系工坊"}, {"reply": "a" * 221}, {"ideas": [None]},
            {"edit": "调亮"}, {"edit": "修改地址"}, {"edit": []},
        ]:
            provider.complete.return_value = {"reply": "好的。", "ideas": [], **mutation}
            with self.subTest(mutation=mutation), self.assertRaises(ApiError) as error:
                design(EDIT, provider)
            self.assertEqual(error.exception.status, 502)

    @unittest.skipUnless(shutil.which("node"), "Requires Node to execute the frontend")
    def test_inspiration_catalog_matches_each_box_item_and_pair(self):
        public = inspiration_catalog()
        self.assertEqual(json.loads((ROOT / "server/inspiration.json").read_text("utf-8")), public)

    @unittest.skipUnless(shutil.which("node"), "Requires Node to execute the frontend")
    def test_frontend_and_backend_agree_on_every_allowed_command(self):
        commands = {}
        for kind in RECIPES:
            packet = normalize({**BRIEF, "phase": "edit", "selected": {"kind": kind}, "text": "可以接电"})
            commands[kind] = allowed_edits(packet, RECIPES)
        script = """
            import {readFileSync} from "node:fs";
            import {defaults, revise} from "./public/make/edits.js";
            import {products, designers} from "./public/make/kit.js";
            const commands = JSON.parse(readFileSync(0, 'utf8'));
            const unsupported = [];
            for (const [kind, list] of Object.entries(commands)) {
              for (const cmd of list) {
                if (revise({kind, options:defaults[kind]}, cmd).missed) unsupported.push([kind, cmd]);
              }
            }
            console.log(JSON.stringify({unsupported, products, designers}));
        """
        run = subprocess.run(["node", "--input-type=module", "-e", script],
                             cwd=ROOT, check=True, timeout=12,
                             capture_output=True, encoding="utf-8", input=json.dumps(commands))
        result = json.loads(run.stdout)
        self.assertFalse(result["unsupported"], result["unsupported"])
        self.assertEqual({k: v[:2] for k, v in RECIPES.items()},
                         {k: (v["src"], v["name"]) for k, v in result["products"].items()})
        self.assertEqual({k: [v["name"], v["title"]] for k, v in DESIGNERS.items()},
                         {k: v[:2] for k, v in result["designers"].items()})


class DeepSeekTest(unittest.TestCase):
    def setUp(self):
        patcher = patch("server.deepseek.http.client.HTTPSConnection")
        self.conn = patcher.start()
        self.addCleanup(patcher.stop)
        self.response = self.conn.return_value.getresponse.return_value
        self.response.status = 200
        self.provider = DeepSeek("demo-key")

    def test_chat_completions_contract(self):
        output = {"reply": "给照片留一道窄边。", "ideas": ["frame"], "edit": ""}
        self.response.read.return_value = json.dumps({"choices": [{
            "finish_reason": "stop", "message": {"content": json.dumps(output), "reasoning_content": "private"},
        }]}).encode()
        answer = design(EDIT, self.provider)
        self.assertEqual(answer["reply"], output["reply"])
        self.assertNotIn("private", json.dumps(answer))
        self.conn.assert_called_once_with("api.deepseek.com", timeout=18)
        method, path, data, headers = self.conn.return_value.request.call_args.args
        self.assertEqual((method, path), ("POST", "/chat/completions"))
        self.assertEqual(headers["Authorization"], "Bearer demo-key")
        self.assertNotIn(b"demo-key", data)
        request = json.loads(data)
        self.assertEqual(request["model"], DEFAULT_MODEL)
        self.assertEqual(request["response_format"], {"type": "json_object"})
        self.assertEqual(request["thinking"], {"type": "disabled"})
        self.assertIn("JSON", request["messages"][0]["content"])
        self.assertEqual(json.loads(request["messages"][1]["content"])["text"], EDIT["text"])
        self.conn.return_value.close.assert_called_once()

    def test_handles_unavailable_service(self):
        for upstream, error in [(401, 503), (402, 503), (403, 503), (429, 503), (500, 502)]:
            self.response.status = upstream
            with self.subTest(upstream=upstream), self.assertRaises(ApiError) as raised:
                design(EDIT, self.provider)
            self.assertEqual(raised.exception.status, error)
        self.response.read.assert_not_called()
        for err, code in [(TimeoutError("private"), 504), (OSError("private"), 502)]:
            self.conn.return_value.request.side_effect = err
            with self.assertRaises(ApiError) as raised:
                design(EDIT, self.provider)
            self.assertEqual(raised.exception.status, code)
            self.assertNotIn("private", str(raised.exception))

    def test_invalid_provider_response(self):
        for body in [
            b'{}', b'{"choices":[]}', b"not json", b"x" * (MAX_RESPONSE_BYTES + 1),
            b'{"choices":[{"finish_reason":"length","message":{"content":"{}"}}]}',
            b'{"choices":[{"finish_reason":"stop","message":{"content":""}}]}',
        ]:
            self.response.read.return_value = body
            with self.assertRaises(ApiError) as raised:
                design(EDIT, self.provider)
            self.assertEqual(raised.exception.code, "invalid_design")
