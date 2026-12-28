# -*- coding: utf-8 -*-
"""资产名撞名预检：场景名别含角色名，台词里别放已登记资产名。

两个真实坑：
  1. 场景叫「阿芳女装店」，正文出现「阿芳」却没有 @[阿芳] → H3 闸门 FAIL；
  2. 台词里写「简历」「老陈」等已登记资产名，shim 在 <d> 里替换成
     <Subject N>，台词被吃掉。

规则：
  - 场景名包含任何角色名 → FAIL；
  - reference_video 的台词花括号里出现已登记资产名 → FAIL；
  - storyboard 的 utterances 里出现资产名 → WARN（原生台词不经过 shim 替换）；
  - 输入缺失 → 2。

用法：
  python scripts/audit_asset_names.py --project-json ... --script-plan ...
退出码：0 通过/仅 WARN；1 FAIL；2 缺输入。
"""
from __future__ import annotations

import argparse
import json
import os
import re


def _load(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def _asset_names(project):
    out = {}
    for table in ("characters", "scenes", "props"):
        for name in (project.get(table) or {}):
            if name:
                out.setdefault(name, table[:-1])
    return out


def _brace_bodies(text):
    return re.findall(r"\{([^{}]*)\}", text or "")


def main() -> int:
    ap = argparse.ArgumentParser(description="资产名撞名预检")
    ap.add_argument("--project-json", required=True)
    ap.add_argument("--script-plan", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    for path in (args.project_json, args.script_plan):
        if not os.path.isfile(path):
            print("❌ 缺输入：%s" % path)
            return 2

    project = _load(args.project_json)
    plan = _load(args.script_plan)
    assets = _asset_names(project)
    chars = [k for k, v in assets.items() if v == "character"]
    mode = project.get("generation_mode") or "storyboard"
    fails, warns = [], []

    units = plan.get("scenes") or plan.get("video_units") or []
    for unit in units:
        uid = unit.get("scene_id") or unit.get("unit_id") or unit.get("id") or "?"
        locs = unit.get("scenes") or unit.get("locations") or []
        for loc in locs:
            for c in chars:
                if c and c in str(loc):
                    fails.append("%s 场景名「%s」包含角色名「%s」" % (uid, loc, c))

        texts = []
        for u in (unit.get("utterances") or []):
            texts.append(str(u.get("text") or ""))
        for key in ("text", "content", "prompt"):
            if unit.get(key):
                texts.append(str(unit[key]))

        for text in texts:
            if mode == "reference_video":
                bodies = _brace_bodies(text)
                for body in bodies:
                    for name, kind in assets.items():
                        if name and name in body:
                            fails.append("%s 台词里出现%s资产名「%s」（<d> 里会被替换）"
                                         % (uid, kind, name))
            else:
                for name, kind in assets.items():
                    if name and name in text:
                        warns.append("%s 台词里出现%s资产名「%s」（确认是否需要改词）"
                                     % (uid, kind, name))

    payload = {"project_json": args.project_json, "script_plan": args.script_plan,
               "generation_mode": mode, "fails": fails, "warns": warns}
    out = os.path.join(os.path.dirname(os.path.abspath(args.script_plan)),
                       "asset_name_report.json")
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("资产名撞名预检")
        print("=" * 64)
        print("生成模式：%s ｜ 资产名：%d" % (mode, len(assets)))
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 64)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))
        print("报告：%s" % out)
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
