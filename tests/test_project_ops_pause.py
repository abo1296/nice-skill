# -*- coding: utf-8 -*-
"""project_ops.landed_version：暂停时判断 running 任务的产物是否已落盘。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, SCRIPTS)

import project_ops  # noqa: E402


def write_versions(root, files):
    versions = os.path.join(root, "versions")
    os.makedirs(versions, exist_ok=True)
    data = {"reference_videos": {}}
    for unit, rel in files:
        data["reference_videos"][unit] = {
            "current_version": 1,
            "versions": [{"version": 1, "file": rel}],
        }
    with open(os.path.join(versions, "versions.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)


def touch(root, rel, age_seconds=0):
    full = os.path.join(root, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "wb") as fh:
        fh.write(b"video")
    stamp = time.time() - age_seconds
    os.utime(full, (stamp, stamp))
    return full


class LandedVersionTests(unittest.TestCase):
    def test_landed_after_start(self):
        with tempfile.TemporaryDirectory() as root:
            rel = "versions/reference_videos/E1U01_v1.mp4"
            touch(root, rel, age_seconds=10)
            write_versions(root, [("E1U01", rel)])
            task = {"task_type": "reference_video", "resource_id": "E1U01",
                    "started_at": "2026-11-02 08:00:00.000000"}
            # 文件 mtime 是「现在-10s」，任务开始是固定过去时间；用容差覆盖。
            self.assertIsNotNone(project_ops.landed_version(root, task))

    def test_missing_file_is_not_landed(self):
        with tempfile.TemporaryDirectory() as root:
            write_versions(root, [("E1U01", "versions/reference_videos/E1U01_v1.mp4")])
            task = {"task_type": "reference_video", "resource_id": "E1U01",
                    "started_at": "2026-11-02 08:00:00.000000"}
            self.assertIsNone(project_ops.landed_version(root, task))

    def test_file_older_than_start_is_not_landed(self):
        with tempfile.TemporaryDirectory() as root:
            rel = "versions/reference_videos/E1U01_v1.mp4"
            touch(root, rel, age_seconds=3600)
            write_versions(root, [("E1U01", rel)])
            future = time.strftime("%Y-%m-%d %H:%M:%S.000000", time.gmtime(time.time() - 300))
            task = {"task_type": "reference_video", "resource_id": "E1U01",
                    "started_at": future}
            self.assertIsNone(project_ops.landed_version(root, task))

    def test_missing_versions_file(self):
        with tempfile.TemporaryDirectory() as root:
            task = {"task_type": "reference_video", "resource_id": "E1U01",
                    "started_at": "2026-11-02 08:00:00.000000"}
            self.assertIsNone(project_ops.landed_version(root, task))

    def test_unknown_task_type(self):
        with tempfile.TemporaryDirectory() as root:
            task = {"task_type": "unknown", "resource_id": "x", "started_at": ""}
            self.assertIsNone(project_ops.landed_version(root, task))


if __name__ == "__main__":
    unittest.main()
