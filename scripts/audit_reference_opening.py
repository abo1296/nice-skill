# -*- coding: utf-8 -*-
"""reference_video 开头参考图闪帧审计（v3.6.82）。

本地 H3 Ref2VA 偶尔会把参考图本身（角色九宫格/资产 sheet）当成视频开头，
约 0.5 秒后才切到实拍画面。这种片子在字幕闸门里只会被当成“底部有字”，
但真正的问题是**第一帧就是参考图**。

检测两条：
  1. 高亮低饱和（近白）像素占比 —— 抓白底资产 sheet；
  2. 多格拼图 —— 抓“暖色实拍拼图”型场景参考板（v3.6.100）。
     拼缝特征：中心/三分位有贯穿全幅的强边缘，且拼缝本身是一条窄而均匀的线。
     白底闸门抓不到这类图（实测场景 sheet 峰值只有 4%），必须单独判。
用法：
  python audit_reference_opening.py --project <项目目录> [--seconds 1.0] [--json]
  python audit_reference_opening.py --project <项目目录> --no-grid   # 只查白底
退出码：检出疑似参考图开头 → 1；非 reference_video → 0（N/A）。
"""
from __future__ import annotations

import argparse
import json
import os

import cv2
import numpy as np


def _load(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def _videos(project):
    d = os.path.join(project, "reference_videos")
    if not os.path.isdir(d):
        return []
    return sorted(os.path.join(d, n) for n in os.listdir(d)
                  if n.lower().endswith(".mp4"))


def _white_ratio(frame):
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (0, 0, 225), (180, 30, 255))
    return float(np.count_nonzero(mask)) / float(mask.size)


# --------------------------------------------------------------------------- #
# 多格拼图检测（v3.6.100）
#
# 场景资产图常见 2×2 四视图；H3 在多镜契约下会把这种参考板当成第一镜渲染。
# 拼图的两个特征：
#   1) 至少一个方向有贯穿全幅的强边缘（拼缝）；
#   2) 拼缝本身是一条窄而均匀的线（白边/深边），实拍画面里的门框、桌沿不会同时满足。
# --------------------------------------------------------------------------- #

def _line_stats(gray, axis, center, win_frac):
    """返回拼缝候选：位置、峰值、覆盖率、基线、附近最均匀的一条线的标准差。"""
    g = gray.astype(np.int16)
    if axis == "v":
        diff = np.abs(g[:, 2:] - g[:, :-2])
        prof = diff.mean(axis=0)
        cov = (diff > 18).mean(axis=0)
        length = gray.shape[1]
    else:
        diff = np.abs(g[2:, :] - g[:-2, :])
        prof = diff.mean(axis=1)
        cov = (diff > 18).mean(axis=1)
        length = gray.shape[0]
    win = max(2, int(length * win_frac))
    lo, hi = max(0, center - win), min(len(prof), center + win + 1)
    band = prof[lo:hi]
    if band.size == 0:
        return None
    idx = lo + int(band.argmax())
    sides = np.concatenate([prof[max(0, lo - 60):lo], prof[hi:hi + 60]])
    base = float(np.median(sides)) if sides.size else 1.0

    def _line(frame_lines):
        return min(float(line.std()) for line in frame_lines)

    if axis == "v":
        near = [gray[:, i] for i in range(max(0, idx - 4), min(gray.shape[1], idx + 5))]
    else:
        near = [gray[i, :] for i in range(max(0, idx - 4), min(gray.shape[0], idx + 5))]
    return {
        "idx": idx,
        "peak": float(prof[idx]),
        "coverage": float(cov[idx]),
        "base": base,
        "ratio": float(prof[idx] / max(1.0, base)),
        "uniform_std": _line(near) if near else 999.0,
    }


