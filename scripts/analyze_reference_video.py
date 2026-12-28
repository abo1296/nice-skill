# -*- coding: utf-8 -*-
"""案例视频拆解器（v3.6.96）。

把用户给的一条参考视频，量化成可入库的镜头节奏数据：
  - 时长 / 分辨率 / 帧率
  - 切镜点与逐镜时长（ffmpeg scene 检测）
  - 中位/均值 / ≤2.5s 占比 / >6s 镜头 / 每 100 秒镜头数
  - 每个镜头中点帧的人脸检测（heuristic：有脸≈说话/反应镜，无脸≈插入/环境镜）
  - 建议节奏 preset（fast / standard / drama）
  - 逐镜联络表（中点帧，带时间戳）
  - 可选 Whisper 转写（用 WanGP 解释器）

用法：
  python analyze_reference_video.py --video case.mp4 --out build/case_A
  python analyze_reference_video.py --video case.mp4 --out build/case_A --transcribe
输出：case_analysis.json / case_analysis.md / shots.csv / contact_sheet.jpg
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import shutil
import subprocess
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_asset_review import load_face_detector  # noqa: E402  复用 YuNet 检测器


def _ffprobe(video):
    exe = shutil.which("ffprobe")
    if not exe:
        return {}
    p = subprocess.run(
        [exe, "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height,r_frame_rate",
         "-of", "json", video],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    try:
        data = json.loads(p.stdout or "{}")
    except json.JSONDecodeError:
        return {}
    fmt = data.get("format") or {}
    streams = data.get("streams") or []
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
    fps = video_stream.get("r_frame_rate") or "0/1"
    try:
        num, den = fps.split("/")
        fps = float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    return {
        "duration": float(fmt.get("duration") or 0),
        "width": video_stream.get("width"),
        "height": video_stream.get("height"),
        "fps": round(fps, 3) if fps else None,
    }


def _cuts_ffmpeg(video, threshold):
    exe = shutil.which("ffmpeg")
    if not exe:
        return None
    cmd = [exe, "-hide_banner", "-i", video, "-vf",
           "select='gt(scene,%s)',showinfo" % threshold, "-an", "-f", "null", "-"]
    p = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=1200)
    return [float(x) for x in re.findall(r"pts_time:([0-9.]+)", p.stderr or "")]


def _cuts_cv(video, threshold):
    cap = cv2.VideoCapture(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    prev = None
    cuts, idx = [], 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        small = cv2.resize(frame, (160, 284))
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
        cv2.normalize(hist, hist)
        if prev is not None:
            corr = cv2.compareHist(prev, hist, cv2.HISTCMP_CORREL)
            if 1.0 - corr > threshold:
                cuts.append(idx / fps)
        prev = hist
        idx += 1
    cap.release()
    return cuts


def _midpoint_frames(video, shots, detector=None):
    cap = cv2.VideoCapture(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frames = []
    for shot in shots:
        t = (shot["start"] + shot["end"]) / 2.0
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
        ok, frame = cap.read()
        if not ok:
            frame = np.zeros((284, 160, 3), np.uint8)
        count = 0
        if detector is not None:
            h, w = frame.shape[:2]
            detector.setInputSize((w, h))
            _ret, faces = detector.detect(frame)
            count = 0 if faces is None else len(faces)
        shot["has_face"] = (count > 0) if detector is not None else None
        shot["faces"] = int(count)
        frames.append((shot, frame))
    cap.release()
    return frames


def _contact_sheet(frames, out_path, cols=6, cell_w=220):
    if not frames:
        return None
    thumb_h = 0
    thumbs = []
    for shot, frame in frames:
        h, w = frame.shape[:2]
        th = int(cell_w * h / max(1, w))
        thumb_h = max(thumb_h, th)
        img = cv2.resize(frame, (cell_w, th))
        face_tag = "?" if shot.get("has_face") is None else ("脸" if shot["has_face"] else "插入")
        label = "%.1fs %s" % (shot["start"], face_tag)
        cv2.rectangle(img, (0, 0), (cell_w, 20), (0, 0, 0), -1)
        cv2.putText(img, label, (4, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                    (255, 255, 255), 1, cv2.LINE_AA)
        thumbs.append(img)
    rows = int(math.ceil(len(thumbs) / cols))
    sheet = np.zeros((rows * thumb_h, cols * cell_w, 3), np.uint8)
    for i, img in enumerate(thumbs):
        r, c = divmod(i, cols)
        sheet[r * thumb_h:r * thumb_h + img.shape[0], c * cell_w:(c + 1) * cell_w] = img
    # cv2.imwrite 在 Windows 上写不了中文路径，必须 imencode + tofile
    ext = os.path.splitext(out_path)[1] or ".jpg"
    ok, buf = cv2.imencode(ext, sheet)
    if not ok:
        return None
    buf.tofile(out_path)
    return out_path


def _stats(shots, duration):
    durations = [s["duration"] for s in shots]
    n = len(durations)
    if not n:
        return {}
    s = sorted(durations)
    med = s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0
    mean = sum(durations) / n
    return {
        "shots": n,
        "mean_seconds": round(mean, 2),
        "median_seconds": round(med, 2),
        "p25_seconds": round(s[max(0, n // 4)], 2),
        "p75_seconds": round(s[min(n - 1, n * 3 // 4)], 2),
        "le_2_5s_ratio": round(sum(1 for d in durations if d <= 2.5) / n, 3),
        "le_4s_ratio": round(sum(1 for d in durations if d <= 4) / n, 3),
        "gt_6s": sum(1 for d in durations if d > 6),
        "shots_per_100s": round(n / max(1e-6, duration) * 100, 1),
    }


def _suggest_preset(stats):
    if not stats:
        return "standard"
    if stats["median_seconds"] <= 2.5 and stats["shots_per_100s"] >= 25:
        return "fast"
    if stats["median_seconds"] <= 5.0 and stats["shots_per_100s"] >= 12:
        return "standard"
    return "drama"


def _transcribe(video, model_name):
    try:
        import whisper  # noqa: F401
    except ImportError:
        wan = os.environ.get("WANGP_PYTHON") or os.path.join(os.environ.get("WANGP_ROOT", os.path.join(os.path.expanduser("~"), "WanGP")), "env_venv", "Scripts", "python.exe")
        if os.path.isfile(wan) and os.path.realpath(sys.executable) != os.path.realpath(wan):
            os.execv(wan, [wan, os.path.abspath(__file__)] + sys.argv[1:])
        return None
    import whisper
    model = whisper.load_model(model_name)
    result = model.transcribe(video, language="zh", fp16=False)
    return [{"start": round(s.get("start", 0), 2), "end": round(s.get("end", 0), 2),
             "text": str(s.get("text") or "").strip()}
            for s in result.get("segments") or []]


def main():
    ap = argparse.ArgumentParser(description="案例视频拆解")
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", default=None, help="输出目录；默认 <视频目录>/_case_analysis")
    ap.add_argument("--threshold", type=float, default=0.28,
                    help="ffmpeg scene 阈值，默认 0.28")
    ap.add_argument("--transcribe", action="store_true", help="额外跑 Whisper（慢）")
    ap.add_argument("--whisper-model", default="small")
    args = ap.parse_args()

    if not os.path.isfile(args.video):
        raise SystemExit("video not found: " + args.video)
    out_dir = args.out or os.path.join(os.path.dirname(os.path.abspath(args.video)),
                                       "_case_analysis")
    os.makedirs(out_dir, exist_ok=True)

    meta = _ffprobe(args.video)
    duration = float(meta.get("duration") or 0)
    cuts = _cuts_ffmpeg(args.video, args.threshold)
    method = "ffmpeg-scene"
    if cuts is None:
        cuts = _cuts_cv(args.video, args.threshold)
        method = "cv2-histogram"
    cuts = sorted(set(round(c, 3) for c in cuts))
    if duration <= 0:
        cap = cv2.VideoCapture(args.video)
        duration = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / (cap.get(cv2.CAP_PROP_FPS) or 30)
        cap.release()
    marks = [0.0] + [c for c in cuts if 0 < c < duration] + [duration]
    shots = []
    for i, (a, b) in enumerate(zip(marks, marks[1:]), 1):
        if b - a < 0.15:
            continue
        shots.append({"index": len(shots) + 1, "start": round(a, 3),
                      "end": round(b, 3), "duration": round(b - a, 3)})

    detector, det_reason = load_face_detector()
    frames = _midpoint_frames(args.video, shots, detector)
    sheet = _contact_sheet(frames, os.path.join(out_dir, "contact_sheet.jpg"))

    stats = _stats(shots, duration)
    if detector is not None:
        stats["face_shots"] = sum(1 for s in shots if s.get("has_face"))
        stats["no_face_shots"] = sum(1 for s in shots if not s.get("has_face"))
        stats["no_face_ratio"] = round(
            stats["no_face_shots"] / max(1, len(shots)), 3)
    else:
        stats["face_detection_skipped"] = det_reason
    preset = _suggest_preset(stats)

    transcript = _transcribe(args.video, args.whisper_model) if args.transcribe else None
    payload = {
        "video": os.path.abspath(args.video),
        "meta": meta,
        "cut_method": method,
        "scene_threshold": args.threshold,
        "stats": stats,
        "suggested_preset": preset,
        "shots": shots,
        "transcript": transcript,
    }
    with open(os.path.join(out_dir, "case_analysis.json"), "w",
              encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "shots.csv"), "w",
              encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["index", "start", "end", "duration", "has_face", "faces"])
        for s in shots:
            w.writerow([s["index"], s["start"], s["end"], s["duration"],
                        s["has_face"], s["faces"]])

    md = [
        "# 案例拆解：%s" % os.path.basename(args.video),
        "",
        "- 时长：%.2fs｜%s×%s｜%s fps" % (
            duration, meta.get("width"), meta.get("height"), meta.get("fps")),
        "- 镜头数：%d｜中位 %.2fs｜均值 %.2fs｜≤2.5s %.0f%%｜>6s %d" % (
            stats["shots"], stats["median_seconds"], stats["mean_seconds"],
            stats["le_2_5s_ratio"] * 100, stats["gt_6s"]),
        "- 每 100 秒镜头数：%.1f｜建议 preset：**%s**" % (
            stats["shots_per_100s"], preset),
        ("- 有脸镜头 %d / 无脸镜头 %d（无脸≈插入/环境，heuristic）" % (
            stats["face_shots"], stats["no_face_shots"]))
        if "face_shots" in stats else "- 人脸检测跳过：%s" % stats.get("face_detection_skipped"),
        "",
        "逐镜：",
        "",
        "| # | 起 | 止 | 时长 | 有脸 |",
        "|---|---|---|---|---|",
    ]
    for s in shots:
        md.append("| %d | %.1f | %.1f | %.2f | %s |" % (
            s["index"], s["start"], s["end"], s["duration"],
            "是" if s["has_face"] else "否"))
    if sheet:
        md += ["", "联络表：`%s`" % sheet]
    with open(os.path.join(out_dir, "case_analysis.md"), "w",
              encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(md) + "\n")

    print("=" * 64)
    print("案例拆解")
    print("=" * 64)
    print("视频：%s" % args.video)
    print("时长 %.2fs｜%d 镜｜中位 %.2fs｜均值 %.2fs｜≤2.5s %.0f%%｜>6s %d" % (
        duration, stats["shots"], stats["median_seconds"], stats["mean_seconds"],
        stats["le_2_5s_ratio"] * 100, stats["gt_6s"]))
    print("每 100 秒 %.1f 镜｜建议 preset：%s" % (stats["shots_per_100s"], preset))
    if "no_face_shots" in stats:
        print("无脸镜头 %d/%d（%.0f%%）" % (
            stats["no_face_shots"], stats["shots"], stats["no_face_ratio"] * 100))
    else:
        print("人脸检测跳过：%s" % stats.get("face_detection_skipped"))
    print("输出：%s" % out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
