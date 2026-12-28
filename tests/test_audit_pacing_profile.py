# -*- coding: utf-8 -*-
"""audit_pacing_profile 的纯逻辑回归；不读项目、不出媒体。"""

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

import audit_pacing_profile as app  # noqa: E402


def ledger(profiles=None, scenes=None):
    data = {"episode": 1,
            "scenes": scenes if scenes is not None else [
                {"scene_id": "E1S01", "location": "仓库"},
                {"scene_id": "E1S02", "location": "仓库"},
            ]}
    if profiles is not None:
        data["pacing_profiles"] = profiles
    return data


def codes(items):
    return {item["code"] for item in items}


class AuditPacingProfileTests(unittest.TestCase):
    def test_absent_is_warn_by_default(self):
        errors, warnings, unused = app.audit(ledger())
        self.assertEqual(errors, [])
        self.assertIn("PACING_ABSENT", codes(warnings))
        self.assertEqual(unused, [])

    def test_absent_fails_when_required(self):
        errors, warnings, _ = app.audit(ledger(), require=True)
        self.assertIn("PACING_REQUIRED", codes(errors))

    def test_valid_profile_passes(self):
        data = ledger({"仓库": {"mode": "conversational_tension",
                                 "information_rate": "measured",
                                 "performance_energy": "restrained",
                                 "camera_energy": "low",
                                 "editorial_density": "sparse",
                                 "required_readability": ["reaction_before_cut"]}})
        errors, warnings, unused = app.audit(data, require=True)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])
        self.assertEqual(unused, [])

    def test_invalid_enum_fails(self):
        errors, _, _ = app.audit(ledger({"E1S01": {"mode": "slow_burn"}}))
        self.assertIn("INVALID_ENUM", codes(errors))

    def test_missing_mode_fails(self):
        errors, _, _ = app.audit(ledger({"E1S01": {"camera_energy": "low"}}))
        self.assertIn("MISSING_FIELD", codes(errors))

    def test_bad_readability_fails(self):
        for value in ("reaction_before_cut", [], [""], [1]):
            errors, _, _ = app.audit(ledger({"E1S01": {"mode": "reveal",
                                                        "required_readability": value}}))
            self.assertIn("INVALID_READABILITY", codes(errors), value)

    def test_profile_not_object_fails(self):
        errors, _, _ = app.audit(ledger({"E1S01": "slow"}))
        self.assertIn("PROFILE_NOT_OBJECT", codes(errors))

    def test_empty_profiles_fails(self):
        errors, _, _ = app.audit(ledger({}))
        self.assertIn("PACING_EMPTY", codes(errors))

    def test_unknown_field_warns_not_fails(self):
        errors, warnings, _ = app.audit(ledger({"E1S01": {"mode": "reveal", "tempo_curve": "x"}}))
        self.assertEqual(errors, [])
        self.assertIn("UNKNOWN_FIELD", codes(warnings))

    def test_unused_profile_warns(self):
        errors, warnings, unused = app.audit(ledger({"SC_999": {"mode": "reveal"}}))
        self.assertEqual(errors, [])
        self.assertIn("PROFILE_UNUSED", codes(warnings))
        self.assertEqual(unused, ["SC_999"])

    def test_location_key_covers_multiple_scenes(self):
        data = ledger({"仓库": {"mode": "observation"}})
        errors, warnings, _ = app.audit(data, require=True)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_require_flags_uncovered_scene(self):
        data = ledger({"E1S01": {"mode": "reveal"}})
        errors, _, _ = app.audit(data, require=True)
        self.assertIn("SCENE_WITHOUT_PROFILE", codes(errors))

    def test_no_scenes_fails(self):
        errors, _, _ = app.audit({"pacing_profiles": {"E1S01": {"mode": "reveal"}}})
        self.assertIn("NO_SCENES", codes(errors))

    def test_cli_bad_json_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bad.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{not json")
            result = subprocess.run([sys.executable, os.path.join(SCRIPTS,
                                                                  "audit_pacing_profile.py"),
                                     "--ledger", path],
                                    capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(result.returncode, 2)

    def test_cli_fail_exit_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ledger.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(ledger({"E1S01": {"mode": "nope"}}), fh)
            result = subprocess.run([sys.executable, os.path.join(SCRIPTS,
                                                                  "audit_pacing_profile.py"),
                                     "--ledger", path, "--json"],
                                    capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(result.returncode, 1)
            self.assertEqual(json.loads(result.stdout)["status"], "fail")


if __name__ == "__main__":
    unittest.main()
