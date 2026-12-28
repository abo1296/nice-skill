# -*- coding: utf-8 -*-
"""查镜头/资产/换人配方（v3.6.51）。

用法：
  python recipe_lookup.py --tag 近景
  python recipe_lookup.py --query 反转
  python recipe_lookup.py --id shot_close_reversal
  python recipe_lookup.py --list
"""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / "references" / "recipe-library"
FILES = [
    ("atomic", "shot_recipes.json"),
    ("combo", "combo_recipes.json"),
    ("project", "project_recipes.json"),
]


def load():
    status_path = LIB / "recipe-status.json"
    verified = set()
    if status_path.is_file():
        with io.open(status_path, encoding="utf-8") as f:
            verified = set(json.load(f).get("verified") or [])
    items = []
    for layer, name in FILES:
        path = LIB / name
        if not path.is_file():
            continue
        with io.open(path, encoding="utf-8") as f:
            for item in json.load(f):
                item = dict(item)
                item["_layer"] = layer
                item["_verified"] = item.get("id") in verified
                items.append(item)
    return items


def match(item, tag=None, query=None):
    if tag and tag not in (item.get("tags") or []):
        return False
    if query:
        blob = json.dumps(item, ensure_ascii=False)
        if query not in blob:
            return False
    return True


def main():
    ap = argparse.ArgumentParser(description="配方查询")
    ap.add_argument("--id", default=None)
    ap.add_argument("--tag", default=None)
    ap.add_argument("--query", default=None)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--layer", choices=("atomic", "combo", "project"), default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    items = load()
    if args.layer:
        items = [x for x in items if x.get("_layer") == args.layer]
    if args.id:
        items = [x for x in items if x.get("id") == args.id]
    elif args.tag or args.query:
        items = [x for x in items if match(x, args.tag, args.query)]

    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=1))
        return
    if not items:
        print("没有匹配的配方")
        return
    for x in items:
        state = "已验证" if x.get("_verified") else "未验证"
        print("%-24s [%s/%s] %s" % (x.get("id"), x.get("_layer"), state, x.get("name")))
        print("   何时用：%s" % x.get("when"))
        print("   标签：%s" % "、".join(x.get("tags") or []))
        if x.get("required_assets"):
            print("   需要资产：%s" % "、".join(x["required_assets"]))
        if x.get("_layer") == "combo":
            print("   节拍：%s" % " → ".join(
                b.get("recipe", "?") for b in (x.get("beats") or [])))
        if x.get("_layer") == "project":
            print("   步骤数：%d" % len(x.get("workflow") or []))
    print("\n共 %d 个" % len(items))


if __name__ == "__main__":
    main()
