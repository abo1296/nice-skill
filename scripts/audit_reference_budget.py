# -*- coding: utf-8 -*-
"""参考图预算闸门（v3.6.60）。

本地图像模型（qwen_image_21_7B）参考图上限 5 张；超出会被静默丢弃，
是 v4 E1S15–17 错人的根因之一。本脚本在生成分镜/视频前查每镜参考图数量。

参考图来源（按优先级）：
  1. `--manifest refs.json`：显式清单
     {"E1S01": ["a.png", "b.png"]} 或 {"E1S01": 6}
  2. `prompts.json`：数每镜 image_prompt.scene 里的 `@[名称]` 锚点
     （这是上限代理值：一个锚点最多对应一张参考图）

用法：
  python audit_reference_budget.py --prompts build/prompts.json
  python audit_reference_budget.py --prompts build/prompts.json --max-refs 5
  python audit_reference_budget.py --manifest build/refs.json --json
退出码：有超限 → 1。
"""
from __future__ import annotations

import argparse
import io
import json
import re

ANCHOR = re.compile(r"@\[([^\]]+)\]")


def _load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def _prompt_refs(prompts):
    out = {}
    for sid, payload in prompts.items():
        scene = ((payload or {}).get("image_prompt") or {}).get("scene") or ""
        names = []
        for name in ANCHOR.findall(scene):
            if name not in names:
                names.append(name)
        out[sid] = names
    return out


def _intent_refs(intents):
    """从逐镜 reference_plan 取真实参考清单；纯名字提示词不再靠 @ 锚点猜数量。"""
    out = {}
    for shot in intents.get("shots") or []:
        sid = shot.get("shot_id")
        if not sid:
            continue
        plan = shot.get("reference_plan") or {}
        names = []
        for ref in plan.get("refs") or []:
            if not isinstance(ref, dict):
                continue
            key = "%s/%s/%s" % (ref.get("role") or "", ref.get("name") or "",
                                ref.get("source") or "")
            if key not in names:
                names.append(key)
        out[sid] = names
    return out


def _manifest_refs(manifest):
    out = {}
    for sid, value in manifest.items():
        if isinstance(value, int):
            out[sid] = ["<count:%d>" % value] * value
        elif isinstance(value, (list, tuple)):
            out[sid] = [str(x) for x in value]
        else:
            out[sid] = []
    return out


def audit(refs, max_refs):
    fails = []
    rows = []
    for sid in sorted(refs):
        names = refs[sid]
        count = len(names)
        rows.append((sid, count, names))
        if count > max_refs:
            fails.append("%s 参考图 %d 张 > 上限 %d：%s"
                         % (sid, count, max_refs, "、".join(names)))
    return rows, fails


def main():
    ap = argparse.ArgumentParser(description="参考图预算审计")
    ap.add_argument("--prompts", help="build/prompts.json（旧稿从 @[锚点] 估算）")
    ap.add_argument("--intents", help="build/shot_intents.json（优先按 reference_plan 计算）")
    ap.add_argument("--manifest", help="显式参考图清单 JSON")
    ap.add_argument("--max-refs", type=int, default=5)
    ap.add_argument("--units", default=None,
                    help="只查这些镜头，逗号分隔（如 E1S01,E1S03）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if not args.prompts and not args.manifest and not args.intents:
        raise SystemExit("至少给 --prompts、--intents 或 --manifest")

    refs = {}
    if args.prompts:
        refs.update(_prompt_refs(_load(args.prompts)))
    if args.intents:
        refs.update(_intent_refs(_load(args.intents)))
    if args.manifest:
        refs.update(_manifest_refs(_load(args.manifest)))
    if args.units:
        wanted = {u.strip() for u in args.units.split(",") if u.strip()}
        refs = {k: v for k, v in refs.items() if k in wanted}

    rows, fails = audit(refs, args.max_refs)
    report = {
        "max_refs": args.max_refs,
        "shots": len(rows),
        "over": [sid for sid, count, _ in rows if count > args.max_refs],
        "fails": fails,
    }

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print("=" * 60)
        print("参考图预算审计")
        print("=" * 60)
        print("上限：%d 张/镜 ｜ 镜头数：%d" % (args.max_refs, len(rows)))
        for sid, count, names in rows:
            flag = "❌" if count > args.max_refs else "✅"
            print("  %s %s：%d 张%s"
                  % (flag, sid, count,
                     ("（%s）" % "、".join(names)) if names else ""))
        print("结果：%d FAIL" % len(fails))
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
