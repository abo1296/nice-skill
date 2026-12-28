# -*- coding: utf-8 -*-
"""配方库完整性校验（v3.6.55）。

检查：
  - id 唯一、必填字段齐全（id/name/when/tags/template）；
  - 模板里的 {{变量}} 没有空占位符 / 未闭合；
  - 每个配方至少有一个可用输出（action 或 workflow 或 description）；
  - required_assets 里的名字在模板里至少出现一次（WARN，不阻断）。

用法：
  python audit_recipes.py
  python audit_recipes.py --json
退出码：有 FAIL → 1。
"""
from __future__ import annotations

import argparse
import io
import json
import re
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / "references" / "recipe-library"
FILES = ["shot_recipes.json", "combo_recipes.json", "project_recipes.json"]
PLACEHOLDER = re.compile(r"\{\{(\w*)\}\}")
REQUIRED = ("id", "name", "when", "tags")


def _load(path):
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


def audit():
    items = []
    for name in FILES:
        for item in _load(LIB / name):
            item = dict(item)
            item["_file"] = name
            items.append(item)

    all_ids = {str(x.get("id") or "") for x in items}
    fails, warns = [], []

    status_path = LIB / "recipe-status.json"
    verified = set()
    if status_path.is_file():
        with io.open(status_path, encoding="utf-8") as f:
            verified = set(json.load(f).get("verified") or [])
        for rid in sorted(verified - all_ids):
            fails.append("recipe-status.json 里的 %s 不存在" % rid)
    seen = set()
    for item in items:
        rid = str(item.get("id") or "")
        prefix = "%s(%s)" % (rid or "?", item["_file"])
        if not rid:
            fails.append("%s 缺 id" % prefix)
        elif rid in seen:
            fails.append("%s id 重复" % prefix)
        seen.add(rid)
        for key in REQUIRED:
            if not item.get(key):
                fails.append("%s 缺 %s" % (prefix, key))

        texts = list(_strings(item.get("template") or {}))
        for text in texts:
            for m in PLACEHOLDER.finditer(text):
                if not m.group(1):
                    fails.append("%s 有空占位符 {{}}" % prefix)
            if text.count("{{") != text.count("}}"):
                fails.append("%s 占位符未闭合" % prefix)

        has_output = bool(
            item.get("workflow")
            or item.get("beats")
            or (item.get("template") or {}).get("action")
            or (item.get("template") or {}).get("workflow")
            or (item.get("template") or {}).get("description")
        )
        if not has_output:
            fails.append("%s 没有可用输出（action/workflow/description/beats）" % prefix)

        # 组合配方的 beats 必须引用真实存在的配方，否则就是死模具
        for beat in item.get("beats") or []:
            ref = str((beat or {}).get("recipe") or "")
            if not ref:
                fails.append("%s 有 beat 缺 recipe" % prefix)
            elif ref not in all_ids:
                fails.append("%s 引用了不存在的配方 %s" % (prefix, ref))

        # required_assets 是资产语义（character/scene/prop），不要求变量名完全相同：
        # scene 对应 {{scene_anchor}} 也算命中，因此按前缀匹配。
        assets = [str(x) for x in (item.get("required_assets") or [])]
        blob = "\n".join(texts)
        for a in assets:
            if ("{{%s" % a) not in blob:
                warns.append("%s required_assets 里的 %s 没在模板出现" % (prefix, a))

    verified = verified & all_ids
    return {"files": FILES, "count": len(items),
            "verified": len(verified), "unverified": len(all_ids) - len(verified),
            "fails": fails, "warns": warns}


def main():
    ap = argparse.ArgumentParser(description="配方库完整性校验")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    report = audit()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print("=" * 60)
        print("配方库校验")
        print("=" * 60)
        print("配方数：%d ｜ 已验证：%d ｜ 未验证：%d ｜ 文件：%s"
              % (report["count"], report["verified"], report["unverified"],
                 "、".join(report["files"])))
        for f in report["fails"]:
            print("  ❌ " + f)
        for w in report["warns"]:
            print("  ⚠️  " + w)
        print("结果：%d FAIL / %d WARN" % (len(report["fails"]), len(report["warns"])))
    raise SystemExit(1 if report["fails"] else 0)


if __name__ == "__main__":
    main()
