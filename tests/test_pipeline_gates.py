# -*- coding: utf-8 -*-
"""配方 / 对账 / 编排的回归测试。只用临时目录和 JSON，不生成任何媒体。

运行：
  python -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, SCRIPTS)

import audit_artifacts  # noqa: E402
import audit_constraints  # noqa: E402
import audit_episode_cut  # noqa: E402
import audit_rhythm_plan  # noqa: E402
import compile_prompts  # noqa: E402
import run_gates  # noqa: E402


def run(script, *args):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args],
                          capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def shot(sid, stype, dur, beat="B1", speaker=None, line="", action="动作"):
    return {"shot_id": sid, "beat_id": beat, "type": stype,
            "duration_seconds": dur, "speaker": speaker, "line": line,
            "action": action}


def recipe(shots, preset="fast"):
    return {"preset": preset,
            "target_duration_seconds": sum(s["duration_seconds"] for s in shots),
            "shots": shots}


def good_fast_shots():
    """10 秒一个窗口，speaker/reaction/insert 都有；4 个窗口共 40 秒。"""
    out = []
    n = 0
    for window in range(4):
        for stype, dur in (("speaker", 3), ("reaction", 2), ("insert", 3),
                           ("speaker", 2)):
            n += 1
            out.append(shot(
                "E1S%02d" % n, stype, dur, beat="B%d" % (window + 1),
                speaker="阿明" if stype == "speaker" else None,
                line="走吧。" if stype == "speaker" else ""))
    return out


class TestRhythmWindow(unittest.TestCase):
    def test_good_recipe_passes(self):
        fails, _ = audit_rhythm_plan.audit(recipe(good_fast_shots()), "fast", None)
        self.assertEqual(fails, [])

    def test_last_partial_window_is_checked(self):
        """末尾不足 10 秒的窗口里没有反应/插入，必须 FAIL（旧实现会漏掉）。"""
        shots = good_fast_shots() + [
            shot("E1S17", "speaker", 3, beat="B5", speaker="阿明", line="好。"),
            shot("E1S18", "speaker", 3, beat="B5", speaker="阿明", line="走。"),
        ]
        fails, _ = audit_rhythm_plan.audit(recipe(shots), "fast", None)
        self.assertTrue(any("窗口没有" in f for f in fails), fails)

    def test_partial_tail_accepts_single_silent_shot(self):
        """收尾残窗有一个插入镜也算过，不强制反应+插入都齐。"""
        shots = good_fast_shots() + [
            shot("E1S17", "speaker", 4, beat="B5", speaker="阿明", line="好。"),
            shot("E1S18", "insert", 3, beat="B5"),
        ]
        fails, _ = audit_rhythm_plan.audit(recipe(shots), "fast", None)
        self.assertFalse(any("收尾窗口" in f for f in fails), fails)

    def test_standard_window_is_any_not_each(self):
        """standard 档：一个窗口里有反应镜、没有插入镜也算过。"""
        shots = []
        n = 0
        for _ in range(2):
            for stype, dur in (("speaker", 5), ("reaction", 5),
                               ("speaker", 5), ("reaction", 5)):
                n += 1
                shots.append(shot("E1S%02d" % n, stype, dur, beat="B1",
                                  speaker="阿明" if stype == "speaker" else None,
                                  line="走吧。" if stype == "speaker" else ""))
        fails, _ = audit_rhythm_plan.audit(recipe(shots, "standard"), "standard", None)
        self.assertFalse(any("窗口没有" in f for f in fails), fails)

    def test_density_over_upper_bound_fails(self):
        shots = [shot("E1S%02d" % i, "insert", 2, beat="B1") for i in range(1, 26)]
        fails, _ = audit_rhythm_plan.audit(recipe(shots), "fast", None)
        self.assertTrue(any("低于" in f or "高于" in f or "占比" in f for f in fails), fails)

    def test_profile_target_mismatch_fails(self):
        shots = good_fast_shots()
        fails, _ = audit_rhythm_plan.audit(recipe(shots), "fast", 88)
        self.assertTrue(any("偏差" in f for f in fails), fails)


class TestPipelineCounts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.build = self.tmp.name
        self.rhythm = os.path.join(self.build, "rhythm_plan.json")
        with open(self.rhythm, "w", encoding="utf-8") as fh:
            json.dump(recipe(good_fast_shots()), fh, ensure_ascii=False)

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_downstream_fails_in_strict_mode(self):
        p = run("audit_pipeline_counts.py", "--rhythm", self.rhythm)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("缺", p.stdout + p.stderr)

    def test_missing_downstream_can_be_skipped_only_explicitly(self):
        p = run("audit_pipeline_counts.py", "--rhythm", self.rhythm, "--allow-missing")
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_invalid_json_fails_even_with_allow_missing(self):
        bad = os.path.join(self.build, "scene_ledger.json")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("{ not json")
        p = run("audit_pipeline_counts.py", "--rhythm", self.rhythm,
                "--scene-ledger", bad, "--allow-missing")
        self.assertEqual(p.returncode, 1, p.stdout)

    def test_aligned_layers_pass(self):
        ids = [s["shot_id"] for s in good_fast_shots()]
        scene = os.path.join(self.build, "scene_ledger.json")
        shot_ledger = os.path.join(self.build, "shot_ledger.json")
        intents = os.path.join(self.build, "shot_intents.json")
        script = os.path.join(self.build, "script_plan.json")
        prompts = os.path.join(self.build, "prompts.json")
        with open(scene, "w", encoding="utf-8") as fh:
            json.dump({"scenes": [{"scene_id": sid} for sid in ids]}, fh)
        with open(shot_ledger, "w", encoding="utf-8") as fh:
            json.dump({"shots": [{"shot_id": sid} for sid in ids]}, fh)
        with open(intents, "w", encoding="utf-8") as fh:
            json.dump({"shots": [{"shot_id": sid} for sid in ids]}, fh)
        with open(script, "w", encoding="utf-8") as fh:
            json.dump({"scenes": [{"scene_id": sid} for sid in ids]}, fh)
        with open(prompts, "w", encoding="utf-8") as fh:
            json.dump({sid: {} for sid in ids}, fh)
        p = run("audit_pipeline_counts.py", "--rhythm", self.rhythm,
                "--scene-ledger", scene, "--shot-ledger", shot_ledger,
                "--intents", intents, "--script-plan", script, "--prompts", prompts)
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_generation_duration_mismatch_fails(self):
        ids = [s["shot_id"] for s in good_fast_shots()]
        shot_ledger = os.path.join(self.build, "shot_ledger.json")
        script = os.path.join(self.build, "script_plan.json")
        with open(shot_ledger, "w", encoding="utf-8") as fh:
            json.dump({"shots": [{"shot_id": sid, "duration_seconds": 3,
                                  "generation_duration_seconds": 4} for sid in ids]}, fh)
        with open(script, "w", encoding="utf-8") as fh:
            json.dump({"scenes": [{"scene_id": sid, "duration_seconds": 2}
                                  for sid in ids]}, fh)
        p = run("audit_pipeline_counts.py", "--rhythm", self.rhythm,
                "--shot-ledger", shot_ledger, "--script-plan", script)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("生成时长", p.stdout)


class TestPlanShotsRecipeGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.build = self.tmp.name
        self.ledger = os.path.join(self.build, "scene_ledger.json")
        self.out = os.path.join(self.build, "shot_ledger.json")
        with open(self.ledger, "w", encoding="utf-8") as fh:
            json.dump({"scenes": []}, fh)

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, shots):
        path = os.path.join(self.build, "rhythm_plan.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(recipe(shots), fh, ensure_ascii=False)
        with open(self.ledger, "w", encoding="utf-8") as fh:
            json.dump({"scenes": [{"scene_id": s["shot_id"]} for s in shots]}, fh)
        return path

    def test_bad_recipe_is_rejected_and_no_ledger_written(self):
        shots = [shot("E1S%02d" % i, "speaker", 12, beat="B1",
                      speaker="阿明", line="这是一句很长很长的话。") for i in range(1, 4)]
        path = self._write(shots)
        p = run("plan_shots.py", "--ledger", self.ledger, "--rhythm-plan", path,
                "--out", self.out)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertFalse(os.path.exists(self.out))

    def test_generation_duration_recorded(self):
        path = self._write(good_fast_shots())
        p = run("plan_shots.py", "--ledger", self.ledger, "--rhythm-plan", path,
                "--min-generation-seconds", "4", "--out", self.out)
        self.assertEqual(p.returncode, 0, p.stdout)
        with open(self.out, encoding="utf-8") as fh:
            data = json.load(fh)
        expected = {s["shot_id"]: s["duration_seconds"] for s in good_fast_shots()}
        for s in data["shots"]:
            self.assertEqual(s["duration_seconds"], expected[s["shot_id"]])
            self.assertGreaterEqual(s["generation_duration_seconds"], 4)


class TestBuildCutPlan(unittest.TestCase):
    def test_cut_map_and_design_follow_final_durations(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "shot_ledger.json")
            cut_map = os.path.join(tmp, "cut_map.json")
            design = os.path.join(tmp, "timeline_design.json")
            with open(ledger, "w", encoding="utf-8") as fh:
                json.dump({"shots": [
                    {"shot_id": "E1S01", "duration_seconds": 2,
                     "generation_duration_seconds": 4},
                    {"shot_id": "E1S02", "duration_seconds": 3,
                     "generation_duration_seconds": 4},
                ]}, fh)
            p = run("build_cut_plan.py", "--shot-ledger", ledger,
                    "--out-cut-map", cut_map, "--timeline", "tl-test",
                    "--out-design", design)
            self.assertEqual(p.returncode, 0, p.stdout)
            with open(cut_map, encoding="utf-8") as fh:
                rows = json.load(fh)["shots"]
            self.assertEqual([(r["start"], r["end"]) for r in rows],
                             [(0.0, 2.0), (2.0, 5.0)])
            with open(design, encoding="utf-8") as fh:
                data = json.load(fh)
            self.assertEqual(data["timeline"], "tl-test")
            self.assertEqual(data["trims"]["E1S01"]["source_out"], 2.0)
            self.assertEqual(data["trims"]["E1S02"]["source_out"], 3.0)

    def test_duplicate_shot_id_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "shot_ledger.json")
            cut_map = os.path.join(tmp, "cut_map.json")
            with open(ledger, "w", encoding="utf-8") as fh:
                json.dump({"shots": [
                    {"shot_id": "E1S01", "duration_seconds": 2},
                    {"shot_id": "E1S01", "duration_seconds": 3},
                ]}, fh)
            p = run("build_cut_plan.py", "--shot-ledger", ledger,
                    "--out-cut-map", cut_map)
            self.assertEqual(p.returncode, 1, p.stdout)
            self.assertIn("重复", p.stdout)
            self.assertFalse(os.path.exists(cut_map))

    def test_final_longer_than_generation_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "shot_ledger.json")
            cut_map = os.path.join(tmp, "cut_map.json")
            with open(ledger, "w", encoding="utf-8") as fh:
                json.dump({"shots": [{"shot_id": "E1S01", "duration_seconds": 5,
                                      "generation_duration_seconds": 4}]}, fh)
            p = run("build_cut_plan.py", "--shot-ledger", ledger,
                    "--out-cut-map", cut_map)
            self.assertEqual(p.returncode, 1, p.stdout)
            self.assertFalse(os.path.exists(cut_map))


class TestShotPlanFailClosed(unittest.TestCase):
    def test_corrupt_story_is_fail_not_warn(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "shot_ledger.json")
            bad_story = os.path.join(tmp, "story_package.json")
            with open(ledger, "w", encoding="utf-8") as fh:
                json.dump({"tier": "rhythm", "target_duration": 2,
                           "shots": [{"shot_id": "E1S01", "duration_seconds": 2,
                                      "beat_id": "B1", "speech": ""}]}, fh)
            with open(bad_story, "w", encoding="utf-8") as fh:
                fh.write("{ broken")
            p = run("audit_shot_plan.py", "--ledger", ledger, "--story", bad_story)
            self.assertEqual(p.returncode, 1, p.stdout)
            self.assertIn("故事包", p.stdout)


class TestPlanShotsLedgerMatch(unittest.TestCase):
    def test_scene_ledger_id_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            rhythm = os.path.join(tmp, "rhythm_plan.json")
            ledger = os.path.join(tmp, "scene_ledger.json")
            out = os.path.join(tmp, "shot_ledger.json")
            with open(rhythm, "w", encoding="utf-8") as fh:
                json.dump(recipe(good_fast_shots()), fh, ensure_ascii=False)
            with open(ledger, "w", encoding="utf-8") as fh:
                json.dump({"scenes": [{"scene_id": "E1S01"}]}, fh)
            p = run("plan_shots.py", "--ledger", ledger, "--rhythm-plan", rhythm,
                    "--out", out)
            self.assertEqual(p.returncode, 1, p.stdout)
            self.assertFalse(os.path.exists(out))


class TestProductionDraftGate(unittest.TestCase):
    def test_missing_draft_fails(self):
        p = run("check_production_draft.py", "--production", "no-such-draft.md")
        self.assertEqual(p.returncode, 2, p.stdout)

    def test_minimal_draft_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            draft = os.path.join(tmp, "ep1-导演生产稿.md")
            ledger = os.path.join(tmp, "shot_ledger.json")
            with open(draft, "w", encoding="utf-8") as fh:
                fh.write(
                    "## 剧本切分总账\n- [SEG-01] 第1场：门口\n\n"
                    "## 人物档案锚\n- [C1] 林川：27岁\n\n"
                    "## 场景档案锚\n- [S1] 门口：室外\n\n"
                    "## 总分镜走表\n| 1 | 4s |\n\n"
                    "## 逐镜块\n### 分镜 01 ｜ 00:00–00:04 ｜ 4秒 ｜ 场景 S1 ｜ 人物 C1 ｜ 开场\n"
                    "**exec**\nrecipe：none\ncovers：SEG-01\n"
                    "scene_anchor：S1 门口\nlight：侧光约4300K\n\n"
                    "## 词库对齐\n")
            with open(ledger, "w", encoding="utf-8") as fh:
                json.dump({"shots": [{"shot_id": "E1S01"}]}, fh)
            p = run("check_production_draft.py", "--production", draft,
                    "--shot-ledger", ledger)
            self.assertEqual(p.returncode, 0, p.stdout)

    def test_missing_section_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            draft = os.path.join(tmp, "ep1-导演生产稿.md")
            with open(draft, "w", encoding="utf-8") as fh:
                fh.write("## 逐镜块\n### 分镜 01 ｜ 00:00–00:04 ｜ 4秒 ｜ 场景 S1 ｜ 人物 C1 ｜ 开场\n")
            p = run("check_production_draft.py", "--production", draft)
            self.assertEqual(p.returncode, 1, p.stdout)


class TestPromptProvenance(unittest.TestCase):
    @staticmethod
    def _sha(path):
        import hashlib
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            h.update(fh.read())
        return h.hexdigest()

    def test_handwritten_prompts_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            prompts = os.path.join(tmp, "prompts.json")
            with open(prompts, "w", encoding="utf-8") as fh:
                json.dump({"E1S01": {}}, fh)
            p = run("audit_prompt_provenance.py", "--prompts", prompts)
            self.assertEqual(p.returncode, 1, p.stdout)
            self.assertIn("手写", p.stdout)

    def test_empty_provenance_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            prompts = os.path.join(tmp, "prompts.json")
            prov = os.path.join(tmp, "prompts_provenance.json")
            with open(prompts, "w", encoding="utf-8") as fh:
                json.dump({"E1S01": {}}, fh)
            with open(prov, "w", encoding="utf-8") as fh:
                json.dump({}, fh)
            p = run("audit_prompt_provenance.py", "--prompts", prompts)
            self.assertEqual(p.returncode, 1, p.stdout)
            self.assertIn("空", p.stdout)

    def test_compiled_provenance_passes_and_tamper_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            prompts = os.path.join(tmp, "prompts.json")
            ledger = os.path.join(tmp, "shot_ledger.json")
            prov = os.path.join(tmp, "prompts_provenance.json")
            with open(prompts, "w", encoding="utf-8") as fh:
                json.dump({"E1S01": {"image_prompt": {"scene": "门口"}}}, fh)
            with open(ledger, "w", encoding="utf-8") as fh:
                json.dump({"shots": [{"shot_id": "E1S01"}]}, fh)
            with open(prov, "w", encoding="utf-8") as fh:
                json.dump({"source": "compile_prompts", "anchor_style": "plain",
                           "legacy": False, "shots": 1,
                           "prompts_sha256": self._sha(prompts),
                           "shot_ledger_sha256": self._sha(ledger)}, fh)
            p = run("audit_prompt_provenance.py", "--prompts", prompts,
                    "--shot-ledger", ledger)
            self.assertEqual(p.returncode, 0, p.stdout)
            with open(prompts, "a", encoding="utf-8") as fh:
                fh.write(" ")
            p = run("audit_prompt_provenance.py", "--prompts", prompts,
                    "--shot-ledger", ledger)
            self.assertEqual(p.returncode, 1, p.stdout)
            self.assertIn("hash", p.stdout.lower())


class TestAssetDetailGate(unittest.TestCase):
    def test_detailed_character_prompt_passes(self):
        versions = {"characters": {"林川": {"versions": [{
            "prompt": "Style: 真人实拍写实都市短剧。27岁男性，身高约178厘米，"
                      "体型偏瘦，黑色短发，方形脸，肤色偏白，穿深灰风衣、"
                      "白色衬衫、黑色直筒裤和黑色皮鞋，左手腕戴黑色腕表。",
            "aspect_ratio": "9:16",
        }]}}}
        fails, _warns, total = audit_artifacts.check_assets(versions, "9:16")
        self.assertEqual(total, 1)
        self.assertEqual(fails, [])

    def test_vague_character_prompt_fails(self):
        versions = {"characters": {"林川": {"versions": [{
            "prompt": "Style: 实拍。角色林川。",
            "aspect_ratio": "9:16",
        }]}}}
        fails, _warns, _total = audit_artifacts.check_assets(versions, "9:16")
        self.assertTrue(any("细节不足" in f for f in fails), fails)

    def test_empty_style_block_fails(self):
        versions = {"characters": {"林川": {"versions": [{
            "prompt": "Style: \n\n27岁男性，身高约178厘米，黑色短发，深灰风衣。",
            "aspect_ratio": "9:16",
        }]}}}
        fails, _warns, _total = audit_artifacts.check_assets(versions, "9:16")
        self.assertTrue(any("风格块" in f for f in fails), fails)


class TestProjectMetaGate(unittest.TestCase):
    def _project(self, tmp, style="写实都市短剧", grid=False):
        build = os.path.join(tmp, "build")
        os.makedirs(build, exist_ok=True)
        profile = {
            "archetype": "script_driven",
            "content_mode": "drama",
            "generation_mode": "storyboard",
            "aspect_ratio": "9:16",
            "target_duration_seconds": 10,
            "production_profile": "short_drama",
            "workflow_shape": ["image_to_video"],
            "narration_delivery": "none",
            "grid_storyboard": False,
            "style": style,
            "artifacts": {"story_package": "a", "shot_ledger": "b",
                          "production_script": "c"},
        }
        project = {
            "style": style, "content_mode": "drama",
            "generation_mode": "storyboard", "aspect_ratio": "9:16",
            "grid_storyboard": grid, "episodes": [{"episode": 1}],
            "characters": {"老赵": {}}, "scenes": {"门口": {}}, "props": {"雨伞": {}},
        }
        with open(os.path.join(build, "project_profile.json"), "w", encoding="utf-8") as fh:
            json.dump(profile, fh, ensure_ascii=False)
        with open(os.path.join(build, "project.json"), "w", encoding="utf-8") as fh:
            json.dump(project, fh, ensure_ascii=False)

    def test_empty_style_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._project(tmp, style="")
            p = run("check_project_profile.py", "--project", tmp, "--stage", "plan")
            self.assertEqual(p.returncode, 1, p.stdout)
            self.assertIn("style 为空", p.stdout)

    def test_grid_without_waiver_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._project(tmp, grid=True)
            p = run("check_project_profile.py", "--project", tmp, "--stage", "plan")
            self.assertEqual(p.returncode, 1, p.stdout)
            self.assertIn("宫格", p.stdout)

    def test_consistent_project_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._project(tmp)
            p = run("check_project_profile.py", "--project", tmp, "--stage", "plan")
            self.assertEqual(p.returncode, 0, p.stdout)


class TestAssetLayoutGate(unittest.TestCase):
    def _project(self, tmp, kind, grid):
        from PIL import Image, ImageDraw
        os.makedirs(os.path.join(tmp, kind), exist_ok=True)
        img = Image.new("RGB", (400, 400), (240, 240, 240))
        if grid:
            d = ImageDraw.Draw(img)
            d.rectangle([198, 0, 202, 400], fill=(0, 0, 0))
            d.rectangle([0, 198, 400, 202], fill=(0, 0, 0))
        else:
            d = ImageDraw.Draw(img)
            d.ellipse([120, 120, 280, 280], fill=(180, 170, 160))
        img.save(os.path.join(tmp, kind, "sheet.png"))
        field = {"scenes": "scene_sheet", "characters": "character_sheet"}[kind]
        with open(os.path.join(tmp, "project.json"), "w", encoding="utf-8") as fh:
            json.dump({kind: {"测试": {field: "%s/sheet.png" % kind}}}, fh,
                      ensure_ascii=False)

    def test_scene_grid_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._project(tmp, "scenes", grid=True)
            p = run("audit_asset_layout.py", "--project", tmp)
            self.assertEqual(p.returncode, 1, p.stdout)
            self.assertIn("多格", p.stdout)

    def test_single_scene_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._project(tmp, "scenes", grid=False)
            p = run("audit_asset_layout.py", "--project", tmp)
            self.assertEqual(p.returncode, 0, p.stdout)

    def test_character_grid_is_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._project(tmp, "characters", grid=True)
            p = run("audit_asset_layout.py", "--project", tmp)
            self.assertEqual(p.returncode, 0, p.stdout)
            self.assertIn("放行", p.stdout)


class TestAssetNameGate(unittest.TestCase):
    def _run(self, tmp, mode, plan):
        project = {"generation_mode": mode,
                   "characters": {"阿芳": {}},
                   "scenes": {"阿芳女装店" if mode == "reference_video" else "女装店": {}},
                   "props": {"简历": {}}}
        pj = os.path.join(tmp, "project.json")
        sp = os.path.join(tmp, "script_plan.json")
        with open(pj, "w", encoding="utf-8") as fh:
            json.dump(project, fh, ensure_ascii=False)
        with open(sp, "w", encoding="utf-8") as fh:
            json.dump(plan, fh, ensure_ascii=False)
        return run("audit_asset_names.py", "--project-json", pj, "--script-plan", sp)

    def test_reference_dialogue_asset_name_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._run(tmp, "reference_video", {"video_units": [{
                "unit_id": "E1U01", "scenes": ["阿芳女装店"],
                "text": "@[阿芳]{把简历投出去}"}]})
            self.assertEqual(p.returncode, 1, p.stdout)
            self.assertIn("场景名", p.stdout)
            self.assertIn("简历", p.stdout)

    def test_storyboard_dialogue_asset_name_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._run(tmp, "storyboard", {"scenes": [{
                "scene_id": "E1S01", "scenes": ["女装店"],
                "utterances": [{"speaker": "阿芳", "text": "把简历投出去"}]}]})
            self.assertEqual(p.returncode, 0, p.stdout)
            self.assertIn("WARN", p.stdout)


class TestPromptSubjectGate(unittest.TestCase):
    DRAFT = (
        "## 人物档案锚\n- [C1] 老赵：55岁\n- [C2] 林川：27岁\n\n"
        "## 场景档案锚\n- [S1] 门口：室外\n\n"
        "## 逐镜块\n"
        "### 分镜 01 ｜ 00:00–00:04 ｜ 4秒 ｜ 场景 S1 ｜ 人物 C1,C2 ｜ 老赵说话\n"
        "**exec**\nrecipe：none\ncovers：SEG-01\n"
        "subject：C1 老赵，穿深蓝西装；C2 林川，穿深灰风衣\n"
        "action：老赵抬手拦住林川\nshot：中景，固定，50mm\n"
        "scene_anchor：S1 门口：室外\nlight：阴天侧光约4300K\n\n"
        "### 分镜 02 ｜ 00:04–00:06 ｜ 2秒 ｜ 场景 S1 ｜ 人物 C1,C2 ｜ 林川反应\n"
        "**exec**\nrecipe：none\ncovers：SEG-02\n"
        "subject：C1 老赵，穿深蓝西装；C2 林川，穿深灰风衣\n"
        "action：林川挑了一下眉，没有后退\nshot：近景，缓推，85mm\n"
        "scene_anchor：S1 门口：室外\nlight：阴天侧光约4300K\n"
    )

    def _inputs(self, tmp):
        draft = os.path.join(tmp, "ep1-导演生产稿.md")
        ledger = os.path.join(tmp, "shot_ledger.json")
        prompts = os.path.join(tmp, "prompts.json")
        with open(draft, "w", encoding="utf-8") as fh:
            fh.write(self.DRAFT)
        with open(ledger, "w", encoding="utf-8") as fh:
            json.dump({"shots": [
                {"shot_id": "E1S01", "type": "speaker", "speaker": "老赵"},
                {"shot_id": "E1S02", "type": "reaction", "speaker": ""},
            ]}, fh, ensure_ascii=False)
        return draft, ledger, prompts

    def test_subject_bound_prompts_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            draft, ledger, prompts = self._inputs(tmp)
            with open(prompts, "w", encoding="utf-8") as fh:
                json.dump({
                    "E1S01": {"image_prompt": {"scene": "画面主体是老赵（说话人），"
                                                       "林川在画面另一侧。老赵抬手拦住林川。"
                                                       "避免画面文字。"}},
                    "E1S02": {"image_prompt": {"scene": "画面主体是林川（反应），"
                                                       "老赵在画面另一侧。林川挑了一下眉。"
                                                       "避免画面文字。"}},
                }, fh, ensure_ascii=False)
            p = run("audit_prompt_subject.py", "--prompts", prompts,
                    "--production", draft, "--shot-ledger", ledger)
            self.assertEqual(p.returncode, 0, p.stdout)

    def test_wrong_subject_and_duplicate_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            draft, ledger, prompts = self._inputs(tmp)
            generic = "老赵，林川，眼神落在对方。避免画面文字。"
            with open(prompts, "w", encoding="utf-8") as fh:
                json.dump({"E1S01": {"image_prompt": {"scene": generic}},
                           "E1S02": {"image_prompt": {"scene": generic}}},
                          fh, ensure_ascii=False)
            p = run("audit_prompt_subject.py", "--prompts", prompts,
                    "--production", draft, "--shot-ledger", ledger)
            self.assertEqual(p.returncode, 1, p.stdout)
            self.assertIn("主体应为「林川」", p.stdout)
            self.assertIn("逐字相同", p.stdout)

    def test_missing_text_guard_now_passes(self):
        # 2026-10-30：正向 scene 不再写“避免画面文字”（点名文字会诱导烧字）；
        # 文字问题改由 audit_storyboard_design.py 检查。
        with tempfile.TemporaryDirectory() as tmp:
            draft, ledger, prompts = self._inputs(tmp)
            with open(prompts, "w", encoding="utf-8") as fh:
                json.dump({
                    "E1S01": {"image_prompt": {"scene": "画面主体是老赵（说话人）。"}},
                    "E1S02": {"image_prompt": {"scene": "画面主体是林川（反应）。"}},
                }, fh, ensure_ascii=False)
            p = run("audit_prompt_subject.py", "--prompts", prompts,
                    "--production", draft, "--shot-ledger", ledger)
            self.assertEqual(p.returncode, 0, p.stdout)


class TestPromptSubjectFailClosed(unittest.TestCase):
    def _run_one(self, action, typ, speaker, prompts, focus=None, draft_focus=None):
        with tempfile.TemporaryDirectory() as tmp:
            draft = os.path.join(tmp, "ep1-导演生产稿.md")
            ledger = os.path.join(tmp, "shot_ledger.json")
            pfile = os.path.join(tmp, "prompts.json")
            with open(draft, "w", encoding="utf-8") as fh:
                fh.write(
                    "## 人物档案锚\n- [C1] 老赵：55岁\n- [C2] 林川：27岁\n\n"
                    "## 场景档案锚\n- [S1] 门口：室外\n\n"
                    "## 逐镜块\n"
                    "### 分镜 01 ｜ 00:00–00:04 ｜ 4秒 ｜ 场景 S1 ｜ 人物 C1,C2 ｜ 动作\n"
                    "**exec**\nrecipe：none\ncovers：SEG-01\n"
                    "subject：C1 老赵，穿深蓝西装；C2 林川，穿深灰风衣\n"
                    "action：%s\n%s"
                    "shot：中景，固定，50mm\n"
                    "scene_anchor：S1 门口：室外\nlight：阴天侧光约4300K\n"
                    % (action, "focus：%s\n" % draft_focus if draft_focus else ""))
            rec = {"shot_id": "E1S01", "type": typ, "speaker": speaker}
            if focus:
                rec["focus"] = focus
            with open(ledger, "w", encoding="utf-8") as fh:
                json.dump({"shots": [rec]}, fh, ensure_ascii=False)
            with open(pfile, "w", encoding="utf-8") as fh:
                json.dump(prompts, fh, ensure_ascii=False)
            return run("audit_prompt_subject.py", "--prompts", pfile,
                       "--production", draft, "--shot-ledger", ledger)

    def test_speaker_action_names_other_character_fails(self):
        p = self._run_one(
            "林川抬手拦住老赵", "speaker", "老赵",
            {"E1S01": {"image_prompt": {"scene": "画面主体是老赵。避免画面文字。"},
                       "video_prompt": {"action": "林川抬手拦住老赵"}}})
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("推不出主体", p.stdout)

    def test_reaction_focus_overrides_ambiguous_action(self):
        p = self._run_one(
            "老赵、林川对视", "reaction", "",
            {"E1S01": {"image_prompt": {"scene": "画面主体是林川。避免画面文字。"},
                       "video_prompt": {"action": "老赵、林川对视"}}},
            focus="林川")
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_reaction_exec_focus_anchor_is_resolved(self):
        p = self._run_one(
            "老赵、林川对视", "reaction", "",
            {"E1S01": {"image_prompt": {"scene": "画面主体是林川。避免画面文字。"},
                       "video_prompt": {"action": "老赵、林川对视"}}},
            draft_focus="C2 林川")
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_long_negative_text_list_fails(self):
        p = self._run_one(
            "老赵抬手拦住林川", "speaker", "老赵",
            {"E1S01": {"image_prompt": {"scene": "画面主体是老赵。避免画面文字。"},
                       "video_prompt": {"action": "老赵抬手拦住林川\n"
                                                   "Avoid: 字幕，汉字，数字，水印"}}})
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("长负向词", p.stdout)


class TestRunGatesWiring(unittest.TestCase):
    def test_reference_video_skips_pipeline_counts(self):
        self.assertIn("pipeline_counts", run_gates.REF_VIDEO_NA)

    def test_letterbox_gates_exist(self):
        keys = {g["key"] for g in run_gates.gates()}
        self.assertIn("letterbox_storyboard", keys)
        self.assertIn("letterbox_video", keys)

    def test_content_gates_run_before_generate(self):
        stages = {g["key"]: g["stage"] for g in run_gates.gates()}
        self.assertEqual(stages["fidelity"], "compile")
        self.assertEqual(stages["episode_cut"], "compile")
        self.assertEqual(stages["episode_cut_media"], "deliver")

    def test_production_and_provenance_gates_exist(self):
        keys = {g["key"] for g in run_gates.gates()}
        self.assertIn("production_draft", keys)
        self.assertIn("prompt_provenance", keys)
        self.assertIn("prompt_subject", keys)
        self.assertIn("production_draft", run_gates.REF_VIDEO_NA)
        self.assertIn("prompt_provenance", run_gates.REF_VIDEO_NA)
        self.assertIn("prompt_subject", run_gates.REF_VIDEO_NA)

    def test_h3_gate_is_reference_video_only(self):
        gate = next(g for g in run_gates.gates() if g["key"] == "h3_prompt")
        self.assertEqual(gate.get("only_gen_mode"), "reference_video")

    def test_strict_reference_passed_to_shot_intent(self):
        gate = next(g for g in run_gates.gates() if g["key"] == "shot_intent")
        class C:
            root = "."
            intents = "i.json"
            story = "s.json"
            prompts = "p.json"
            args = type("A", (), {"mode": "B"})()
        self.assertIn("--strict-reference", gate["cmd"](C()))


class TestReviewFootage(unittest.TestCase):
    def _unit(self, **kw):
        unit = {"unit_id": "E1S01", "version": 1, "available_versions": [1],
                "status": "ok", "frame_count": 6, "sheets": [],
                "signals": {"duration_seconds": 4.4, "black": [], "freeze": [],
                            "cuts": [], "shots": 1}}
        unit.update(kw)
        return unit

    def _run(self, payload, *extra):
        with tempfile.TemporaryDirectory() as tmp:
            inp = os.path.join(tmp, "raw.json")
            out = os.path.join(tmp, "review.json")
            with open(inp, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False)
            p = run("review_footage.py", "--input", inp, "--out", out, *extra)
            report = None
            if os.path.isfile(out):
                with open(out, encoding="utf-8") as fh:
                    report = json.load(fh)
            return p, report

    def test_nested_payload_passes(self):
        p, report = self._run({"inspect_video_units": {
            "frame_budget_per_unit": 6, "units": [self._unit()]}})
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(report["units"][0]["unit_id"], "E1S01")
        self.assertEqual(report["findings"], [])

    def test_missing_video_fails(self):
        p, report = self._run({"units": [self._unit(status="video_missing")]})
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertEqual(report["findings"][0]["code"], "status")

    def test_black_warns_by_default_and_fails_in_strict(self):
        bad = self._unit(signals={"duration_seconds": 4.4,
                                  "black": [{"start": 0.0, "end": 1.2}],
                                  "freeze": [], "cuts": [], "shots": 1})
        p, report = self._run({"units": [bad]})
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(report["findings"][0]["level"], "warn")
        p2, report2 = self._run({"units": [bad]}, "--strict")
        self.assertEqual(p2.returncode, 1, p2.stdout)
        self.assertEqual(report2["findings"][0]["level"], "fail")

    def test_unit_range_expands(self):
        import review_footage
        self.assertEqual(review_footage.parse_units("E1S01-E1S03"),
                         ["E1S01", "E1S02", "E1S03"])
        self.assertEqual(review_footage.parse_units("E1U1-E1U3"),
                         ["E1U1", "E1U2", "E1U3"])


class TestArcReelTools(unittest.TestCase):
    def _args(self, **kw):
        import argparse
        base = dict(script=None, episode_id=None, path=None, type=None,
                    unit_id=None, unit_ids=None, target_scope=None,
                    timeline=None, revision=None, name=None, source=None,
                    source_timeline=None, ops_file=None, base_revision=None,
                    summary=None, narration=None, burn_subtitles=False,
                    table=None, old_name=None, new_name=None, target=None,
                    as_derivative=False, apply=False, patch_file=None,
                    confirmed_durations=None, yes=False, out=None, json=False,
                    batch_id=None, field=None, value=None, text_file=None,
                    replacements_file=None, script_revision=None,
                    names=None, all=False, grid_ids=None,
                    resource_type=None, edits_file=None,
                    doc_type=None, draft_revision=None, content_file=None,
                    accept_formal_revision=None, overwrite_revision=None,
                    expected_revision=None, confirm_consumed=False,
                    project="p")
        base.update(kw)
        return argparse.Namespace(**base)

    def test_caps_maps_to_tool(self):
        import arcreel_tools
        self.assertEqual(arcreel_tools.build_request("caps", self._args())[0],
                         "get_video_capabilities")

    def test_script_filename_from_episode(self):
        import arcreel_tools
        tool, payload = arcreel_tools.build_request(
            "script", self._args(episode_id=2))
        self.assertEqual(tool, "get_episode_script")
        self.assertEqual(payload, {"script": "episode_2.json"})

    def test_render_defaults_no_subtitles(self):
        import arcreel_tools
        tool, payload = arcreel_tools.build_request(
            "render", self._args(timeline="tl-1"))
        self.assertEqual(tool, "render_final_cut")
        self.assertEqual(payload["timeline"], "tl-1")
        self.assertFalse(payload["burn_subtitles"])
        self.assertNotIn("narration", payload)

    def test_preview_videos_uses_selected_scope(self):
        import arcreel_tools
        tool, payload = arcreel_tools.build_request(
            "preview-videos", self._args(episode_id=1, unit_ids="E1S01,E1S02"))
        self.assertEqual(tool, "generate_videos")
        self.assertTrue(payload["preview"])
        self.assertEqual(payload["target"],
                         {"scope": "selected", "ids": ["E1S01", "E1S02"]})

    def test_merge_defaults_to_dry_run(self):
        import arcreel_tools
        tool, payload = arcreel_tools.build_request(
            "merge-asset", self._args(table="characters", source="A", target="B"))
        self.assertEqual(tool, "merge_asset")
        self.assertTrue(payload["dry_run"])
        _, applied = arcreel_tools.build_request(
            "merge-asset", self._args(table="characters", source="A",
                                      target="B", apply=True))
        self.assertFalse(applied["dry_run"])

    def test_edit_timeline_reads_ops_file(self):
        import arcreel_tools
        with tempfile.TemporaryDirectory() as tmp:
            ops = os.path.join(tmp, "ops.json")
            with open(ops, "w", encoding="utf-8") as fh:
                json.dump({"operations": [{"op": "set_volume",
                                           "clip_id": "c1", "volume": 0.3}]}, fh)
            tool, payload = arcreel_tools.build_request(
                "edit-timeline", self._args(timeline="tl-1", ops_file=ops))
            self.assertEqual(tool, "edit_timeline")
            self.assertEqual(payload["operations"][0]["op"], "set_volume")

    def test_write_command_requires_yes(self):
        p = run("arcreel_tools.py", "render", "--project", "p",
                "--timeline", "tl-1")
        self.assertEqual(p.returncode, 2)
        self.assertIn("--yes", p.stderr + p.stdout)

    def test_project_and_batch_are_read_only(self):
        import arcreel_tools
        self.assertEqual(arcreel_tools.build_request("project", self._args())[0],
                         "get_project_content")
        tool, payload = arcreel_tools.build_request(
            "batch", self._args(batch_id="b-1"))
        self.assertEqual(tool, "get_generation_batch")
        self.assertEqual(payload, {"batch_id": "b-1"})

    def test_patch_script_requires_revision(self):
        import arcreel_tools
        with self.assertRaises(arcreel_tools.ToolError):
            arcreel_tools.build_request("patch-script",
                                        self._args(episode_id=1))
        with tempfile.TemporaryDirectory() as tmp:
            ops = os.path.join(tmp, "ops.json")
            with open(ops, "w", encoding="utf-8") as fh:
                json.dump([{"op": "update", "id": "E1S01",
                            "fields": {"text": "新台词"}}], fh)
            tool, payload = arcreel_tools.build_request(
                "patch-script", self._args(episode_id=1, ops_file=ops,
                                           script_revision="sha256-v1:abc"))
            self.assertEqual(tool, "patch_episode_script")
            self.assertEqual(payload["script"], "episode_1.json")
            self.assertEqual(payload["base_revision"], "sha256-v1:abc")
            self.assertEqual(len(payload["operations"]), 1)

    def test_patch_meta_and_cancel_batch(self):
        import arcreel_tools
        tool, payload = arcreel_tools.build_request(
            "patch-meta", self._args(episode_id=2, field="title", value="新标题"))
        self.assertEqual(tool, "patch_episode_meta")
        self.assertEqual(payload, {"script": "episode_2.json",
                                   "field": "title", "value": "新标题"})
        tool, payload = arcreel_tools.build_request(
            "cancel-batch", self._args(batch_id="b-2"))
        self.assertEqual(tool, "cancel_generation_batch")

    def test_edit_source_prefers_text_file(self):
        import arcreel_tools
        with tempfile.TemporaryDirectory() as tmp:
            text = os.path.join(tmp, "source.txt")
            with open(text, "w", encoding="utf-8") as fh:
                fh.write("新的源文")
            tool, payload = arcreel_tools.build_request(
                "edit-source", self._args(path="source/episode_1.txt",
                                          text_file=text,
                                          script_revision="sha256-v1:x"))
            self.assertEqual(tool, "edit_source_text")
            self.assertEqual(payload["filename"], "episode_1.txt")
            self.assertEqual(payload["text"], "新的源文")
            self.assertEqual(payload["revision"], "sha256-v1:x")


class TestGenerationTools(unittest.TestCase):
    def _args(self, **kw):
        return TestArcReelTools()._args(**kw)

    def test_generate_assets_selected_names(self):
        import arcreel_tools
        tool, payload = arcreel_tools.build_request(
            "generate-assets", self._args(type="character",
                                          names="老赵,林川"))
        self.assertEqual(tool, "generate_assets")
        self.assertEqual(payload, {"type": "character",
                                   "names": ["老赵", "林川"]})

    def test_generate_assets_episode_mode(self):
        import arcreel_tools
        _, payload = arcreel_tools.build_request(
            "generate-assets", self._args(episode_id=2))
        self.assertEqual(payload, {"episode_id": 2})

    def test_generate_storyboards_segment_ids(self):
        import arcreel_tools
        tool, payload = arcreel_tools.build_request(
            "generate-storyboards", self._args(episode_id=1,
                                               unit_ids="E1S01,E1S02"))
        self.assertEqual(tool, "generate_storyboards")
        self.assertEqual(payload["script"], "episode_1.json")
        self.assertEqual(payload["segment_ids"], ["E1S01", "E1S02"])

    def test_generate_videos_selected_with_confirmation(self):
        import arcreel_tools
        with tempfile.TemporaryDirectory() as tmp:
            conf = os.path.join(tmp, "conf.json")
            with open(conf, "w", encoding="utf-8") as fh:
                json.dump({"E1S01": 4}, fh)
            tool, payload = arcreel_tools.build_request(
                "generate-videos", self._args(episode_id=1,
                                              unit_ids="E1S01",
                                              force=True,
                                              confirmed_durations=conf))
            self.assertEqual(tool, "generate_videos")
            self.assertEqual(payload["target"],
                             {"scope": "selected", "ids": ["E1S01"]})
            self.assertTrue(payload["force"])
            self.assertEqual(payload["confirmed_request_durations"],
                             {"E1S01": 4})

    def test_generate_grid_defaults_to_preview(self):
        import arcreel_tools
        _, payload = arcreel_tools.build_request(
            "generate-grid", self._args(episode_id=1))
        self.assertTrue(payload["list_only"])
        _, applied = arcreel_tools.build_request(
            "generate-grid", self._args(episode_id=1, apply=True))
        self.assertFalse(applied["list_only"])

    def test_split_grids(self):
        import arcreel_tools
        tool, payload = arcreel_tools.build_request(
            "split-grids", self._args(grid_ids="grid_a,grid_b"))
        self.assertEqual(tool, "split_grids")
        self.assertEqual(payload["grid_ids"], ["grid_a", "grid_b"])

    def test_edit_images_storyboard_needs_script(self):
        import arcreel_tools
        with tempfile.TemporaryDirectory() as tmp:
            edits = os.path.join(tmp, "edits.json")
            with open(edits, "w", encoding="utf-8") as fh:
                json.dump([{"id": "E1S01", "instruction": "把外套改成深蓝"}], fh)
            tool, payload = arcreel_tools.build_request(
                "edit-images", self._args(resource_type="storyboard",
                                          episode_id=1, edits_file=edits))
            self.assertEqual(tool, "edit_images")
            self.assertEqual(payload["script_file"], "episode_1.json")
            self.assertEqual(payload["edits"][0]["id"], "E1S01")


class TestPlanningTools(unittest.TestCase):
    def _args(self, **kw):
        return TestArcReelTools()._args(**kw)

    def test_open_and_discard_draft(self):
        import arcreel_tools
        tool, payload = arcreel_tools.build_request(
            "open-draft", self._args(episode_id=1, doc_type="drama_script_plan"))
        self.assertEqual(tool, "open_draft")
        self.assertEqual(payload, {"episode_id": 1, "doc_type": "drama_script_plan"})
        tool, payload = arcreel_tools.build_request(
            "discard-draft", self._args(episode_id=1, doc_type="drama_script_plan",
                                       draft_revision="dr-1"))
        self.assertEqual(tool, "discard_draft")
        self.assertEqual(payload["base_revision"], "dr-1")

    def test_patch_draft_payload(self):
        import arcreel_tools
        with tempfile.TemporaryDirectory() as tmp:
            content = os.path.join(tmp, "draft.json")
            with open(content, "w", encoding="utf-8") as fh:
                json.dump({"scenes": []}, fh)
            tool, payload = arcreel_tools.build_request(
                "patch-draft", self._args(episode_id=1,
                                          doc_type="drama_script_plan",
                                          draft_revision="dr-2",
                                          content_file=content,
                                          accept_formal_revision="fr-1",
                                          source="null"))
            self.assertEqual(tool, "patch_draft")
            self.assertEqual(payload["content"], {"scenes": []})
            self.assertEqual(payload["accept_formal_revision"], "fr-1")
            self.assertIsNone(payload["source"])

    def test_confirmed_review_and_rebuild(self):
        import arcreel_tools
        tool, payload = arcreel_tools.build_request(
            "confirm-review", self._args(episode_id=2))
        self.assertEqual(tool, "confirm_script_review")
        self.assertNotIn("overwrite_revision", payload)
        _, payload = arcreel_tools.build_request(
            "confirm-review", self._args(episode_id=2,
                                         overwrite_revision="fr-9"))
        self.assertEqual(payload["overwrite_revision"], "fr-9")
        tool, payload = arcreel_tools.build_request(
            "complete-rebuild", self._args(episode_id=2,
                                           expected_revision="null"))
        self.assertEqual(tool, "complete_script_plan_rebuild")
        self.assertIsNone(payload["expected_stale_script_plan_revision"])
        _, payload = arcreel_tools.build_request(
            "complete-rebuild", self._args(episode_id=2,
                                           expected_revision="sha256-v1:abc"))
        self.assertEqual(payload["expected_stale_script_plan_revision"],
                         "sha256-v1:abc")

    def test_reset_planning_and_migration(self):
        import arcreel_tools
        tool, payload = arcreel_tools.build_request(
            "reset-planning", self._args(confirm_consumed=True))
        self.assertEqual(tool, "reset_episode_planning")
        self.assertEqual(payload, {"confirm_consumed": True})
        tool, payload = arcreel_tools.build_request(
            "retry-migration", self._args())
        self.assertEqual(tool, "retry_project_migration")
        self.assertEqual(payload, {})

    def test_plan_episodes_not_wired(self):
        """plan_episodes 调云端文本模型，按红线不接。"""
        import arcreel_tools
        self.assertNotIn("plan-episodes", arcreel_tools.COMMANDS)


class TestTimelineCutMap(unittest.TestCase):
    def _clip(self, cid, unit, start, duration, status="ready"):
        return {"id": cid, "unit_id": unit, "start": start,
                "duration": duration, "status": status}

    def _run(self, payload, *extra):
        with tempfile.TemporaryDirectory() as tmp:
            inp = os.path.join(tmp, "timeline.json")
            out = os.path.join(tmp, "cut_map.json")
            with open(inp, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False)
            p = run("timeline_to_cut_map.py", "--input", inp,
                    "--out-cut-map", out, *extra)
            cut = None
            if os.path.isfile(out):
                with open(out, encoding="utf-8") as fh:
                    cut = json.load(fh)
            return p, cut

    def test_adjacent_same_unit_merges(self):
        p, cut = self._run({"revision": 1, "duration": 5.0, "clips": [
            self._clip("c1", "E1S01", 0.0, 2.0),
            self._clip("c2", "E1S01", 2.0, 1.0),
            self._clip("c3", "E1S02", 3.0, 2.0)]})
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual([r["shot_id"] for r in cut["shots"]],
                         ["E1S01", "E1S02"])
        self.assertEqual(cut["shots"][0]["end"], 3.0)
        self.assertEqual(cut["shots"][0]["clips"], ["c1", "c2"])

    def test_split_nonadjacent_unit_fails(self):
        p, _ = self._run({"clips": [
            self._clip("c1", "E1S01", 0.0, 2.0),
            self._clip("c2", "E1S02", 2.0, 2.0),
            self._clip("c3", "E1S01", 4.0, 2.0)]})
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("不相邻", p.stdout)

    def test_missing_video_fails(self):
        p, _ = self._run({"clips": [
            self._clip("c1", "E1S01", 0.0, 2.0, status="video_missing")]})
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("视频缺失", p.stdout)

    def test_ledger_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            with open(ledger, "w", encoding="utf-8") as fh:
                json.dump({"shots": [
                    {"shot_id": "E1S01", "duration_seconds": 2},
                    {"shot_id": "E1S03", "duration_seconds": 2}]}, fh)
            p, _ = self._run({"clips": [
                self._clip("c1", "E1S01", 0.0, 2.0),
                self._clip("c2", "E1S02", 2.0, 2.0)]}, "--ledger", ledger)
            self.assertEqual(p.returncode, 1, p.stdout)
            self.assertIn("漏镜", p.stdout)
            self.assertIn("多镜", p.stdout)

    def test_ok_with_matching_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            with open(ledger, "w", encoding="utf-8") as fh:
                json.dump({"shots": [
                    {"shot_id": "E1S01", "duration_seconds": 2},
                    {"shot_id": "E1S02", "duration_seconds": 2}]}, fh)
            p, cut = self._run({"duration": 4.0, "clips": [
                self._clip("c1", "E1S01", 0.0, 2.0),
                self._clip("c2", "E1S02", 2.0, 2.0)]}, "--ledger", ledger)
            self.assertEqual(p.returncode, 0, p.stdout)
            self.assertEqual(cut["source"], "arcReel_timeline")


class TestStoryboardDesignGate(unittest.TestCase):
    def _run(self, scene, chars, names=("老赵", "林川")):
        with tempfile.TemporaryDirectory() as tmp:
            prompts = os.path.join(tmp, "prompts.json")
            plan = os.path.join(tmp, "script_plan.json")
            project = os.path.join(tmp, "project.json")
            with open(prompts, "w", encoding="utf-8") as fh:
                json.dump({"E1S01": {"image_prompt": {"scene": scene}}}, fh,
                          ensure_ascii=False)
            with open(plan, "w", encoding="utf-8") as fh:
                json.dump({"scenes": [{"scene_id": "E1S01",
                                       "characters_in_scene": list(chars)}]},
                          fh, ensure_ascii=False)
            with open(project, "w", encoding="utf-8") as fh:
                json.dump({"characters": {n: {} for n in names}}, fh,
                          ensure_ascii=False)
            return run("audit_storyboard_design.py", "--prompts", prompts,
                       "--script-plan", plan, "--project-json", project)

    GOOD = ("Zhao (老赵) and Lin Chuan (林川) stand facing each other in profile, "
            "not looking at the camera, 35mm lens, soft window light, 9:16 vertical.")

    def test_missing_reference_fails(self):
        p = self._run(self.GOOD, ["林川"])
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("没挂参考图", p.stdout)

    def test_camera_facing_fails(self):
        p = self._run(
            "Zhao (老赵) and Lin Chuan (林川) look at the camera, facing each other in profile.",
            ["老赵", "林川"])
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("看镜头", p.stdout)

    def test_good_english_eyeline_passes(self):
        p = self._run(self.GOOD, ["老赵", "林川"])
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_chinese_scene_fails_english_requirement(self):
        p = self._run("老赵和林川相对而立，视线落在对方脸上，不看镜头。",
                      ["老赵", "林川"])
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("不是英文 AI 提示词", p.stdout)

    def test_negated_chinese_text_not_flagged(self):
        p = self._run("老赵和林川相对而立，视线落在对方脸上，不看镜头，牌面没有任何文字。",
                      ["老赵", "林川"])
        self.assertEqual(p.returncode, 1, p.stdout)     # 中文场景本身会因英文要求 FAIL
        self.assertNotIn("文字类词", p.stdout)

    def test_text_word_after_negated_clause_still_fails(self):
        # 「不看镜头」的「不」不能把后一分句的「招牌」也否定掉。
        p = self._run("老赵和林川相对而立，视线落在对方脸上，不看镜头，画面里有招牌。",
                      ["老赵", "林川"])
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("文字类词", p.stdout)

    def test_english_text_word_fails(self):
        p = self._run(
            "Zhao (老赵) and Lin Chuan (林川) stand facing each other in profile, "
            "a sign on the wall behind them, 35mm lens.",
            ["老赵", "林川"])
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("文字类词", p.stdout)

    def test_english_constraint_phrase_not_audited(self):
        p = self._run(
            self.GOOD + " Keep every character's face, hairstyle, clothing and "
            "accessories consistent throughout.",
            ["老赵", "林川"])
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_residual_anchor_fails(self):
        p = self._run(
            "@[老赵] and @[林川] stand facing each other in profile, 35mm lens.",
            ["老赵", "林川"])
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("残留 @[角色]", p.stdout)


class TestFl2vaActionGate(unittest.TestCase):
    def _run(self, action):
        with tempfile.TemporaryDirectory() as tmp:
            prompts = os.path.join(tmp, "prompts.json")
            with open(prompts, "w", encoding="utf-8") as fh:
                json.dump({"E1S01": {"video_prompt": {"action": action}}}, fh,
                          ensure_ascii=False)
            return run("audit_fl2va_action.py", "--prompts", prompts)

    def test_chinese_action_fails(self):
        p = self._run("老赵抬手拦住林川")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("含中文", p.stdout)

    def test_english_action_passes(self):
        p = self._run("The guard raises his hand to block the young man.")
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_avoid_case_insensitive_fails(self):
        p = self._run("The guard raises his hand. AVOID: subtitles")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("Avoid", p.stdout)

    def test_english_text_word_fails(self):
        p = self._run("He reads the sign above the door.")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("文字类词", p.stdout)

    def test_english_constraint_phrase_not_audited(self):
        p = self._run("Lin Chuan nods, lips closed. "
                      "No BGM, no subtitles and no extra dialogue")
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_residual_anchor_fails(self):
        p = self._run("Lin Chuan nods at @[老赵] and stays silent.")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("残留 @[角色]", p.stdout)


class TestLibTvEnglishCompile(unittest.TestCase):
    anchors = {"C1": "林川", "C2": "老赵"}

    def _shot(self, **ex):
        base = {"shot": "中景，固定，50mm", "action": "老赵抬手",
                "light": "暖光 3200K"}
        base.update(ex)
        return {"num": 1, "timecode": "0-4s", "duration": 4, "scene": "门口",
                "chars": ["C1", "C2"], "title": "", "exec": base,
                "frames": {"first": ""}, "raw": ""}

    def test_ai_prompt_en_used_and_anchors_plain(self):
        shot = self._shot(
            ai_prompt_en="@[林川] looks at @[老赵] in profile, 35mm, 9:16 vertical.")
        p, _ = compile_prompts.build_prompts(shot, self.anchors)
        scene = p["image_prompt"]["scene"]
        self.assertNotIn("@[", scene)
        self.assertIn("林川", scene)
        self.assertIn("looks at", scene)

    def test_action_en_used_with_english_constraints(self):
        shot = self._shot(
            action_en="Lin Chuan raises his right hand and points at the carton.")
        p, _ = compile_prompts.build_prompts(
            shot, self.anchors, constraints=["character_lock"])
        action = p["video_prompt"]["action"]
        self.assertIn("Lin Chuan raises", action)
        self.assertIn("Keep every character's face", action)
        self.assertNotIn("人物外貌", action)
        self.assertNotIn("@[", action)


class TestConstraintAuditEnglish(unittest.TestCase):
    TEXT = (
        "## 约束配置\n- default：character_lock\n\n"
        "## 逐镜块\n"
        "### 分镜1｜0-4秒｜4 秒｜门口｜林川，老赵｜林川开口\n"
        "**exec**\n"
        "shot：中景，固定，50mm\n")

    PHRASE = ("Keep every character's face, hairstyle, clothing and accessories "
              "consistent throughout. No face swapping, duplication or cloned bodies.")

    def test_english_phrases_accepted(self):
        prompts = {"E1S01": {
            "image_prompt": {"scene": "Lin Chuan looks at Zhao. " + self.PHRASE},
            "video_prompt": {"action": "Lin Chuan speaks. " + self.PHRASE},
        }}
        fails, _warns, checked = audit_constraints.check(self.TEXT, prompts, 1)
        self.assertEqual(checked, 1)
        self.assertEqual(fails, [])


class TestCutDesignGate(unittest.TestCase):
    GOOD = (
        "### 分镜 01 ｜ 00:00.00–00:03.00 ｜ 3秒 ｜ 场景 S1 ｜ 人物 C2,C1 ｜ 老赵抬手\n\n"
        "画面意图：老赵抬手这一下把林川挡在门外\n\n"
        "**怎么接上一镜**：【与上一镜关系】—（开场）｜【过渡方式】硬切｜"
        "【剪辑动机】老赵抬手到最高点时切，动作接住下一镜\n\n"
        "**exec**\nentry.transition：硬切\n\n"
        "### 分镜 02 ｜ 00:03.00–00:05.50 ｜ 2.5秒 ｜ 场景 S1 ｜ 人物 C1 ｜ 林川站定\n\n"
        "画面意图：林川侧身站定，眼神没有退\n\n"
        "**怎么接上一镜**：【与上一镜关系】连续承接｜【过渡方式】视线切｜"
        "【剪辑动机】顺着老赵的视线方向切到林川的侧脸\n\n"
        "**exec**\nentry.transition：视线切\n")

    def _run(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ep1-导演生产稿.md")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            return run("audit_cut_design.py", path)

    def test_good_design_passes(self):
        p = self._run(self.GOOD)
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_repeated_intent_and_motive_fail(self):
        bad = self.GOOD.replace("老赵抬手这一下把林川挡在门外",
                                "让观众看清这一镜的新信息")
        bad = bad.replace("林川侧身站定，眼神没有退",
                          "让观众看清这一镜的新信息")
        bad = bad.replace("老赵抬手到最高点时切，动作接住下一镜",
                          "让观众看清这一镜的新信息")
        bad = bad.replace("顺着老赵的视线方向切到林川的侧脸",
                          "让观众看清这一镜的新信息")
        p = self._run(bad)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("重复", p.stdout)


class TestSceneRhythmGate(unittest.TestCase):
    def _project(self, slow=True):
        tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(tmp, "build"))
        with open(os.path.join(tmp, "project.json"), "w", encoding="utf-8") as fh:
            json.dump({"rhythm_preset": "fast"}, fh)
        with open(os.path.join(tmp, "build", "script_plan.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"scenes": [
                {"scene_id": "E1S01", "duration_seconds": 4.0,
                 "characters_in_scene": ["老赵", "林川"],
                 "utterances": [{"kind": "dialogue", "speaker": "老赵",
                                 "text": "你找谁？我们厂不收废品"}]},
                {"scene_id": "E1S02", "duration_seconds": 2.5,
                 "characters_in_scene": ["林川"], "utterances": []},
                {"scene_id": "E1S03", "duration_seconds": 2.5,
                 "characters_in_scene": [], "utterances": []},
                {"scene_id": "E1S04", "duration_seconds": 2.5,
                 "characters_in_scene": ["老赵", "林川"],
                 "utterances": [{"kind": "dialogue", "speaker": "林川",
                                 "text": "我找厂长，谈十万把伞"}]},
            ]}, fh, ensure_ascii=False)
        durations = {"E1S01": 3.75 if slow else 2.5,
                     "E1S02": 2.5, "E1S03": 2.5, "E1S04": 2.5}
        with open(os.path.join(tmp, "build", "shot_ledger.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"shots": [{"shot_id": k, "duration_seconds": v}
                                 for k, v in durations.items()]}, fh)
        return tmp

    def test_slow_dialogue_fails(self):
        tmp = self._project(slow=True)
        p = run("audit_shot_rhythm.py", "--project", tmp, "--preset", "fast")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("台词密度", p.stdout)

    def test_scene_mode_reads_scenes_and_passes(self):
        tmp = self._project(slow=False)
        p = run("audit_shot_rhythm.py", "--project", tmp, "--preset", "fast")
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("shots=4", p.stdout)


class TestSpeechCapacity(unittest.TestCase):
    def test_snappy_dialogue_fits(self):
        # 本地 H3 实测 voiced 5–6 字/秒；裁掉首尾静音后 0.2s buffer 足够。
        self.assertLessEqual(
            audit_episode_cut.speech_seconds("你找谁？我们厂不收废品"), 2.82)
        self.assertLessEqual(
            audit_episode_cut.speech_seconds("我找厂长，谈十万把伞"), 2.44)


class TestShotIntentQuality(unittest.TestCase):
    def _run(self, shots, ledger=None):
        with tempfile.TemporaryDirectory() as tmp:
            ipath = os.path.join(tmp, "shot_intents.json")
            with open(ipath, "w", encoding="utf-8") as fh:
                json.dump({"shots": shots}, fh, ensure_ascii=False)
            args = ["--intents", ipath]
            if ledger is not None:
                lpath = os.path.join(tmp, "shot_ledger.json")
                with open(lpath, "w", encoding="utf-8") as fh:
                    json.dump({"shots": ledger}, fh, ensure_ascii=False)
                args += ["--shot-ledger", lpath]
            return run("audit_shot_intent.py", *args)

    def _shot(self, sid, why, change, question, start, end):
        return {
            "shot_id": sid, "beat_id": "B1", "pov": "老赵",
            "duration_seconds": 3,
            "dramatic_question": question,
            "why_this_shot": why,
            "change": change,
            "audience_feeling": "喉咙里先紧了一下，等着对方接不接",
            "speech": "走",
            "information_points": ["老赵抬手拦住林川"],
            "continuity": {"action": {"start_pose": start, "end_pose": end}},
        }

    def test_template_repetition_and_no_change_fail(self):
        why = "用中近景留住老赵、林川这一下的身体反应，让观众先于台词读出结果"
        change = "老赵抬手拦住林川，场上的主动权换了一边"
        q = "老赵抬手拦住林川之后，对方会不会松口？"
        shots = [self._shot("E1S01", why, change, q, "老赵抬手", "老赵抬手"),
                 self._shot("E1S02", why, change, q, "老赵抬手", "老赵抬手")]
        ledger = [{"shot_id": "E1S01", "type": "speaker"},
                  {"shot_id": "E1S02", "type": "reaction"}]
        p = self._run(shots, ledger)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("模板句", p.stdout)
        self.assertIn("复读", p.stdout)
        self.assertIn("start_pose=end_pose", p.stdout)

    def test_unique_intents_pass(self):
        shots = [
            self._shot("E1S01",
                       "用近景压住老赵的视线，让观众先看到他的手而不是脸",
                       "从老赵占上风变成林川不退",
                       "老赵这一挡，林川会不会退？",
                       "手在身侧", "掌心朝外挡在胸口"),
            self._shot("E1S02",
                       "切林川侧脸近景，用背景厂房纵深压出他被围住的感觉",
                       "从林川被挡在门外变成他主动往前半步",
                       "林川不退之后，老赵会不会让路？",
                       "身体朝后", "身体前倾半步"),
        ]
        ledger = [{"shot_id": "E1S01", "type": "speaker"},
                  {"shot_id": "E1S02", "type": "reaction"}]
        p = self._run(shots, ledger)
        self.assertEqual(p.returncode, 0, p.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
