# -*- coding: utf-8 -*-
"""坏帧与切点亮度检测（vendor/drama-skills delivery-verify 转写）。

对每个切点，抽切点前后各一帧的平均亮度（0-255，YAVG），差 > 阈值（默认 20）的
列进「逐帧查看」。只报该看哪里，不阻断交付。
"""
import argparse
import re
import subprocess


def _brightness(video, t):
    """抽 video 在 t 秒处那一帧的平均亮度 YAVG（0-255）。"""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "info", "-ss", "%.3f" % t,
           "-i", video, "-vf", "signalstats,metadata=print",
           "-frames:v", "1", "-f", "null", "-"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except FileNotFoundError:
        raise SystemExit("❌ 找不到 ffmpeg —— 先装进 PATH（或调 vendor ffmpeg-skill 的环境）")
    m = re.search(r"lavfi\.signalstats\.YAVG=([0-9.]+)", p.stderr)
    return float(m.group(1)) if m else None


def main():
    ap = argparse.ArgumentParser(description="切点亮度差检测（坏帧判据：差 >20 逐帧查看）")
    ap.add_argument("video", help="成片 mp4")
    ap.add_argument("--cuts", required=True,
                    help="切点时间戳（秒），逗号分隔，如 3.5,8.2,20.0")
    ap.add_argument("--threshold", type=float, default=20.0)
    args = ap.parse_args()

    cuts = []
    for tok in args.cuts.split(","):
        tok = tok.strip()
        if not tok:
            continue
        try:
            cuts.append(float(tok))
        except ValueError:
            raise SystemExit("❌ 切点时间戳不是数字：%s" % tok)

    print("切点亮度差检测（阈值 %.0f）：" % args.threshold)
    flagged = 0
    for t in cuts:
        before = _brightness(args.video, max(0.0, t - 0.1))
        after = _brightness(args.video, t + 0.1)
        if before is None or after is None:
            print("  %8.2fs  ❌ 抽帧失败（前后=%s/%s）" % (t, before, after))
            flagged += 1
            continue
        diff = abs(after - before)
        mark = "⚠️ 逐帧查看" if diff > args.threshold else "ok"
        print("  %8.2fs  前 %.1f → 后 %.1f  差 %.1f  %s"
              % (t, before, after, diff, mark))
        if diff > args.threshold:
            flagged += 1
    print("-" * 52)
    print("共 %d 个切点，%d 个超过阈值（只报该看哪里，不阻断交付）" % (len(cuts), flagged))


if __name__ == "__main__":
    main()
