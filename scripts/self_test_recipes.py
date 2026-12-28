# -*- coding: utf-8 -*-
"""配方库静态自测（v3.6.63）。

不跑生成、不依赖 cv2/ffmpeg，只验：
  - id 唯一、必填字段齐全
  - 占位符闭合、无空 {{}}
  - 组合配方 beats 引用真实存在
  - 镜头配方的 template.action 能用 dummy 变量填满（无残留 {{ }}）
  - recipe-status.json 里的 id 都存在

用法：
  python self_test_recipes.py
  python self_test_recipes.py --json
退出码：有 FAIL → 1。
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recipe_apply  # noqa: E402
import recipe_expand  # noqa: E402

LIB = Path(__file__).resolve().parent.parent / "references" / "recipe-library"
FILES = ["shot_recipes.json", "combo_recipes.json", "project_recipes.json"]
PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


def _load(name):
    path = LIB / name
    if not path.is_file():
        return []
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def _fill(obj, values):
    if isinstance(obj, str):
        return PLACEHOLDER.sub(lambda m: values.get(m.group(1), "测试"), obj)
    if isinstance(obj, dict):
        return {k: _fill(v, values) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_fill(v, values) for v in obj]
    return obj


def _dummy_values(template):
    values = {}
    for text in _strings(template):
        for m in PLACEHOLDER.finditer(text):
            key = m.group(1)
            if key in values:
                continue
            values[key] = str(2 + 2 * int(key[1:])) if re.fullmatch(r"t\d+", key) else "测试"
    return values


def _check_expand(rid, template, prefix, fails):
    """用 dummy 变量真正跑一遍 recipe_expand（含时间线同步）。"""
    values = _dummy_values(template)
    vars_text = "｜".join("%s=%s" % (k, v) for k, v in values.items())
    block = (
        "### E9S99 自测\n\n"
        "recipe：%s\n"
        "recipe_vars：%s\n\n"
        "**exec**\n\n"
        "action：待展开\n" % (rid, vars_text)
    )
    try:
        filled = recipe_apply.fill(template, values, set())
        result, expanded = recipe_expand.expand(block)
    except SystemExit as exc:
        fails.append("%s 展开失败：%s" % (prefix, exc))
        return
    if rid not in expanded:
        fails.append("%s 没有出现在展开结果里" % prefix)
    if "{{" in result or "}}" in result:
        fails.append("%s 展开后仍有占位符" % prefix)
    action = filled.get("action") or ""
    if action and action not in result:
        fails.append("%s 展开后的 action 与模板填充结果不一致" % prefix)

    segments = recipe_expand._segments(action)
    if not segments:
        return
    rows = ["|内部时间|节拍|景别|机位|镜头运动|光线|动作/画面|声音|时长|备注|",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for span in segments:
        rows.append("|%s|测试|测试|测试|测试|测试|旧动作|测试|测试|测试|" % span)
    block_tl = block + "\n**镜头内部时间线**\n\n" + "\n".join(rows) + "\n"
    try:
        result_tl, _ = recipe_expand.expand(block_tl)
    except SystemExit as exc:
        fails.append("%s 时间线同步失败：%s" % (prefix, exc))
        return
    if "旧动作" in result_tl:
        fails.append("%s 时间线「动作/画面」列没有被配方动作替换" % prefix)


def run(expand_check=True):
    fails = []
    ids = {}
    items = []
    for name in FILES:
        for item in _load(name):
            item = dict(item)
            item["_file"] = name
            items.append(item)
            rid = item.get("id")
            if rid:
                ids.setdefault(rid, []).append(name)

    for rid, files in ids.items():
        if len(files) > 1:
            fails.append("id 重复：%s（%s）" % (rid, "、".join(files)))

    for item in items:
        rid = item.get("id") or "?"
        prefix = "%s(%s)" % (rid, item["_file"])
        for key in ("id", "name", "when", "tags"):
            if not item.get(key):
                fails.append("%s 缺 %s" % (prefix, key))
        for text in _strings(item.get("template") or {}):
            for m in PLACEHOLDER.finditer(text):
                if not m.group(1):
                    fails.append("%s 有空占位符 {{}}" % prefix)
            if text.count("{{") != text.count("}}"):
                fails.append("%s 占位符未闭合" % prefix)
        for beat in item.get("beats") or []:
            ref = (beat or {}).get("recipe")
            if not ref or ref not in ids:
                fails.append("%s beat 引用不存在：%s" % (prefix, ref))

        template = item.get("template") or {}
        if template.get("action"):
            filled = _fill(template, {})
            action = filled.get("action") or ""
            if "{{" in action or "}}" in action:
                fails.append("%s action 填充后仍有占位符" % prefix)
            if expand_check:
                _check_expand(rid, template, prefix, fails)

    status_path = LIB / "recipe-status.json"
    verified = 0
    if status_path.is_file():
        with io.open(status_path, encoding="utf-8") as f:
            data = json.load(f)
        for rid in data.get("verified") or []:
            if rid not in ids:
                fails.append("recipe-status 引用不存在：%s" % rid)
        verified = len([x for x in data.get("verified") or [] if x in ids])

    return {"count": len(items), "verified": verified, "fails": fails}


def main():
    ap = argparse.ArgumentParser(description="配方库静态自测 + 真实展开器")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-expand", action="store_true",
                    help="跳过 recipe_expand 实跑（只做字段检查）")
    args = ap.parse_args()
    report = run(expand_check=not args.no_expand)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print("配方 %d ｜ 已验证 %d" % (report["count"], report["verified"]))
        for f in report["fails"]:
            print("  ❌ " + f)
        print("结果：%d FAIL" % len(report["fails"]))
    raise SystemExit(1 if report["fails"] else 0)


if __name__ == "__main__":
    main()
