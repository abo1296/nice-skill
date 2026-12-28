# -*- coding: utf-8 -*-
"""audit_reference_cut 的编号/时长口径回归；不读项目、不写媒体。"""

from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, SCRIPTS)

import audit_reference_cut as arc  # noqa: E402


class UnitIdTests(unittest.TestCase):
    def test_zero_padded_passes(self):
        fails, warns = arc._check_ids(["E1U01", "E1U02", "E1U03"])
        self.assertEqual(fails, [])
        self.assertEqual(warns, [])

    def test_unpadded_accepted_with_warning(self):
        fails, warns = arc._check_ids(["E1U1", "E1U2", "E1U3"])
        self.assertEqual(fails, [])
        self.assertTrue(any("未零填充" in w for w in warns))

    def test_gap_fails(self):
        fails, _ = arc._check_ids(["E1U01", "E1U03"])
        self.assertTrue(any("不连续" in f for f in fails))

    def test_duplicate_fails(self):
        fails, _ = arc._check_ids(["E1U01", "E1U01"])
        self.assertTrue(any("不连续" in f for f in fails))

    def test_bad_format_fails(self):
        fails, _ = arc._check_ids(["U1", "E1U02"])
        self.assertTrue(any("格式不合法" in f for f in fails))

    def test_other_episode_passes(self):
        fails, warns = arc._check_ids(["E2U01", "E2U02"])
        self.assertEqual(fails, [])
        self.assertEqual(warns, [])

    def test_empty_is_ok(self):
        self.assertEqual(arc._check_ids([]), ([], []))


class DurationTests(unittest.TestCase):
    def test_int_ok(self):
        self.assertIsNone(arc._check_duration(8))

    def test_float_integer_warns(self):
        issue = arc._check_duration(8.0)
        self.assertIsNotNone(issue)
        self.assertEqual(issue[0], "warn")

    def test_float_fraction_fails(self):
        issue = arc._check_duration(8.5)
        self.assertEqual(issue[0], "fail")

    def test_string_fails(self):
        issue = arc._check_duration("8")
        self.assertEqual(issue[0], "fail")

    def test_bool_and_none_ignored(self):
        self.assertIsNone(arc._check_duration(True))
        self.assertIsNone(arc._check_duration(None))


if __name__ == "__main__":
    unittest.main()
