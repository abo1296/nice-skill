#!/usr/bin/env python
"""事后擦除画面烧字（v3.6.71）。

定位：**最后手段**。烧字最好在生成前避掉（见 check_video_risks.py）；
已经烧进画面的，本地没有 LibTV 的 subtitle-eraser，只能用 ffmpeg 做近似处理。

三种模式：
  delogo  用四周像素插值盖住（默认，最不突兀，但大字会糊）
  blur    局部模糊
  cover   纯色块覆盖（最粗暴，适合角落小字）

用法：
  # 已知文字区域：x:y:w:h
  python scripts/erase_text.py --video E1S19.mp4 --box 0:820:720:200

  # 自动取底部 22%（常见字幕带）
  python scripts/erase_text.py --video E1S19.mp4 --auto-bottom --mode blur

  # 只看将执行的命令
  python scripts/erase_text.py --video E1S19.mp4 --auto-bottom --dry-run

⚠️ 这三种都会破坏原画面局部；能重生成就重生成。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys


def log(msg):
    print(msg, flush=True)


def probe_size(video):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "json", video],
        text=True, encoding="utf-8", errors="replace")
    stream = json.loads(out)["streams"][0]
    return int(stream["width"]), int(stream["height"])


def parse_boxes(args, vw, vh):
    boxes = []
    for raw in args.box or []:
        try:
            boxes.append(tuple(int(v) for v in raw.split(":")))
        except ValueError:
            raise SystemExit("❌ --box 格式应为 x:y:w:h")
    if args.auto_bottom:
        h = int(vh * args.bottom_pct)
        w = int(vw * args.width_pct)
        boxes.append(((vw - w) // 2, vh - h, w, h))
    if args.pad:
        boxes = [(max(0, x - args.pad), max(0, y - args.pad), w + 2 * args.pad,
                  h + 2 * args.pad) for x, y, w, h in boxes]
    clean = []
    for x, y, w, h in boxes:
        w, h = w - (w % 2), h - (h % 2)
        if w <= 0 or h <= 0 or x + w > vw or y + h > vh:
            raise SystemExit("❌ 区域越界：视频 %dx%d，框 %d,%d %dx%d"
                             % (vw, vh, x, y, w, h))
        clean.append((x, y, w, h))
    return clean


def build(video, boxes, mode, out, dry_run):
    if mode == "delogo":
        vf = ",".join("delogo=x=%d:y=%d:w=%d:h=%d" % b for b in boxes)
        cmd = ["ffmpeg", "-y", "-i", video, "-vf", vf, "-c:a", "copy", out]
    elif mode == "cover":
        vf = ",".join("drawbox=x=%d:y=%d:w=%d:h=%d:color=black@1:t=fill" % b
                      for b in boxes)
        cmd = ["ffmpeg", "-y", "-i", video, "-vf", vf, "-c:a", "copy", out]
    else:  # blur：只支持单框，多框请分次处理
        if len(boxes) != 1:
            raise SystemExit("❌ blur 模式一次只支持一个框")
        x, y, w, h = boxes[0]
        fc = ("[0:v]split[a][b];[b]crop=%d:%d:%d:%d,boxblur=20:20[c];"
              "[a][c]overlay=%d:%d[out]" % (w, h, x, y, x, y))
        cmd = ["ffmpeg", "-y", "-i", video, "-filter_complex", fc,
               "-map", "[out]", "-map", "0:a?", "-c:a", "copy", out]
    log("$ " + " ".join(cmd))
    if dry_run:
        return 0
    return subprocess.call(cmd)


def preview(video, boxes, out, at):
    vf = ",".join("drawbox=x=%d:y=%d:w=%d:h=%d:color=red@1:t=4" % b
                  for b in boxes)
    cmd = ["ffmpeg", "-y", "-ss", "%.2f" % at, "-i", video, "-frames:v", "1",
           "-vf", vf, out]
    log("$ " + " ".join(cmd))
    return subprocess.call(cmd)


def main():
    ap = argparse.ArgumentParser(description="事后擦除画面烧字（最后手段）")
    ap.add_argument("--video", required=True)
    ap.add_argument("--box", action="append", default=None,
                    help="文字区域 x:y:w:h，可重复给多个")
    ap.add_argument("--auto-bottom", action="store_true",
                    help="自动取底部字幕带")
    ap.add_argument("--bottom-pct", type=float, default=0.22,
                    help="--auto-bottom 的高度占比（默认 0.22）")
    ap.add_argument("--width-pct", type=float, default=1.0,
                    help="--auto-bottom 的宽度占比（默认 1.0）")
    ap.add_argument("--pad", type=int, default=0, help="四周外扩像素")
    ap.add_argument("--mode", choices=("delogo", "blur", "cover"), default="delogo")
    ap.add_argument("--preview", default=None,
                    help="先输出一张画了红框的预览图，确认位置再处理")
    ap.add_argument("--preview-only", action="store_true",
                    help="只出预览图，不处理视频")
    ap.add_argument("--preview-time", type=float, default=1.0)
    ap.add_argument("--out", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    src = os.path.abspath(args.video)
    if not os.path.isfile(src):
        log("❌ 文件不存在：%s" % src)
        return 1
    if not args.box and not args.auto_bottom:
        ap.error("必须给 --box 或 --auto-bottom")

    vw, vh = probe_size(src)
    boxes = parse_boxes(args, vw, vh)
    log("模式：%s ｜ 区域：%s" % (args.mode,
                                  "；".join("%d,%d %dx%d" % b for b in boxes)))
    if args.preview:
        rc = preview(src, boxes, args.preview, args.preview_time)
        log("预览图：%s" % os.path.abspath(args.preview))
        if rc != 0:
            return rc
        if args.preview_only:
            return 0
    elif args.preview_only:
        ap.error("--preview-only 需要同时给 --preview <png>")

    out = args.out or os.path.splitext(src)[0] + "_cleantext.mp4"
    if args.mode == "cover":
        log("⚠️ cover 会盖纯色块，只适合角落小字。")
    rc = build(src, boxes, args.mode, out, args.dry_run)
    if rc == 0 and not args.dry_run:
        log("输出：%s" % out)
        log("⚠️ 这是事后近似处理；能重生成就别用。")
    return rc


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
