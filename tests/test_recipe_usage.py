# -*- coding: utf-8 -*-
"""audit_recipe_usage 的复读理由 / 使用率检查；不读项目、不出媒体。"""

from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, SCRIPTS)

import audit_recipe_usage as aru  # noqa: E402


def block(index, reason, recipe="none"):
    lines = ["### 分镜 %02d ｜ 00:00–00:02 ｜ 2秒 ｜ 场景 S1 ｜ 人物 C1" % index,
             "**exec**", "recipe：%s" % recipe]
    if reason is not None:
        lines.append("recipe_none_reason：%s" % reason)
    lines.append("action：人物转身")
    return "\n".join(lines) + "\n"


class RecipeUsageTests(unittest.TestCase):
    def test_same_reason_three_times_fails(self):
        text = "".join(block(i, "快切单镜以台词和手部反应为主，配方模板会抹平动作顺序")
                       for i in range(1, 4))
        report = aru.audit(text, {}, allow_missing=False)
        self.assertTrue(any("重复" in f for f in report["fails"]), report)
        self.assertEqual(len(report["duplicate_reasons"]), 1)
        self.assertEqual(report["duplicate_reasons"][0]["count"], 3)

    def test_same_reason_twice_is_ok(self):
        text = (block(1, "快切单镜以台词和手部反应为主，配方模板会抹平动作顺序")
                + block(2, "快切单镜以台词和手部反应为主，配方模板会抹平动作顺序"))
        report = aru.audit(text, {}, allow_missing=False)
        self.assertFalse(any("重复" in f for f in report["fails"]), report)

    def test_all_none_warns_above_half(self):
        reasons = ["纯环境建立镜，配方都带人物动作",
                   "单人背影过渡，没有交互可套",
                   "道具空镜，配方模板需要人物",
                   "情绪特写，动作链太短"]
        text = "".join(block(i, reasons[i - 1]) for i in range(1, 5))
        report = aru.audit(text, {}, allow_missing=False)
        self.assertFalse(report["fails"], report)
        self.assertTrue(any(">50%" in w for w in report["warns"]), report)
        self.assertEqual(report["none_ratio"], 1.0)

    def test_short_project_does_not_warn(self):
        text = block(1, "纯环境建立镜，配方都带人物动作")
        report = aru.audit(text, {}, allow_missing=False)
        self.assertFalse(report["warns"], report)

    def test_missing_reason_still_fails(self):
        report = aru.audit(block(1, None), {}, allow_missing=False)
        self.assertTrue(any("缺 recipe_none_reason" in f for f in report["fails"]))

    def test_vague_reason_still_fails(self):
        report = aru.audit(block(1, "不用"), {}, allow_missing=False)
        self.assertTrue(any("太笼统" in f for f in report["fails"]))


if __name__ == "__main__":
    unittest.main()
