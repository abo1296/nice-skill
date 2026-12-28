# -*- coding: utf-8 -*-
"""黑边检测：图片/视频上下（或左右）是否有硬黑边导致画面比例不对。

背景（2026-10-28 baijiu-pricing 实测）：本地 Qwen Image 把「图1、图2」参考图编号
理解成拼图，输出方形内容贴在 9:16 画布里，上下各留硬黑边；视频继承首帧后整片带黑边，
成片只能在后期用模糊填充救。此脚本用来在分镜/视频验收阶段直接拦住。

用法：
  python check_letterbox.py --dir <分镜或视频目录> [--aspect 9:16] [--max-ratio 0.08]
  python check_letterbox.py --file a.png --file b.mp4
退出码：任一项 FAIL → 1。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess

import numpy as np
from PIL import Image

DARK = 8.0          # 行平均亮度低于此值视为黑边
FRAME_STRIP = 0.03  # 取上下各 3% 的行做判断


def _img_array(path: str):
    im = Image.open(path).convert("L")
    return np.asarray(im, dtype=float)


def _video_frame(path: str, ts: float = 1.0):
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(ts), "-i", path,
                        "-frames:v", "1", tmp], check=True, timeout=60)
        return _img_array(tmp)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def measure(arr: np.ndarray) -> dict:
    h = arr.shape[0]
    band = max(1, int(h * FRAME_STRIP))
    rows = arr.mean(axis=1)
    top = float(rows[:band].mean())
    bot = float(rows[-band:].mean())
    # 从上往下连续为黑的行数 / 总高
    dark = rows < DARK
    top_run = 0
    for v in dark:
        if v:
            top_run += 1
        else:
            break
    bot_run = 0
    for v in dark[::-1]:
        if v:
            bot_run += 1
        else:
            break
    return {"top_mean": round(top, 1), "bot_mean": round(bot, 1),
            "top_dark_ratio": round(top_run / h, 3),
            "bot_dark_ratio": round(bot_run / h, 3)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir")
    ap.add_argument("--file", action="append", default=[])
    ap.add_argument("--max-ratio", type=float, default=0.08,
                    help="上下连续黑边占画面高度超过该比例即 FAIL（默认 8%%）")
    ap.add_argument("--waive", action="append", default=[],
                    metavar="FILE=REASON",
                    help="人工确认的暗部误报，可多次；如 E1S09.png=底部是深色桌面暗部")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    paths = list(args.file)
    if args.dir:
        for name in sorted(os.listdir(args.dir)):
            if name.lower().endswith((".png", ".jpg", ".jpeg", ".mp4", ".mov", ".webm")):
                paths.append(os.path.join(args.dir, name))
    if not paths:
        print("没有可检查的文件")
        return 2

    waived = {}
    for item in args.waive:
        name, _, reason = item.partition("=")
        if name.strip():
            waived[name.strip()] = reason.strip() or "人工确认误报"

    fails, warns, rows = [], [], []
    for path in paths:
        try:
            arr = _video_frame(path) if path.lower().endswith((".mp4", ".mov", ".webm")) else _img_array(path)
        except Exception as exc:  # noqa: BLE001
            fails.append("%s 读取失败：%s" % (os.path.basename(path), exc))
            continue
        m = measure(arr)
        name = os.path.basename(path)
        bad = max(m["top_dark_ratio"], m["bot_dark_ratio"]) > args.max_ratio
        is_waived = bad and name in waived
        rows.append((name, m, bad, is_waived))
        if bad and not is_waived:
            fails.append("%s 上下黑边 top=%.1f%% bot=%.1f%%（阈值 %.0f%%）"
                         % (name,
                            m["top_dark_ratio"] * 100, m["bot_dark_ratio"] * 100,
                            args.max_ratio * 100))
        elif is_waived:
            warns.append("%s waived：%s" % (name, waived[name]))

    if args.json:
        print(json.dumps({"results": [{"file": f, **m, "fail": b, "waived": w}
                                       for f, m, b, w in rows],
                          "fails": fails, "waived": warns}, ensure_ascii=False, indent=1))
    else:
        print("黑边检测｜阈值 %.0f%%｜文件 %d" % (args.max_ratio * 100, len(paths)))
        for f, m, b, w in rows:
            mark = "⚠️" if w else ("❌" if b else "✅")
            print("%s %-34s top=%5.1f%% bot=%5.1f%% top亮度=%5.1f"
                  % (mark, f, m["top_dark_ratio"] * 100,
                     m["bot_dark_ratio"] * 100, m["top_mean"]))
        print("结果：%d 项 FAIL（%d 项 waived）" % (len(fails), len(warns)))
        for f in fails:
            print("  -", f)
        for f in warns:
            print("  ~", f)
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
