#!/usr/bin/env python3
"""nice-skill 环境自检（离线，只读）。

用法：
    python scripts/nice_doctor.py
    python scripts/nice_doctor.py --json

检查项：
  1. Python 版本（>= 3.11）
  2. ffmpeg / ffprobe 是否在 PATH
  3. skill 关键文件是否齐全
  4. 常用环境变量指向的路径是否存在（未设置时给出对应变量名与说明）

退出码：0 = 没有 FAIL；1 = 有 FAIL。WARN 不影响退出码。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent

# (环境变量, 含义, 是否建议设置)
ENV_CHECKS = [
    ("ARCREEL_PROJECTS_ROOT", "ArcReel 项目目录（含各项目的 characters/scenes/props 等）", True),
    ("ARCREEL_DEPLOY", "ArcReel 的 deploy 目录（含 .env、docker-compose.yml）", True),
    ("ARCREEL_BASE_URL", "ArcReel API 地址，如 http://127.0.0.1:1241", True),
    ("ARCREEL_TOKEN", "ArcReel API 口令（也可放 ~/.arcreel_token）", False),
    ("WANGP_ROOT", "WanGP 安装目录（本地模型）", False),
    ("WANGP_PYTHON", "WanGP 自带 python.exe 的完整路径", False),
    ("SHIM_DIR", "arcreel-h3-shim 运行目录", False),
    ("SHIM_PATH", "shim.py 的完整路径", False),
    ("NICE_SKILL_SCRIPTS", "含 mcp.py 的目录（调度器 import 用）", False),
    ("NICE_SKILL_VOICE_OUT", "语音输出目录", False),
    ("NICE_SKILL_BGM_OUT", "BGM 输出目录", False),
    ("OIP_REPO_ROOT", "open-image-prompts 数据仓库目录（可选检索）", False),
]

CORE_FILES = [
    "SKILL.md",
    "scripts/arcreel_tools.py",
    "scripts/run_gates.py",
    "scripts/workflow_status.py",
    "scripts/timeline_to_cut_map.py",
    "scripts/mcp.py",
]


def run_checks() -> list[dict]:
    results: list[dict] = []

    def add(level: str, name: str, detail: str) -> None:
        results.append({"level": level, "name": name, "detail": detail})

    # 1. Python
    if sys.version_info >= (3, 11):
        add("PASS", "Python", sys.version.split()[0])
    else:
        add("FAIL", "Python", f"需要 3.11+，当前 {sys.version.split()[0]}")

    # 2. ffmpeg / ffprobe
    for exe in ("ffmpeg", "ffprobe"):
        p = shutil.which(exe)
        add("PASS" if p else "WARN", exe, p or "不在 PATH（成片/音频处理需要它）")

    # 3. skill 关键文件
    missing = [f for f in CORE_FILES if not (SKILL_ROOT / f).exists()]
    if missing:
        add("FAIL", "skill 文件完整性", "缺少：" + ", ".join(missing))
    else:
        add("PASS", "skill 文件完整性", f"{len(CORE_FILES)} 个核心文件齐全")

    # 4. 环境变量 / 路径
    for var, desc, recommended in ENV_CHECKS:
        val = os.environ.get(var, "").strip()
        if not val:
            add("WARN" if recommended else "INFO", var, f"未设置 — {desc}")
            continue
        if var in ("ARCREEL_BASE_URL",) or val.lower().startswith(("http://", "https://")):
            add("PASS", var, val)
        elif Path(val).expanduser().exists():
            add("PASS", var, val)
        else:
            add("WARN", var, f"已设置但路径不存在：{val}")

    # 5. ArcReel 口令文件
    tok = Path.home() / ".arcreel_token"
    if tok.exists():
        add("PASS", "~/.arcreel_token", "存在")
    elif os.environ.get("ARCREEL_TOKEN"):
        add("PASS", "ARCREEL_TOKEN", "已通过环境变量提供")
    else:
        add("WARN", "~/.arcreel_token", "未找到（也可用环境变量 ARCREEL_TOKEN）")

    return results


def main() -> int:
    ap = argparse.ArgumentParser(description="nice-skill 环境自检")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出")
    args = ap.parse_args()

    results = run_checks()
    fails = [r for r in results if r["level"] == "FAIL"]
    warns = [r for r in results if r["level"] == "WARN"]

    if args.json:
        print(json.dumps({"results": results, "fail": len(fails), "warn": len(warns)},
                         ensure_ascii=False, indent=2))
    else:
        icons = {"PASS": "[ OK ]", "WARN": "[WARN]", "FAIL": "[FAIL]", "INFO": "[INFO]"}
        for r in results:
            print(f"{icons.get(r['level'], r['level'])} {r['name']}: {r['detail']}")
        print(f"\n汇总：PASS {sum(1 for r in results if r['level']=='PASS')} / "
              f"WARN {len(warns)} / FAIL {len(fails)}")
        if warns:
            print("提示：WARN 多为可选组件或未设置的环境变量；脚本内也有默认值，"
                  "换机器时请按 README「环境变量」表设置。")

    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
