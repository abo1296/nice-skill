# -*- coding: utf-8 -*-
"""用实测报告校准「分钟 / 视频秒」（v3.6.47）。

reborn-revenge-v4 的旧估值是 1.25 分钟/视频秒，实际 3.60，排期差 2.9 倍。
run_videos.py 现在会给每条结果写 elapsed_seconds / duration_seconds；
本脚本汇总成 build/timing_calibration.json，下次 run_videos 用它估 ETA。

用法：
  python calibrate_timing.py --report build/video_run_report.json \
      --out build/timing_calibration.json
  python calibrate_timing.py --report ... --script-plan build/script_plan.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def _load(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def calibrate(report, script_plan=None):
    durations = {}
    if script_plan:
        for sc in (script_plan or {}).get("scenes") or []:
            sid = sc.get("scene_id") or sc.get("shot_id")
            if sid:
                durations[str(sid)] = float(sc.get("duration_seconds") or 0)

    rows = []
    for r in report.get("results") or []:
        unit = str(r.get("unit") or "")
        elapsed = float(r.get("elapsed_seconds") or 0)
        dur = float(r.get("duration_seconds") or durations.get(unit) or 0)
        if elapsed > 0 and dur > 0 and r.get("ok", True):
            rows.append((unit, elapsed, dur))

    total_elapsed = sum(x[1] for x in rows)
    total_video = sum(x[2] for x in rows)
    return {
        "source": report.get("project"),
        "sample_count": len(rows),
        "total_elapsed_seconds": round(total_elapsed, 1),
        "total_video_seconds": round(total_video, 1),
        "minutes_per_video_second": round(total_elapsed / 60.0 / total_video, 3) if total_video else None,
        "minutes_per_video": round(total_elapsed / 60.0 / len(rows), 2) if rows else None,
        "units": [{"unit": u, "elapsed_seconds": round(e, 1),
                   "duration_seconds": round(d, 1),
                   "minutes_per_video_second": round(e / 60.0 / d, 3)} for u, e, d in rows],
    }


def main():
    ap = argparse.ArgumentParser(description="校准分钟/视频秒")
    ap.add_argument("--report", required=True)
    ap.add_argument("--script-plan", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    payload = calibrate(_load(args.report),
                        _load(args.script_plan) if args.script_plan else None)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 60)
        print("时间校准")
        print("=" * 60)
        print("样本 %s ｜ 视频总秒 %.1f ｜ 墙钟分钟 %.1f ｜ 分钟/视频秒 %s"
              % (payload["sample_count"], payload["total_video_seconds"],
                 (payload["total_elapsed_seconds"] or 0) / 60.0,
                 payload["minutes_per_video_second"]))
        if args.out:
            print("已写 %s" % args.out)


if __name__ == "__main__":
    main()
