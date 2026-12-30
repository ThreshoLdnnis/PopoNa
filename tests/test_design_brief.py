"""No network or API key. Exercise the local planner and mocked completions."""
import json
import unittest
from unittest.mock import Mock

from server.agents import DESIGNERS, MATERIALS, RECIPES, design
from server.errors import ApiError


FIELDS = {"stage", "goal", "concept", "materials", "structure", "style",
          "budget", "safety", "nextStep", "question"}
STAGES = {"需求澄清", "概念提案", "改稿推敲", "落地核验"}
BAG = {"phase": "edit", "designerId": "weave", "basket": [{"id": "denim"}],
       "selected": {"kind": "denim"}, "text": "想要一只随身托特包，保留明线，预算 80 元"}
FRAME = {"phase": "edit", "basket": [{"id": "phone"}],
         "selected": {"kind": "frame"}, "text": "边框改成深蓝色"}


class BriefTests(unittest.TestCase):
    def assert_brief(self, result):
        brief = result["designBrief"]
        self.assertEqual(brief.keys(), FIELDS)
        self.assertIn(brief["stage"], STAGES)
        for field, value in brief.items():
            self.assertIsInstance(value, str)
            self.assertLessEqual(len(value), 120)
            if field != "question":
                self.assertTrue(value.strip(), field)
        self.assertLessEqual(brief["question"].count("？"), 1)
        self.assertIn(result["briefKind"], ["", *RECIPES])
        self.assertLessEqual(len(result["reply"]), 220)

    def test_all_catalog_materials_and_six_perspectives(self):
        for item in MATERIALS:
            with self.subTest(item=item):
                brief = {"phase": "brief", "basket": [{"id": item}]}
                answers = [design({**brief, "designerId": key}) for key in DESIGNERS]
                self.assertEqual(len({a["designBrief"]["style"] for a in answers}), len(DESIGNERS))
                for result in answers:
                    self.assert_brief(result)
                    self.assertIn(MATERIALS[item], result["designBrief"]["materials"])

    def test_unique_prototypes_for_ten_supported_drawings(self):
        builds = set()
        for kind, (item, name, _, _) in RECIPES.items():
            packet = {"phase": "edit", "selected": {"kind": kind}, "basket": [{"id": item}],
                      "text": "怎么打样？"}
            answer = design(packet)
            self.assertEqual(answer["briefKind"], kind)
            self.assertIn(name, answer["designBrief"]["goal"])
            self.assertIn(answer["designBrief"]["nextStep"], answer["reply"])
            self.assertEqual(answer["designBrief"]["stage"], "落地核验")
            self.assertFalse(answer["edit"])
            builds.add(answer["designBrief"]["structure"])
        self.assertEqual(len(builds), len(RECIPES))

    def test_text_only_project_supersedes_selected_drawing_and_honours_revisions(self):
        answer = design(BAG)
        brief = answer["designBrief"]
        self.assertFalse(answer["briefKind"] or answer["ideas"] or answer["edit"])
        self.assertIn("明线", answer["reply"])
        self.assertIn("托特包", brief["concept"])
        self.assertIn("80元", brief["budget"])
        self.assertEqual(brief["stage"], "概念提案")
        history = [{"role": "user", "text": BAG["text"]},
                   {"role": "assistant", "text": "建议试试可换面随身袋，报价约900元。"}]
        changed = design({**BAG, "history": history, "text": "改为整件保留，预算改为120元"})
        self.assertFalse(changed["edit"] or changed["ideas"])
        self.assertIn("120元", changed["reply"])
        self.assertNotIn("80元", changed["designBrief"]["budget"])
        self.assertNotIn("900元", changed["designBrief"]["budget"])
        self.assertIn("不拆不剪", changed["designBrief"]["concept"])
        self.assertIn("原件只作取样", changed["designBrief"]["structure"])

    def test_known_title_not_assistant_claims_carries_a_text_study_beyond_first_turn(self):
        history = []
        for line in [BAG["text"], "还要准备什么材料？", "讨论预算", "怎么打样？", "预算改成50元"]:
            answer = design({**BAG, "history": history, "text": line})
            brief = answer["designBrief"]
            self.assertIn("随身袋", brief["goal"])
            self.assertFalse(answer["ideas"] or answer["edit"] or answer["briefKind"])
            history.extend([{"role": "user", "text": line},
                            {"role": "assistant", "text": answer["reply"] + brief["goal"]}])
        self.assertIn("50元", answer["reply"])
        changed = design({**BAG, "history": history, "text": "还是做口袋夜灯"})
        self.assertEqual(changed["briefKind"], "denim")

    def test_uncatalogued_inputs_dimensions_and_household_constraints(self):
        goal = "我有一把旧雨伞，想做玄关收纳，宽28cm，不打孔，复古风，家里有小孩"
        for basket in [[], [{"name": "旧雨伞"}]]:
            with self.subTest(basket=basket):
                result = design({"text": goal, "basket": basket})
                self.assert_brief(result)
                self.assertFalse(result["ideas"] or result["edit"] or result["briefKind"])
                brief = result["designBrief"]
                self.assertIn("旧雨伞", brief["materials"])
                for fact in ("玄关", "宽28cm", "不打孔"):
                    self.assertIn(fact, brief["goal"])
                self.assertIn("复古", brief["style"])
                self.assertIn("防倾倒", brief["safety"])
                self.assertNotIn("28", brief["budget"])
                self.assertIn("元以内", brief["question"])

    def test_unknown_purpose_and_conflicting_power_requests(self):
        unsure = design({"text": "还没想好"})
        self.assertEqual(unsure["designBrief"]["stage"], "需求澄清")
        self.assertTrue(unsure["designBrief"]["question"])
        for intent in ("台灯", "音响"):
            body = {"text": "不要接电，想做" + intent, "basket": [{"id": "headphone"}]}
            answer = design(body)
            self.assertFalse(answer["ideas"] or answer["edit"] or answer["briefKind"])
            self.assertIn("不接电", answer["reply"])
            self.assertEqual(answer["designBrief"]["stage"], "需求澄清")
            self.assertTrue(answer["designBrief"]["question"])

    def test_permissions_and_later_revisions_do_not_undo_other_constraints(self):
        initial = [{"role": "user", "text": "不拆，也不接电"}]
        packet = {"basket": [{"id": "phone"}], "history": initial}
        sealed = design({**packet, "text": "现在可以接电"})
        self.assertFalse(sealed["ideas"])
        self.assertIn("整件保留", sealed["designBrief"]["goal"])
        shell = design({**packet, "text": "现在可以拆，想做个相框"})
        self.assertIn("frame", shell["ideas"])
        self.assertIn("不接电", shell["designBrief"]["goal"])
        self.assertNotIn("nightlight", shell["ideas"])
        bag = design({**BAG, "history": [{"role": "user", "text": BAG["text"]}],
                      "text": "还要保留原来的后袋，不裁剪"})
        self.assertIn("随身袋", bag["designBrief"]["goal"])
        self.assertIn("不拆不剪", bag["designBrief"]["concept"])

    def test_only_approved_edit_changes_and_non_editing_questions(self):
        answer = design(FRAME)
        self.assertEqual(answer["edit"], "改成深蓝色")
        self.assertEqual(answer["briefKind"], "frame")
        self.assertIn("深蓝", answer["designBrief"]["concept"])
        self.assertEqual(answer["designBrief"]["stage"], "改稿推敲")
        provider = Mock()
        provider.complete.return_value = {"ideas": [], "reply": "需要看照片主色。", "edit": "改成深蓝色"}
        self.assertFalse(design({**FRAME, "text": "改成深蓝色会好看吗？"}, provider)["edit"])

    def test_mocked_completion_and_legacy_reply(self):
        provider = Mock()
        response = {"reply": "保留侧边的滑槽。", "ideas": ["frame"]}
        provider.complete.return_value = response
        self.assert_brief(design(FRAME, provider))
        response["designBrief"] = {"style": "用哑光黑衬出照片的暖色。",
                                   "nextStep": "试插照片副本，检查边缘是否压住人脸。",
                                   "question": "", "stage": "已交付", "safety": "完全安全。"}
        answer = design(FRAME, provider)
        self.assert_brief(answer)
        self.assertEqual(answer["mode"], "model")
        self.assertIn("designBrief", provider.complete.call_args.args[0])
        for key in ("style", "nextStep", "question"):
            self.assertEqual(answer["designBrief"][key], response["designBrief"][key])
        self.assertIn("电池", answer["designBrief"]["safety"])

    def test_optional_model_fields_cannot_leak_content_or_trigger_changes(self):
        provider = Mock()
        fallback = design({**FRAME, "text": "怎么打样？"})
        provider.complete.return_value = {
            "reply": "先做等大的纸样。", "ideas": [],
            "designBrief": {"concept": "已完成改稿", "materials": ["木盒"], "budget": "报价99元",
                            "goal": "http://bad.invalid", "style": "<script>", "structure": "直接接线",
                            "nextStep": "a" * 121, "question": "在哪？何时？", "edit": "改成蓝色",
                            "reasoning_content": "private", "safety": "保证安全"},
        }
        result = design({**FRAME, "text": "怎么打样？"}, provider)
        self.assertEqual(result["designBrief"], fallback["designBrief"])
        self.assertFalse(result["edit"])
        self.assertNotIn("private", json.dumps(result))
        for claim in ("已经改好了。", "已完成实测。", "保证能做。", "报价99元。"):
            provider.complete.return_value["reply"] = claim
            with self.subTest(claim=claim), self.assertRaises(ApiError):
                design(FRAME, provider)
