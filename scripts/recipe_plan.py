# -*- coding: utf-8 -*-
"""组合/项目配方展开器（v3.6.63）。

组合配方 → 镜头骨架表（每个 beat 的配方、时长、景别、动作链、变量清单）。
项目配方 → 步骤 + 闸门清单。
加 `--emit-draft` 时，组合配方再输出一份**生产稿骨架**（recipe 行已写、变量待填）。
**不投递、不自动填变量。**

用法：
  python recipe_plan.py --id combo_face_slap
  python recipe_plan.py --id combo_face_slap --emit-draft build/ep1-骨架.md
  python recipe_plan.py --id project_period_emotion --out build/plan.md
  python recipe_plan.py --id combo_montage --json
"""
from __future__ import annotations

import argparse
import io
import json
import re
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / "references" / "recipe-library"
FILES = ["shot_recipes.json", "combo_recipes.json", "project_recipes.json"]
PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


def load():
    items = {}
    for name in FILES:
        path = LIB / name
        if not path.is_file():
            continue
        with io.open(path, encoding="utf-8") as f:
            for item in json.load(f):
                items[item.get("id")] = item
    return items


def _vars(item):
    keys = []
    for text in _strings(item.get("template") or {}):
        for m in PLACEHOLDER.finditer(text):
            if m.group(1) not in keys:
                keys.append(m.group(1))
    return keys


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def render_combo(combo, library):
    lines = [
        "# %s" % combo.get("name"),
        "",
        "- id：`%s`" % combo.get("id"),
        "- 何时用：%s" % combo.get("when"),
        "- 总时长：%s" % (combo.get("total_duration") or "—"),
        "",
        "| # | 配方 | 时长 | 景别 | 动作链 | 何时用 |",
        "|---|---|---|---|---|---|",
    ]
    for i, beat in enumerate(combo.get("beats") or [], 1):
        rid = beat.get("recipe")
        atom = library.get(rid) or {}
        shot = atom.get("shot") or {}
        lines.append("| %d | `%s` %s | %s | %s | %s | %s |" % (
            i, rid, atom.get("name") or "",
            beat.get("duration") or atom.get("duration") or "—",
            shot.get("size") or "—",
            " → ".join(atom.get("action_chain") or []) or "—",
            atom.get("when") or "—",
        ))
    lines += ["", "## 变量清单", ""]
    for i, beat in enumerate(combo.get("beats") or [], 1):
        atom = library.get(beat.get("recipe")) or {}
        keys = _vars(atom)
        lines.append("- 第 %d 拍 `%s`：%s" % (
            i, beat.get("recipe"), "、".join(keys) if keys else "（无变量）"))
    if combo.get("note"):
        lines += ["", "## 注意", "", combo["note"]]
    return "\n".join(lines) + "\n"


def render_draft(combo, library, prefix="E1S", start=1):
    """组合配方 → 可继续填变量的生产稿骨架（不是成稿）。"""
    lines = [
        "# %s（由 recipe_plan 生成）" % combo.get("name"),
        "",
        "> 这是**骨架**：`recipe_vars` 全是「待填」。填完变量、补上场景/光线/台词后",
        "> 才能走 `recipe_expand.py` / `compile_with_recipes.py`；直接编译会生成占位文本。",
        "",
    ]
    for i, beat in enumerate(combo.get("beats") or [], 1):
        rid = beat.get("recipe") or ""
        atom = library.get(rid) or {}
        shot = atom.get("shot") or {}
        duration = beat.get("duration") or atom.get("duration") or [3, 5]
        if isinstance(duration, (list, tuple)):
            seconds = int(duration[-1])
        else:
            seconds = int(duration)
        keys = _vars(atom)
        vars_text = "｜".join("%s=待填" % k for k in keys) if keys else ""
        sid = "%s%02d" % (prefix, start + i - 1)

        lines += [
            "### %s ｜ %s" % (sid, atom.get("name") or rid),
            "",
            "- 时长：%d 秒" % seconds,
            "- 景别/运镜：%s / %s" % (shot.get("size") or "待填", shot.get("camera") or "待填"),
            "- 动作链：%s" % (" → ".join(atom.get("action_chain") or []) or "待填"),
            "",
            "recipe：%s" % rid,
        ]
        if vars_text:
            lines.append("recipe_vars：%s" % vars_text)
        lines += [
            "",
            "**exec**",
            "",
            "action：待填（recipe_expand 会用配方动作覆盖这一行）",
            "",
        ]
    if combo.get("note"):
        lines += ["## 注意", "", combo["note"], ""]
    return "\n".join(lines).rstrip("\n") + "\n"


def render_project(project):
    lines = [
        "# %s" % project.get("name"),
        "",
        "- id：`%s`" % project.get("id"),
        "- 何时用：%s" % project.get("when"),
        "",
        "## 步骤",
        "",
    ]
    for i, step in enumerate(project.get("workflow") or [], 1):
        lines.append("%d. %s" % (i, step))
    lines += ["", "## 闸门", ""]
    for gate in project.get("gates") or []:
        lines.append("- %s" % gate)
    if project.get("note"):
        lines += ["", "## 注意", "", project["note"]]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description="组合/项目配方展开为规划稿")
    ap.add_argument("--id", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--emit-draft", default=None,
                    help="组合配方额外输出生产稿骨架到该路径")
    ap.add_argument("--prefix", default="E1S", help="骨架的镜头号前缀（默认 E1S）")
    ap.add_argument("--start", type=int, default=1, help="骨架起始镜号（默认 1）")
    args = ap.parse_args()

    library = load()
    item = library.get(args.id)
    if not item:
        raise SystemExit("找不到配方：%s" % args.id)
    if item.get("beats"):
        text = render_combo(item, library)
    elif item.get("workflow") and not (item.get("template") or {}).get("action"):
        text = render_project(item)
    else:
        raise SystemExit("%s 是原子镜头/资产配方；用 recipe_apply.py，不要用 recipe_plan.py"
                         % args.id)

    if args.json:
        print(json.dumps({"id": args.id, "markdown": text}, ensure_ascii=False, indent=1))
    else:
        print(text, end="")
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        io.open(args.out, "w", encoding="utf-8").write(text)
        print("\n已写：%s" % args.out)

    if args.emit_draft:
        if not item.get("beats"):
            raise SystemExit("--emit-draft 只支持组合配方（项目配方没有镜头节拍）")
        draft = render_draft(item, library, args.prefix, args.start)
        Path(args.emit_draft).parent.mkdir(parents=True, exist_ok=True)
        io.open(args.emit_draft, "w", encoding="utf-8").write(draft)
        print("已写骨架：%s（%d 拍；变量待填，填完才能编译）"
              % (args.emit_draft, len(item.get("beats") or [])))


if __name__ == "__main__":
    main()
