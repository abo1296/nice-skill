# -*- coding: utf-8 -*-
"""把配方标为「已验证」（v3.6.63）。

只在**真的跑过**之后再标：实填 + 编译通过，或真实出片。
用法：
  python mark_recipe_verified.py --id shot_food_closeup --note "retire-marriage E1S02 实出片"
  python mark_recipe_verified.py --id shot_a,shot_b --note "编译回归通过"
"""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / "references" / "recipe-library"
FILES = ["shot_recipes.json", "combo_recipes.json", "project_recipes.json"]
STATUS = LIB / "recipe-status.json"


def _ids():
    out = set()
    for name in FILES:
        path = LIB / name
        if not path.is_file():
            continue
        with io.open(path, encoding="utf-8") as f:
            out.update(item.get("id") for item in json.load(f) if item.get("id"))
    return out


def mark_verified(ids, note=""):
    """给一组已知 id 打已验证标记；返回累计数量。供 run_videos.py 自动调用。"""
    wanted = [str(x).strip() for x in ids if str(x).strip()]
    if not wanted:
        return 0
    data = {"definition": "verified = 至少用真实生产稿跑过变量填充或编译；unverified = 只做过结构校验，未出过片。",
            "verified": [], "notes": {}}
    if STATUS.is_file():
        with io.open(STATUS, encoding="utf-8") as f:
            data.update(json.load(f))
    verified = set(data.get("verified") or [])
    verified.update(wanted)
    data["verified"] = sorted(verified)
    notes = data.get("notes") or {}
    for rid in wanted:
        if note:
            notes[rid] = note
    data["notes"] = notes
    with io.open(STATUS, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return len(data["verified"])


def main():
    ap = argparse.ArgumentParser(description="标记配方为已验证")
    ap.add_argument("--id", required=True, help="一个或多个 id，逗号分隔")
    ap.add_argument("--note", default="", help="验证依据（项目/镜头/结果）")
    args = ap.parse_args()

    known = _ids()
    wanted = [x.strip() for x in args.id.split(",") if x.strip()]
    missing = [x for x in wanted if x not in known]
    if missing:
        raise SystemExit("不存在的配方：%s" % "、".join(missing))

    total = mark_verified(wanted, args.note)
    print("已验证 %d 个：%s" % (len(wanted), "、".join(wanted)))
    print("当前累计已验证：%d" % total)


if __name__ == "__main__":
    main()