def _panel_grid(frame):
    """判断这一帧是不是多格拼图。返回 (is_grid, detail)。"""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    probes = []
    for frac in (0.5, 1.0 / 3.0, 2.0 / 3.0):
        probe = {
            "v": _line_stats(gray, "v", int(w * frac), 0.06),
            "h": _line_stats(gray, "h", int(h * frac), 0.06),
        }
        if not probe["v"] or not probe["h"]:
            continue
        v, hstats = probe["v"], probe["h"]
        v_strong = v["peak"] >= 15 and v["coverage"] >= 0.35 and v["ratio"] >= 3.0
        h_strong = hstats["peak"] >= 25 and hstats["coverage"] >= 0.60 and hstats["ratio"] >= 4.0
        uniform = v["uniform_std"] < 22 or hstats["uniform_std"] < 22
        if v_strong and h_strong and uniform:
            return True, {"frac": frac, "v": v, "h": hstats}
        probes.append(probe)
    return False, {"probes": probes}


def audit(path, seconds=1.0, max_ratio=0.45, grid=True, grid_min_hits=2):
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return {"status": "fail", "error": "cannot open"}
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    step = max(1, int(round(fps / 5.0)))
    limit = int(round(fps * seconds))
    idx = 0
    ratios = []
    grid_hits = 0
    grid_detail = None
    while idx <= limit:
        ok, frame = cap.read()
        if not ok:
            break
        if idx % step == 0:
            ratios.append(_white_ratio(frame))
            if grid:
                is_grid, detail = _panel_grid(frame)
                if is_grid:
                    grid_hits += 1
                    grid_detail = grid_detail or detail
        idx += 1
    cap.release()
    peak = max(ratios) if ratios else 0.0
    mean = sum(ratios) / len(ratios) if ratios else 0.0
    white_fail = peak >= max_ratio
    grid_fail = grid and grid_hits >= grid_min_hits
    status = "fail" if (white_fail or grid_fail) else "pass"
    return {
        "status": status,
        "sampled_frames": len(ratios),
        "max_white_ratio": round(peak, 3),
        "mean_white_ratio": round(mean, 3),
        "white_fail": white_fail,
        "grid_frames": grid_hits,
        "grid_fail": grid_fail,
        "grid_detail": grid_detail if grid_fail else None,
        "threshold": max_ratio,
        "seconds": seconds,
    }


def main():
    ap = argparse.ArgumentParser(description="reference_video 开头参考图闪帧审计")
    ap.add_argument("--project", required=True)
    ap.add_argument("--seconds", type=float, default=1.0)
    ap.add_argument("--max-ratio", type=float, default=0.45)
    ap.add_argument("--no-grid", action="store_true", help="关闭多格拼图检测")
    ap.add_argument("--grid-min-hits", type=int, default=2,
                    help="开头采样里命中多少帧判 FAIL（默认 2）")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    project_json = _load(os.path.join(args.project, "project.json"))
    if project_json.get("generation_mode") != "reference_video":
        print("N/A：不是 reference_video 项目")
        return 0

    items = {}
    for path in _videos(args.project):
        name = os.path.splitext(os.path.basename(path))[0]
        items[name] = audit(path, args.seconds, args.max_ratio,
                            grid=not args.no_grid, grid_min_hits=args.grid_min_hits)
    failed = [k for k, v in items.items() if v.get("status") == "fail"]
    payload = {
        "project": args.project,
        "seconds": args.seconds,
        "threshold": args.max_ratio,
        "items": items,
        "failed": failed,
    }
    out = args.out or os.path.join(args.project, "build", "reference_opening_report.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("reference_video 开头参考图闪帧审计")
        print("=" * 64)
        for name, v in items.items():
            print("  %-10s %-4s peak=%.0f%% mean=%.0f%% grid=%d"
                  % (name, v.get("status"), v.get("max_white_ratio", 0) * 100,
                     v.get("mean_white_ratio", 0) * 100, v.get("grid_frames", 0)))
        print("结果：%d FAIL" % len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
