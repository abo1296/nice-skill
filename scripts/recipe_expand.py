# -*- coding: utf-8 -*-
"""把生产稿里的 recipe 指令展开成普通 exec 字段（v3.6.54）。

用法：
  python recipe_expand.py ep1-导演生产稿.md --out build/ep1-expanded.md
  # 然后照常：compile_script_plan.py build/ep1-expanded.md ...

生产稿 exec 里写：
  recipe：shot_close_reversal
  recipe_vars：character=裴砚；wardrobe=玄色暗纹锦袍；expression=眼神含笑；
               scene_anchor=裴府正厅；light=烛光暖黄；ambiance=安静；
               t1=4；t2=12；action1=抬眼；action2=笑问；reaction=沈昭不退

展开规则：
  - 用配方的 template.action 替换本镜 `action：` 行；
  - **同时改写「镜头内部时间线」的「动作/画面」列** —— compile_prompts 有时间线时
    以时间线为准，只改 action 行会被静默覆盖（v3.6.55 实测踩到）；
  - 时间线的节拍时间码必须与配方动作段一一对应，对不上直接报错，不静默生成半成品；
  - recipe / recipe_vars 行原样保留（便于追溯，compile_prompts 会忽略未知键）；
  - 缺变量直接报错。
"""
from __future__ import annotations

import argparse
import io
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recipe_apply  # noqa: E402

RECIPE_LINE = re.compile(r"^recipe：\s*(\S+)\s*$", re.M)
VARS_LINE = re.compile(r"^recipe_vars：\s*(.+)$", re.M)
BLOCK_SPLIT = re.compile(r"(?m)^(?=### )")
HEADING = re.compile(r"^###\s+(.+)$", re.M)
# `0–3s：动作；3–6s：动作`（支持 - 与 –）
SEGMENT = re.compile(r"(\d+\s*[–-]\s*\d+\s*s)：(.+?)(?=；\d+\s*[–-]\s*\d+\s*s：|$)")


def parse_vars(raw: str) -> dict:
    """`a=1｜b=2` 优先用全角竖线；旧稿仍兼容 `；`/`;`。

    变量值里含中文分号（动作描述很常见）时必须用 `｜`，否则会被切开。
    """
    parts = raw.split("｜") if "｜" in raw else re.split(r"[；;]", raw)
    out = {}
    for part in parts:
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        key = key.strip()
        if key:
            out[key] = value.strip()
    return out


def _norm_time(t: str) -> str:
    return re.sub(r"\s+", "", t).replace("-", "–")


def _segments(action: str) -> dict:
    return {_norm_time(m.group(1)): m.group(2).strip() for m in SEGMENT.finditer(action)}


def _rewrite_timeline(block: str, segments: dict, rid: str) -> str:
    """把时间线表格「动作/画面」列替换成配方动作段。对不上 -> 报错。"""
    lines = block.splitlines()
    in_table = False
    replaced = set()
    for i, line in enumerate(lines):
        if line.strip().startswith("**镜头内部时间线**"):
            in_table = True
            continue
        if in_table and line.strip().startswith("**"):
            in_table = False
        if not in_table or not line.strip().startswith("|"):
            continue
        cells = line.strip().strip("|").split("|")
        if len(cells) < 10 or set(cells[0]) <= set("-: ") or cells[0].strip() in (
                "内部时间", "动作/画面"):
            continue
        key = _norm_time(cells[0])
        if key in segments:
            cells[6] = " " + segments[key] + " "
            lines[i] = "|" + "|".join(cells) + "|"
            replaced.add(key)

    missing = set(segments) - replaced
    if missing:
        raise SystemExit(
            "配方 %s 的动作段在「镜头内部时间线」里找不到对应节拍：%s\n"
            "compile_prompts 以时间线为准，只改 action 行会被静默覆盖。\n"
            "请把时间线的节拍时间改成与配方一致，或删掉时间线表格。"
            % (rid, "、".join(sorted(missing))))
    return "\n".join(lines)


def usage(text: str) -> dict:
    """镜头 → 实际使用的配方 id 清单，供 run_videos 出片后自动标验证。"""
    out = {}
    for block in BLOCK_SPLIT.split(text):
        if "**exec**" not in block:
            continue
        m = HEADING.search(block)
        if not m:
            continue
        sid = m.group(1).strip().split("｜")[0].strip()
        ids = RECIPE_LINE.findall(block)
        if len(ids) != 1:
            continue
        rid = ids[0]
        if rid.lower() != "none":
            out.setdefault(sid, []).append(rid)
    return out


def expand(text: str) -> tuple[str, list[str]]:
    blocks = BLOCK_SPLIT.split(text)
    out = []
    expanded = []

    for block in blocks:
        ids = RECIPE_LINE.findall(block)
        if len(ids) > 1:
            raise SystemExit("同一镜写了 %d 行 recipe：，只能留一行" % len(ids))
        if not ids:
            out.append(block)
            continue
        rid = ids[0]
        if rid.lower() == "none":
            # 手写镜头：保留原 action / 时间线，不展开
            out.append(block)
            continue
        mv = VARS_LINE.search(block)
        vars_map = parse_vars(mv.group(1)) if mv else {}

        recipe = recipe_apply.load_recipe(rid)
        missing = set()
        filled = recipe_apply.fill(recipe.get("template") or {}, vars_map, missing)
        if missing:
            raise SystemExit("配方 %s 缺少变量：%s" % (rid, "、".join(sorted(missing))))

        action = filled.get("action")
        if not action:
            raise SystemExit(
                "配方 %s 没有 template.action，不是可展开的镜头配方。\n"
                "组合/项目配方只能当规划，不能写进 exec。" % rid)

        if not re.search(r"(?m)^action：", block):
            raise SystemExit(
                "配方 %s 已声明，但本镜 exec 里没有 action：行。\n"
                "recipe_expand 只替换已有 action 行；请补一行占位 action。" % rid)

        block = re.sub(r"(?m)^action：.*$", lambda _: "action：" + action, block, count=1)
        if "**镜头内部时间线**" in block:
            segments = _segments(action)
            if not segments:
                raise SystemExit(
                    "配方 %s 展开出的 action 没有时间码，但本镜有「镜头内部时间线」。\n"
                    "compile_prompts 会以时间线为准，配方动作不会生效。"
                    % rid)
            block = _rewrite_timeline(block, segments, rid)
        out.append(block)
        expanded.append(rid)

    return "".join(out).rstrip("\n") + "\n", expanded


def main():
    ap = argparse.ArgumentParser(description="展开生产稿里的 recipe 指令")
    ap.add_argument("source", help="导演生产稿 .md")
    ap.add_argument("--out", required=True, help="展开后的 .md")
    args = ap.parse_args()

    text = io.open(args.source, encoding="utf-8").read()
    result, expanded = expand(text)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    io.open(args.out, "w", encoding="utf-8").write(result)
    print("已展开 %d 个 recipe：%s" % (len(expanded), "、".join(expanded)))
    print("输出：%s" % args.out)


if __name__ == "__main__":
    main()
