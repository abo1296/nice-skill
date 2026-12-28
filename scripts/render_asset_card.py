# -*- coding: utf-8 -*-
"""把资产配方渲染成 project.json 的 description 草稿（v3.6.63）。

用法：
  python render_asset_card.py --id asset_character_six --name 沈昭 \
      --category character --vars-file vars.json
  python render_asset_card.py --id asset_scene_five --name 裴府正厅 \
      --category scene --vars '{"space":"...","front":"..."}' --json

输出：
  默认：一段可直接粘贴的 description
  --json：{"category": "...", "name": "...", "patch": {"characters": {...}}}
"""
from __future__ import annotations

import argparse
import io
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recipe_apply  # noqa: E402

CATEGORY_TABLE = {
    "character": "characters",
    "scene": "scenes",
    "prop": "props",
    "product": "products",
}


def _project_path(path):
    p = Path(path)
    return p / "project.json" if p.is_dir() else p


def _backup(path):
    candidate = path.with_name(path.name + ".bak")
    n = 1
    while candidate.exists():
        candidate = path.with_name("%s.bak.%d" % (path.name, n))
        n += 1
    shutil.copy2(path, candidate)
    return candidate


def apply_patch(project_file, table, name, description):
    """只改 description，保留该资产其余字段；返回备份路径。"""
    raw = project_file.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    data = json.loads(raw.decode("utf-8-sig"))
    assets = data.setdefault(table, {})
    if not isinstance(assets, dict):
        raise SystemExit("project.json 的 %s 不是对象，拒绝写入" % table)
    entry = assets.get(name)
    if entry is None:
        entry = {}
        assets[name] = entry
    elif not isinstance(entry, dict):
        raise SystemExit("%s → %s 不是对象，拒绝覆盖" % (table, name))
    entry["description"] = description
    backup = _backup(project_file)
    text = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    project_file.write_text(text, encoding="utf-8-sig" if bom else "utf-8")
    return backup


def main():
    ap = argparse.ArgumentParser(description="资产配方 → description 草稿 / 写入")
    ap.add_argument("--id", required=True)
    ap.add_argument("--name", required=True, help="资产名（project.json 的键）")
    ap.add_argument("--category", choices=tuple(CATEGORY_TABLE), default="character")
    ap.add_argument("--vars", default=None, help="JSON 字符串")
    ap.add_argument("--vars-file", default=None)
    ap.add_argument("--project", default=None, help="项目目录或 project.json")
    ap.add_argument("--apply", action="store_true",
                    help="真的写进 project.json；不带则只打印草稿")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if args.apply and not args.project:
        raise SystemExit("--apply 必须同时给 --project")

    if not args.id.startswith("asset_"):
        raise SystemExit("%s 不是资产配方（应以 asset_ 开头）" % args.id)

    variables = {}
    if args.vars_file:
        # utf-8-sig：兼容 PowerShell 写出的带 BOM JSON。
        with io.open(args.vars_file, encoding="utf-8-sig") as f:
            variables = json.load(f)
    elif args.vars:
        variables = json.loads(args.vars)
    if not isinstance(variables, dict):
        raise SystemExit("vars 必须是 JSON 对象")

    recipe = recipe_apply.load_recipe(args.id)
    template = recipe.get("template") or {}
    missing = set()
    filled = recipe_apply.fill(template, variables, missing)
    if missing:
        raise SystemExit("缺少变量：%s" % "、".join(sorted(missing)))
    description = (filled.get("description") or "").strip()
    if not description:
        raise SystemExit("配方 %s 没有 template.description" % args.id)

    table = CATEGORY_TABLE[args.category]
    patch = {table: {args.name: {"description": description}}}
    if args.apply:
        project_file = _project_path(args.project)
        if not project_file.is_file():
            raise SystemExit("找不到 project.json：%s" % project_file)
        backup = apply_patch(project_file, table, args.name, description)
        print("已写入 %s → %s → %s" % (project_file, table, args.name))
        print("备份：%s" % backup)

    if args.json:
        payload = {"category": args.category, "name": args.name, "patch": patch}
        if args.apply:
            payload["applied_to"] = str(project_file)
            payload["backup"] = str(backup)
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    elif not args.apply:
        print(description)
        print("\n# 粘贴位置：project.json → %s → %s → description" % (table, args.name))


if __name__ == "__main__":
    main()
