# -*- coding: utf-8 -*-
"""recipe_apply / render_asset_card 读 vars 文件要兼容 BOM（PowerShell 常写 BOM）。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, "..", "scripts"))

VARS = {
    "character": "阿珍", "wardrobe": "白T恤", "expression": "抬眼",
    "scene_anchor": "集市炒饭摊", "light": "自然日光", "t1": 1, "t2": 2,
    "action1": "听到关键词", "action2": "手指停在灶台", "ambiance": "油烟轻飘",
}


def run_apply(path):
    return subprocess.run(
        [sys.executable, os.path.join(SCRIPTS, "recipe_apply.py"),
         "--id", "shot_fast_reaction_listen", "--vars-file", path, "--field", "action"],
        capture_output=True, text=True, encoding="utf-8")


class RecipeApplyBomTests(unittest.TestCase):
    def _write(self, tmp, bom):
        path = os.path.join(tmp, "vars.json")
        data = json.dumps(VARS, ensure_ascii=False)
        with open(path, "w", encoding="utf-8-sig" if bom else "utf-8") as fh:
            fh.write(data)
        return path

    def test_with_bom(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_apply(self._write(tmp, True))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("阿珍", result.stdout)

    def test_without_bom(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_apply(self._write(tmp, False))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("阿珍", result.stdout)


if __name__ == "__main__":
    unittest.main()
