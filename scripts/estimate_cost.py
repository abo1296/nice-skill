# -*- coding: utf-8 -*-
"""成本 / 耗时估算（v3.6.65）。

只读估算，不提交任何任务：
  - 时长：从 script_plan 汇总镜头秒数；
  - 视频耗时：秒数 × 校准文件里的「分钟/视频秒」（没有校准就明确标 fallback）；
  - 图片：待生成资产数 + 分镜数；给了 --minutes-per-image 才算时间；
  - 成本：本地 WanGP 默认 0；给 --rates 才按云端费率算。

用法：
  python estimate_cost.py --script-plan build/script_plan.json
  python estimate_cost.py --script-plan build/script_plan.json \
      --calibration build/timing_calibration.json --project <项目目录> \
      --minutes-per-image 2 --rates rates.json --json

rates.json 示例（单位：元）：
  {"image": 0.2, "video_second": 0.5, "tts_per_1000_chars": 0.1}
"""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path

DEFAULT_RATE = 3.6  # v4 实测；没有校准文件时只作提示值
SHEET_KEYS = {
    "characters": ("character_sheet", "reference_image"),
    "scenes": ("scene_sheet", "reference_image"),
    "props": ("prop_sheet", "product_sheet", "reference_image"),
    "products": ("product_sheet", "prop_sheet", "reference_image"),
}


def _load(path):
    with io.open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def _shots(plan):
    scenes = plan.get("scenes") or plan.get("units") or []
    durations = []
    for s in scenes:
        value = s.get("duration_seconds") or s.get("duration") or 0
        try:
            durations.append(float(value))
        except (TypeError, ValueError):
            continue
    return len(scenes), durations


def _pending_assets(project):
    path = Path(project)
    path = path / "project.json" if path.is_dir() else path
    if not path.is_file():
        return None
    data = _load(path)
    pending = 0
    for table, keys in SHEET_KEYS.items():
        entries = data.get(table)
        if not isinstance(entries, dict):
            continue
        for entry in entries.values():
            if not isinstance(entry, dict):
                pending += 1
                continue
            if not any(entry.get(k) for k in keys):
                pending += 1
    return pending


def main():
    ap = argparse.ArgumentParser(description="成本 / 耗时估算（只读）")
    ap.add_argument("--script-plan", required=True)
    ap.add_argument("--calibration", default=str(Path("build") / "timing_calibration.json"))
    ap.add_argument("--project", default=None, help="项目目录；用来数待生成资产")
    ap.add_argument("--minutes-per-image", type=float, default=None,
                    help="单张图平均耗时（分钟）；不给则图片阶段只计数不计时")
    ap.add_argument("--overhead-minutes-per-shot", type=float, default=0.0,
                    help="每镜额外开销（人工/重试/切换）")
    ap.add_argument("--rates", default=None, help="费率 JSON；不给按本地 0 成本")
    ap.add_argument("--tts-chars", type=int, default=0, help="TTS 字符数（可选）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    shots, durations = _shots(_load(args.script_plan))
    seconds = sum(durations)

    rate, rate_src = DEFAULT_RATE, "fallback-v4"
    calib = Path(args.calibration)
    if calib.is_file():
        data = _load(calib)
        value = data.get("minutes_per_video_second")
        if value:
            rate, rate_src = float(value), str(calib)

    pending_assets = _pending_assets(args.project) if args.project else None
    images = shots + (pending_assets or 0)
    video_minutes = seconds * rate
    image_minutes = images * args.minutes_per_image if args.minutes_per_image else None
    overhead = shots * args.overhead_minutes_per_shot
    total_minutes = video_minutes + overhead + (image_minutes or 0)

    rates = {"image": 0.0, "video_second": 0.0, "tts_per_1000_chars": 0.0}
    rates_src = "local-default (0)"
    if args.rates:
        rates.update({k: float(v) for k, v in _load(args.rates).items()
                      if k in rates})
        rates_src = args.rates
    image_cost = images * rates["image"]
    video_cost = seconds * rates["video_second"]
    tts_cost = args.tts_chars / 1000.0 * rates["tts_per_1000_chars"]
    total_cost = image_cost + video_cost + tts_cost

    report = {
        "shots": shots,
        "video_seconds": round(seconds, 1),
        "pending_assets": pending_assets,
        "images_planned": images,
        "timing": {
            "minutes_per_video_second": rate,
            "source": rate_src,
            "video_minutes": round(video_minutes, 1),
            "image_minutes": round(image_minutes, 1) if image_minutes is not None else None,
            "overhead_minutes": round(overhead, 1),
            "total_minutes": round(total_minutes, 1),
        },
        "cost": {
            "rates_source": rates_src,
            "image": round(image_cost, 2),
            "video": round(video_cost, 2),
            "tts": round(tts_cost, 2),
            "total": round(total_cost, 2),
        },
    }

    text = json.dumps(report, ensure_ascii=False, indent=1)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    if args.json:
        print(text)
        return
    t, c = report["timing"], report["cost"]
    print("镜头 %d ｜ 视频 %.1f 秒 ｜ 图片 %d 张（待生成资产 %s 张）"
          % (shots, seconds, images,
             pending_assets if pending_assets is not None else "未统计"))
    print("视频耗时：%.1f 分钟（%.2f 分钟/秒，来源：%s）"
          % (t["video_minutes"], t["minutes_per_video_second"], t["source"]))
    if t["image_minutes"] is None:
        print("图片耗时：未估算（加 --minutes-per-image）")
    else:
        print("图片耗时：%.1f 分钟" % t["image_minutes"])
    print("合计耗时：%.1f 分钟（含每镜开销 %.1f）"
          % (t["total_minutes"], t["overhead_minutes"]))
    print("成本：%.2f 元（图片 %.2f / 视频 %.2f / TTS %.2f；费率来源：%s）"
          % (c["total"], c["image"], c["video"], c["tts"], c["rates_source"]))
    if rate_src == "fallback-v4":
        print("⚠️  没有校准文件，视频耗时用的是 v4 经验值；跑完用 calibrate_timing.py 校准")
    if args.out:
        print("已写：%s" % args.out)


if __name__ == "__main__":
    main()
