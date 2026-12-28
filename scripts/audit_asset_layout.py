# -*- coding: utf-8 -*-
"""资产图布局预检：场景/道具图不能是多格拼图。

为什么要有：
  本地容器里的资产模板是角色 3×3、场景 2×2、道具 3×2；
  H3 会把多视图场景板当成视频第一帧，出现“开头闪四格”。
  以前只有出片后的 `audit_reference_opening` 能抓，属于事后补救。
  本脚本在 generate_storyboards / generate_videos 之前查资产图本身。

规则：
  - scenes / props 检出多格拼图 → FAIL；
  - characters 检出多格 → WARN（角色 sheet 本来就允许多视图）；
  - 图片读不了、sheet 路径缺失 → FAIL；
  - 可用 `--allow-multi-panel characters,scenes` 放行指定类型；
  - 可用 `--waive scenes/xx.png=理由` 人工豁免。

用法：
  python scripts/audit_asset_layout.py --project <项目目录> [--json]
退出码：0 通过；1 有 FAIL；2 缺 project.json。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_reference_opening as aro  # noqa: E402  复用多格拼图检测

DEFAULT_ARCREEL_ROOT = os.environ.get(
    "ARCREEL_PROJECTS_ROOT", os.path.join(os.path.expanduser("~"), "ArcReel", "deploy", "projects", "projects"))


def _load(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def find_project_json(project):
    name = os.path.basename(os.path.abspath(project).rstrip("\\/"))
    for p in (os.path.join(project, "project.json"),
              os.path.join(project, "build", "project.json"),
              os.path.join(DEFAULT_ARCREEL_ROOT, name, "project.json")):
        if os.path.isfile(p):
            return p
    return None


def find_sheet(sheet, project, name, assets_root=None):
    candidates = []
    if assets_root:
        candidates.append(os.path.join(assets_root, sheet))
    candidates.append(os.path.join(project, sheet))
    candidates.append(os.path.join(DEFAULT_ARCREEL_ROOT, name, sheet))
    for p in candidates:
        if os.path.isfile(p):
            return p
    return candidates[-1]


def read_image(path):
    try:
        data = np.fromfile(path, dtype=np.uint8)
        return cv2.imdecode(data, cv2.IMREAD_COLOR)
    except Exception:  # noqa: BLE001
        return None


def check(project, assets_root=None, allow_multi=None, waive=None):
    allow_multi = set(allow_multi or [])
    waive = waive or {}
    pj_path = find_project_json(project)
    if not pj_path:
        return None, ["找不到 project.json"]
    pj = _load(pj_path)
    project_dir = os.path.dirname(pj_path)
    project_name = os.path.basename(project_dir)
    if project_name == "build":
        project_dir = os.path.dirname(project_dir)
        project_name = os.path.basename(project_dir)

    rows, fails, warns = [], [], []
    fields = (("character", "characters", "character_sheet"),
              ("scene", "scenes", "scene_sheet"),
              ("prop", "props", "prop_sheet"))
    total = 0
    for kind, table, field in fields:
        for name, item in (pj.get(table) or {}).items():
            if not isinstance(item, dict):
                continue
            sheet = item.get(field)
            if not sheet:
                continue
            total += 1
            path = find_sheet(sheet, project_dir, project_name, assets_root)
            row = {"kind": kind, "name": name, "sheet": sheet,
                   "path": path, "status": "ok", "notes": []}
            if not os.path.isfile(path):
                row["status"] = "fail"
                row["notes"].append("图片不存在")
                fails.append("%s/%s 图片不存在：%s" % (kind, name, sheet))
                rows.append(row)
                continue
            if sheet in waive:
                row["status"] = "waived"
                row["notes"].append("人工豁免：%s" % waive[sheet])
                rows.append(row)
                continue
            img = read_image(path)
            if img is None:
                row["status"] = "fail"
                row["notes"].append("图片读取失败")
                fails.append("%s/%s 图片读取失败：%s" % (kind, name, sheet))
                rows.append(row)
                continue
            is_grid, detail = aro._panel_grid(img)
            row["grid"] = bool(is_grid)
            if is_grid:
                if kind in allow_multi or (kind + "s") in allow_multi:
                    row["status"] = "warn"
                    row["notes"].append("多格拼图已按类型放行")
                    warns.append("%s/%s 是多格拼图（已放行）" % (kind, name))
                else:
                    row["status"] = "fail"
                    row["notes"].append("多格拼图；H3 会把它当第一帧")
                    fails.append("%s/%s 是多格拼图；请换单视图资产图" % (kind, name))
                    row["detail"] = detail
            rows.append(row)
    payload = {"project_json": pj_path, "assets": len(rows),
               "fails": fails, "warns": warns, "rows": rows}
    return payload, fails


def main() -> int:
    ap = argparse.ArgumentParser(description="资产图布局预检")
    ap.add_argument("--project", required=True)
    ap.add_argument("--assets-root", default=None)
    ap.add_argument("--allow-multi-panel", default="characters",
                    help="允许多格拼图的资产类型，逗号分隔；默认 characters")
    ap.add_argument("--waive", action="append", default=[],
                    help="sheet=理由，可多次")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    allow = [x.strip() for x in args.allow_multi_panel.split(",") if x.strip()]
    waive = {}
    for item in args.waive:
        if "=" in item:
            k, v = item.split("=", 1)
            waive[k.strip()] = v.strip()
    payload, fails = check(args.project, args.assets_root, allow, waive)
    if payload is None:
        print("❌ %s" % "；".join(fails))
        return 2
    out = args.out or os.path.join(args.project, "build", "asset_layout_report.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("资产图布局预检")
        print("=" * 64)
        for r in payload["rows"]:
            print("  %-9s %-6s %-4s %s" % (r["kind"], r["name"], r["status"],
                                           "；".join(r["notes"]) or "-"))
        for w in payload["warns"]:
            print("  ⚠️", w)
        for f in payload["fails"]:
            print("  ❌", f)
        print("-" * 64)
        print("资产 %d ｜ FAIL %d ｜ WARN %d"
              % (payload["assets"], len(payload["fails"]), len(payload["warns"])))
        print("报告：%s" % out)
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
