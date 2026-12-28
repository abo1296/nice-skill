# -*- coding: utf-8 -*-
"""逐镜生产车道规划（v3.6.47）。

案例对比结论：LibTV 的镜头不是同一条路，常见 i2i 变体、i2v、v2v 延长、
draft→final、多版本。本脚本按提示词/参考图/风险预检给出**建议车道**：

  - image_to_video  默认：分镜图直接进视频
  - image_chain     参考图 >=6：先做变体/角色卡，再进视频
  - draft_final     长镜/高风险：先草稿，选版后出正片
  - multi_version   高风险/首尾镜：出 2 版，选一版
  - text_to_video   无参考图：纯文生视频（少见）

输出 build/video_lanes.json，供 run_videos.py 读取 variants；draft_first 需按
references/draft-final.md 手动切换 shim 参数（本地 H3 没有 per-request steps）。

用法：
  python plan_video_lanes.py --prompts build/prompts.json \
      --script-plan build/script_plan.json --risk-report build/video_risk_report.json \
      --out build/video_lanes.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def _load(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def _refs(prompt_item, scene_item):
    rp = (prompt_item or {}).get("reference_plan") or {}
    if isinstance(rp, dict) and rp.get("refs"):
        return len(rp["refs"])
    sc = scene_item or {}
    names = []
    for key in ("characters_in_scene", "characters_in_segment", "scenes", "props"):
        v = sc.get(key)
        if isinstance(v, list):
            names.extend(str(x) for x in v)
    return len({x for x in names if x})


def plan(prompts, script_plan=None, risk_report=None):
    sidx = {}
    for sc in (script_plan or {}).get("scenes") or []:
        sid = sc.get("scene_id") or sc.get("shot_id")
        if sid:
            sidx[str(sid)] = sc
    risks = (risk_report or {}).get("units") or {}
    lanes = {}
    for i, (unit, item) in enumerate((prompts or {}).items()):
        unit = str(unit)
        sc = sidx.get(unit) or {}
        refs = _refs(item, sc)
        duration = float(sc.get("duration_seconds") or 0)
        risk = (risks.get(unit) or {}).get("risk") or "low"
        first_last = unit.endswith("S01") or unit.endswith("S19")

        if refs == 0:
            lane, variants, draft_first = "text_to_video", 1, False
            reason = "没有参考图/分镜图，先确认是否纯文生视频"
        elif risk == "high" or (first_last and duration >= 8):
            lane, variants, draft_first = "multi_version", 2, True
            reason = "高风险/首尾英雄镜：先草稿或直接出 2 版，选一版再定"
        elif refs >= 6:
            lane, variants, draft_first = "image_chain", 1, False
            reason = "参考图 ≥6：先做角色/场景变体，再进视频"
        elif duration >= 10:
            lane, variants, draft_first = "draft_final", 1, True
            reason = "单镜 ≥10s：先低清/少步数草稿，再出正片"
        else:
            lane, variants, draft_first = "image_to_video", 1, False
            reason = "常规单镜：分镜图直接进视频"

        lanes[unit] = {
            "lane": lane,
            "variants": variants,
            "draft_first": draft_first,
            "risk": risk,
            "refs": refs,
            "duration_seconds": duration,
            "reason": reason,
        }
    counts = {}
    for v in lanes.values():
        counts[v["lane"]] = counts.get(v["lane"], 0) + 1
    return {"lanes": lanes, "summary": {"counts": counts,
            "multi_version_units": [k for k, v in lanes.items() if v["lane"] == "multi_version"],
            "draft_first_units": [k for k, v in lanes.items() if v["draft_first"]]}}


def main():
    ap = argparse.ArgumentParser(description="逐镜生产车道规划")
    ap.add_argument("--prompts", required=True)
    ap.add_argument("--script-plan", default=None)
    ap.add_argument("--risk-report", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    payload = plan(
        _load(args.prompts),
        _load(args.script_plan) if args.script_plan else {},
        _load(args.risk_report) if args.risk_report else {},
    )
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 68)
        print("逐镜生产车道")
        print("=" * 68)
        for unit, v in payload["lanes"].items():
            print("  %-7s %-14s variants=%s draft_first=%-5s risk=%-6s refs=%-2s %s"
                  % (unit, v["lane"], v["variants"], v["draft_first"], v["risk"], v["refs"], v["reason"]))
        print("-" * 68)
        print("分布：%s" % ", ".join("%s=%s" % (k, v) for k, v in sorted(payload["summary"]["counts"].items())))
        if args.out:
            print("报告：%s" % args.out)


if __name__ == "__main__":
    main()
