# -*- coding: utf-8 -*-
"""把配方模板填上具体变量，输出可直接用的 prompt 片段（v3.6.51）。

用法：
  python recipe_apply.py --id shot_close_reversal --vars-file vars.json
  python recipe_apply.py --id shot_close_reversal --vars '{"character":"沈昭"}'
  python recipe_apply.py --id shot_close_reversal --vars-file vars.json --field action

vars.json 示例：
  {
    "character": "沈昭",
    "wardrobe": "深青色窄袖劲装",
    "expression": "眼神冷静",
    "scene_anchor": "裴府正厅，朱红立柱与黑漆长案",
    "light": "烛光暖黄约 2800K，冷月光侧后切入",
    "ambiance": "烛火轻晃，宾客衣料摩擦",
    "t1": "3", "t2": "6",
    "action1": "抬眼看向主位",
    "action2": "说出关键句",
    "reaction": "裴砚眼皮不抬"
  }
缺变量会报错并列出缺失项。
"""
from __future__ import annotations

import argparse
import io
import json
import re
from pathlib import Path

RECIPES = Path(__file__).resolve().parent.parent / "references" / "recipe-library" / "shot_recipes.json"
PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


def load_recipe(recipe_id):
    with io.open(RECIPES, encoding="utf-8") as f:
        items = json.load(f)
    for x in items:
        if x.get("id") == recipe_id:
            return x
    raise SystemExit("找不到配方：%s" % recipe_id)


def fill(obj, variables, missing):
    if isinstance(obj, str):
        def repl(m):
            key = m.group(1)
            if key not in variables:
                missing.add(key)
                return m.group(0)
            return str(variables[key])
        return PLACEHOLDER.sub(repl, obj)
    if isinstance(obj, dict):
        return {k: fill(v, variables, missing) for k, v in obj.items()}
    if isinstance(obj, list):
        return [fill(v, variables, missing) for v in obj]
    return obj


def main():
    ap = argparse.ArgumentParser(description="配方填充")
    ap.add_argument("--id", required=True)
    ap.add_argument("--vars", default=None, help="JSON 字符串")
    ap.add_argument("--vars-file", default=None, help="JSON 文件（推荐，避免中文管道问题）")
    ap.add_argument("--field", default=None,
                    help="只输出 template 里的某个字段，如 action / scene")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    recipe = load_recipe(args.id)
    variables = {}
    if args.vars_file:
        # 用 utf-8-sig：Windows PowerShell 写出的 JSON 常带 BOM，纯 utf-8 会直接崩。
        with io.open(args.vars_file, encoding="utf-8-sig") as f:
            variables = json.load(f)
    elif args.vars:
        variables = json.loads(args.vars)
    if not isinstance(variables, dict):
        raise SystemExit("vars 必须是 JSON 对象")

    template = recipe.get("template") or {}
    missing = set()
    filled = fill(template, variables, missing)
    if missing:
        raise SystemExit("缺少变量：%s" % "、".join(sorted(missing)))

    if args.field:
        if args.field not in filled:
            raise SystemExit("template 里没有字段 %s（可选：%s）"
                             % (args.field, "、".join(filled)))
        value = filled[args.field]
        print(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=1))
        return

    payload = {
        "id": recipe.get("id"),
        "name": recipe.get("name"),
        "duration": recipe.get("duration"),
        "shot": recipe.get("shot"),
        "filled": filled,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
