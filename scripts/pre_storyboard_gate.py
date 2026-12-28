# -*- coding: utf-8 -*-
"""分镜生成前的统一闸门（v3.6.64）。

在调用 `generate_storyboards` **之前**跑：
  1. 每镜参考图 ≤ 上限（默认 5，超限会被模型静默丢弃）；
  2. prompts.json 必须覆盖 script_plan 的全部镜头（缺镜直接拒）；
  3. 每镜 prompt 不能为空。

用法：
  python pre_storyboard_gate.py --prompts build/prompts.json \
      [--script-plan build/script_plan.json] [--units E1S01,E1S03] \
      [--max-refs 5] [--json]
退出码：有 FAIL → 1。
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_reference_budget as budget  # noqa: E402


def _load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser(description="分镜生成前闸门")
    ap.add_argument("--prompts", required=True)
    ap.add_argument("--script-plan", default=None)
    ap.add_argument("--intents", default=None, help="shot_intents.json，按 reference_plan 算参考图")
    ap.add_argument("--units", default=None, help="只查这些镜头，逗号分隔")
    ap.add_argument("--max-refs", type=int, default=5)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    prompts = _load(args.prompts)
    wanted = {u.strip() for u in args.units.split(",") if u.strip()} if args.units else None
    if wanted:
        prompts = {k: v for k, v in prompts.items() if k in wanted}

    fails = []
    ref_map = budget._prompt_refs(prompts)
    if args.intents:
        ref_map.update(budget._intent_refs(_load(args.intents)))
    rows = []
    for sid, payload in sorted(prompts.items()):
        scene = ((payload or {}).get("image_prompt") or {}).get("scene") or ""
        if not scene.strip():
            fails.append("%s 的 image_prompt.scene 为空" % sid)
        names = ref_map.get(sid, [])
        rows.append((sid, names))
        if len(names) > args.max_refs:
            fails.append("%s 参考图 %d 张 > 上限 %d：%s"
                         % (sid, len(names), args.max_refs, "、".join(names)))

    if not rows:
        fails.append("没有可检查的镜头（prompts 为空，或 --units 未匹配到任何镜头）")

    if args.script_plan:
        plan = _load(args.script_plan)
        plan_ids = [s.get("scene_id") for s in (plan.get("scenes") or [])
                    if s.get("scene_id")]
        missing = [sid for sid in plan_ids
                   if (not wanted or sid in wanted) and sid not in prompts]
        if missing:
            fails.append("script_plan 里有 %d 镜没有 prompt：%s"
                         % (len(missing), "、".join(missing)))

    report = {
        "shots": len(rows),
        "max_refs": args.max_refs,
        "over": [sid for sid, names in rows if len(names) > args.max_refs],
        "fails": fails,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print("=" * 60)
        print("分镜生成前闸门")
        print("=" * 60)
        print("镜头数：%d ｜ 参考图上限：%d" % (len(rows), args.max_refs))
        for sid, names in rows:
            flag = "❌" if len(names) > args.max_refs else "✅"
            print("  %s %s：%d 张%s"
                  % (flag, sid, len(names),
                     ("（%s）" % "、".join(names)) if names else ""))
        for f in fails:
            print("  ❌ " + f)
        print("结果：%d FAIL" % len(fails))
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
