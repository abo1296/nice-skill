# -*- coding: utf-8 -*-
"""画面字幕硬闸门（v3.6.101）。

规则：所有生成视频不得出现画面字幕/对白烧字。
检测：抽帧后在底部/中部字幕带找白色字状连通域，再用三条证据判真字幕：
      ① 同一基线（字底对齐）+ 水平居中：短到 2–8 个字也能抓到；
      ② 长行 + 强黑描边：字底不齐的长字幕（滚入/淡入帧）也能抓到；
      ③ 两条都不成立时一律不算字幕，避免把白墙/白柜门/反光当烧字。

用法：
  python audit_video_subtitles.py --project <项目目录>
  python audit_video_subtitles.py --project <项目目录> --scan-fps 2 --json
退出码：检出疑似画面字幕 → 1；否则 0。
"""
from __future__ import annotations

import argparse
import json
import os

import cv2
import numpy as np

# 长字幕兜底：字块数达到这个量且黑描边足够强，即使字底不齐也判字幕。
LONG_ROW_COMPONENTS = 6
# 短字幕基线判据也要求最低黑描边：白灯/货架标签/水果价签能凑出 3–4 个白块，
# 但没有字幕那种黑色描边（实测误报 dark_ratio 0.20–0.22，真字幕 ≥0.27）。
BASELINE_MIN_OUTLINE = 0.25


def _load_project(project):
    path = os.path.join(project, "project.json")
    if not os.path.isfile(path):
        raise SystemExit("project.json not found: " + path)
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def _videos(project, pj):
    mode = pj.get("generation_mode") or "storyboard"
    sub = "reference_videos" if mode == "reference_video" else "videos"
    d = os.path.join(project, sub)
    if not os.path.isdir(d):
        return []
    return sorted(os.path.join(d, n) for n in os.listdir(d)
                  if n.lower().endswith(".mp4"))


def _text_evidence(frame, top_pct=0.66, bottom_pct=1.0):
    """在指定纵向带内找白色字状连通域，返回判字幕要用的证据。

    ``baseline_std`` 是同一行字块“字底”的标准差：真字幕是一行排版，
    字底几乎齐平；白墙剥落、柜门边缘、反光碎片的底部参差不齐。
    ``dark_ratio`` 是白字外圈近黑像素占比：烧字带黑色描边，实景白物没有。
    """
    h, w = frame.shape[:2]
    y0, y1 = int(h * top_pct), int(h * bottom_pct)
    x0, x1 = int(w * 0.05), int(w * 0.95)
    roi = frame[y0:y1, x0:x1]
    if roi.size == 0:
        return None
    roi_w = roi.shape[1]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (0, 0, 205), (180, 50, 255))
    mask = cv2.dilate(mask, np.ones((3, 3), np.uint8), iterations=1)

    ring = cv2.dilate(mask, np.ones((9, 9), np.uint8), 1) - cv2.dilate(
        mask, np.ones((3, 3), np.uint8), 1)
    dark = cv2.inRange(hsv, (0, 0, 0), (180, 255, 90))
    ring_px = int((ring > 0).sum())
    dark_ratio = float(((ring > 0) & (dark > 0)).sum()) / max(1, ring_px)

    n, _labels, stats, _cent = cv2.connectedComponentsWithStats(mask, 8)
    kept = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if area < 18 or area > 4500:
            continue
        if bh < 7 or bh > 80:
            continue
        if bw < 3 or bw > 220:
            continue
        aspect = bw / float(max(1, bh))
        if aspect < 0.12 or aspect > 12.0:
            continue
        # v3.6.101：贴着 ROI 上边界被截断的大白块（货架、塑料盒、袋口）不是完整字形。
        # 它们的高度/字底天然对齐，曾把 E1U06 尾帧的透明盒判成一行字幕。
        if y <= 1 and bh >= 24:
            continue
        kept.append((x, y, bw, bh, int(area)))
    if not kept:
        return None

    # 字幕是一行字：字块中心落同一条基线。按“中心距 ≤ 字高 0.6”聚行，
    # 让句号/逗号（通常偏下、字高更小）能并入同一行；只数最大的一行。
    rows = []  # [{"cy": float, "tol": float, "items": [(x, y, bw, bh, area)]}]
    for x, y, bw, bh, area in kept:
        cy = y + bh / 2.0
        tol = max(10.0, bh * 0.6)
        for row in rows:
            if abs(cy - row["cy"]) <= max(tol, row["tol"]):
                row["items"].append((x, y, bw, bh, area))
                row["cy"] = (row["cy"] * (len(row["items"]) - 1) + cy) / len(row["items"])
                row["tol"] = max(row["tol"], tol)
                break
        else:
            rows.append({"cy": cy, "tol": tol, "items": [(x, y, bw, bh, area)]})
    best = max(rows, key=lambda r: len(r["items"]))["items"]

    # 字幕字高应当接近；只保留“字高一致”的子集，避免把大面积白色板材的
    # 边缘当成一行字。
    heights = sorted(item[3] for item in best)
    med = heights[len(heights) // 2]
    uniform = [item for item in best
               if 0.55 * med <= item[3] <= 1.6 * med and item[2] <= 2.8 * med]
    if not uniform:
        return None

    left = min(item[0] for item in uniform)
    right = max(item[0] + item[2] for item in uniform)
    center_off = abs((left + right) / 2.0 - roi_w / 2.0) / roi_w
    bottoms = [item[1] + item[3] for item in uniform]
    return {
        "pixels": sum(item[4] for item in uniform),
        "components": len(uniform),
        "baseline_std": round(float(np.std(bottoms)), 2),
        "centered": bool(center_off <= 0.28),
        "center_offset": round(center_off, 3),
        "dark_ratio": round(dark_ratio, 3),
        "median_height": int(med),
    }


def _subtitle_reason(ev, min_pixels, min_components, max_baseline_std, min_outline):
    """三条证据任意一条成立 → 返回命中原因；否则 None。"""
    if not ev or ev["pixels"] < min_pixels:
        return None
    if (ev["components"] >= min_components and ev["centered"]
            and ev["baseline_std"] <= max_baseline_std
            and ev["dark_ratio"] >= BASELINE_MIN_OUTLINE):
        return "baseline"
    if (ev["components"] >= max(LONG_ROW_COMPONENTS, min_components)
            and ev["dark_ratio"] >= min_outline):
        return "outline"
    return None


def audit_video(path, scan_fps=2.0, min_pixels=1500, min_components=3,
                max_baseline_std=8.0, min_outline=0.55):
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return {"status": "fail", "error": "cannot open"}
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    step = max(1, int(round(fps / max(0.1, scan_fps))))
    idx = 0
    sampled = 0
    max_pixels = 0
    max_components = 0
    suspicious = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx % step == 0:
            # 底部 50%（常见字幕位）+ 中部 25%–60%（防字幕被放到画面中间）。
            bands = (("bottom", 0.50, 1.0), ("middle", 0.25, 0.60))
            scores = []
            for name, a, b in bands:
                ev = _text_evidence(frame, a, b)
                if ev:
                    ev["band"] = name
                    scores.append(ev)
            if scores:
                # 像素与连通域必须来自同一帧、同一带。
                ev = max(scores, key=lambda s: s.get("pixels", 0))
                sampled += 1
                max_pixels = max(max_pixels, ev["pixels"])
                max_components = max(max_components, ev["components"])
                reason = _subtitle_reason(ev, min_pixels, min_components,
                                          max_baseline_std, min_outline)
                if reason:
                    suspicious.append({
                        "time": round(idx / fps, 2),
                        "band": ev["band"],
                        "reason": reason,
                        "pixels": ev["pixels"],
                        "components": ev["components"],
                        "baseline_std": ev["baseline_std"],
                        "dark_ratio": ev["dark_ratio"],
                        "centered": ev["centered"],
                    })
        idx += 1
    cap.release()
    status = "fail" if suspicious else "pass"
    return {
        "status": status,
        "sampled_frames": sampled,
        "max_text_pixels": max_pixels,
        "max_components": max_components,
        "min_pixels": min_pixels,
        "min_components": min_components,
        "max_baseline_std": max_baseline_std,
        "min_outline": min_outline,
        "suspicious_frames": suspicious[:20],
        "suspicious_count": len(suspicious),
    }


def main():
    ap = argparse.ArgumentParser(description="画面字幕硬闸门")
    ap.add_argument("--project", required=True, help="项目目录（含 project.json）")
    ap.add_argument("--scan-fps", type=float, default=2.0)
    ap.add_argument("--min-pixels", type=int, default=1500,
                    help="字状像素总量阈值，默认 1500")
    ap.add_argument("--min-components", type=int, default=3,
                    help="同一基线字块数量下限，默认 3（2–3 个字也能抓）")
    ap.add_argument("--max-baseline-std", type=float, default=8.0,
                    help="同一行字底高度标准差上限，默认 8px")
    ap.add_argument("--min-outline", type=float, default=0.55,
                    help="长字幕兜底用的黑描边占比下限，默认 0.55")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    pj = _load_project(args.project)
    videos = _videos(args.project, pj)
    items = {}
    for p in videos:
        name = os.path.splitext(os.path.basename(p))[0]
        items[name] = audit_video(p, args.scan_fps, args.min_pixels,
                                  args.min_components, args.max_baseline_std,
                                  args.min_outline)
    failed = [k for k, v in items.items() if v.get("status") == "fail"]
    payload = {
        "project": args.project,
        "generation_mode": pj.get("generation_mode"),
        "min_pixels": args.min_pixels,
        "min_components": args.min_components,
        "max_baseline_std": args.max_baseline_std,
        "min_outline": args.min_outline,
        "scan_fps": args.scan_fps,
        "items": items,
        "failed": failed,
    }
    out = args.out or os.path.join(args.project, "build", "video_subtitle_report.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("画面字幕硬闸门")
        print("=" * 64)
        for name, v in items.items():
            print("  %-10s %-4s max_px=%-6s max_comp=%-3s suspicious=%d"
                  % (name, v.get("status"), v.get("max_text_pixels"),
                     v.get("max_components"), v.get("suspicious_count", 0)))
        print("结果：%d FAIL" % len(failed))
        if failed:
            print("不得交付；必须改生成写法/重生成，不许用事后擦除当交付方案。")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
