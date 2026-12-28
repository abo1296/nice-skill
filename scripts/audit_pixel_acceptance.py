# -*- coding: utf-8 -*-
"""像素层验收闸门（v3.6.47）。

知识层闸门只能查提示词/参考；v4 的 E1S15/16/17 错人、E1S18/19 烧字都是
「画面实物」问题。本脚本做三件事：

  1. 机械扫描：文件存在、分辨率/画幅、亮度、底部文字样纹理、视频原生音轨；
  2. 生成联络表 + 每镜参考图对照，供人/Agent 做身份与道具核对；
  3. 强制 review 记录：`build/pixel_review_<stage>.json` 每个条目必须
     `pass|fail|waived`；缺条目、fail、waived 无理由、或仍是 review_required
     → exit 1，不许进下一步。

用法：
  python audit_pixel_acceptance.py --project reborn-revenge-v4 --stage storyboard
  python audit_pixel_acceptance.py --project reborn-revenge-v4 --stage video
  # 第一次会生成 review 模板并 exit 1；审完后重跑才会 exit 0。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

DEFAULT_ROOT = os.environ.get("ARCREEL_PROJECTS_ROOT", os.path.join(os.path.expanduser("~"), "ArcReel", "deploy", "projects", "projects"))
STAGES = ("asset", "storyboard", "video")
SHEET_FIELDS = {"characters": "character_sheet", "scenes": "scene_sheet", "props": "prop_sheet"}


def _load(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def _font(size=14):
    for p in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf",
              r"C:\Windows\Fonts\arial.ttf"):
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _imread(path):
    """cv2.imread 在 Windows 下不认中文路径，走 fromfile/imdecode。"""
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
    except OSError:
        return None
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def _text_like(path, bottom_only=True):
    """白色文字样连通域。bottom_only=True 只看底部 45%，否则扫全画面。"""
    img = _imread(path)
    if img is None:
        return 0, 0.0
    h, w = img.shape[:2]
    crop = img[int(h * 0.55):h, :] if bottom_only else img
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    _, th = cv2.threshold(gray, 190, 255, cv2.THRESH_BINARY)
    th = cv2.morphologyEx(th, cv2.MORPH_CLOSE,
                          cv2.getStructuringElement(cv2.MORPH_RECT, (5, 1)))
    contours, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    count = 0
    area = 0
    for c in contours:
        x, y, ww, hh = cv2.boundingRect(c)
        if 8 <= hh <= 60 and 5 <= ww <= 220 and 0.2 <= ww / max(hh, 1) <= 8:
            count += 1
            area += ww * hh
    total = crop.shape[0] * crop.shape[1]
    return count, (area / total if total else 0.0)


def _luma(path):
    img = _imread(path)
    if img is None:
        return None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return float(gray.mean())


def _video_probe(path):
    cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration",
           "-show_entries", "stream=codec_type,width,height", "-of", "json", str(path)]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
        d = json.loads(p.stdout or "{}")
    except Exception:
        return {}
    streams = d.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    try:
        dur = float((d.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        dur = 0.0
    return {"duration": dur, "width": video.get("width"), "height": video.get("height"),
            "has_audio": has_audio}


def _mean_volume(path):
    cmd = ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
        m = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", p.stderr or "")
        return float(m.group(1)) if m else None
    except Exception:
        return None


def _sample_frames(path, out_dir, unit, duration, scan_fps=0.0):
    os.makedirs(out_dir, exist_ok=True)
    frames = []
    if duration <= 0:
        return frames
    if scan_fps and scan_fps > 0:
        # 全帧扫描：高风险镜（手机/屏幕/证件/牌匾）用 2fps，最多 300 帧
        pattern = os.path.join(out_dir, "%s_scan_%%04d.jpg" % unit)
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(path),
               "-vf", "fps=%s" % scan_fps, "-q:v", "2", pattern]
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            frames = sorted(glob.glob(os.path.join(out_dir, "%s_scan_*.jpg" % unit)))[:300]
        except Exception:
            frames = []
        return frames
    for i, frac in enumerate((0.1, 0.3, 0.5, 0.7, 0.9), 1):
        out = os.path.join(out_dir, "%s_f%d.jpg" % (unit, i))
        cmd = ["ffmpeg", "-y", "-v", "error", "-ss", "%.3f" % (duration * frac),
               "-i", str(path), "-frames:v", "1", "-q:v", "2", out]
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if os.path.isfile(out) and os.path.getsize(out) > 0:
                frames.append(out)
        except Exception:
            pass
    return frames


def _contact_sheet(items, out_path, thumb=(200, 340), cols=4, labels=True):
    """items: [(label, image_path)]；生成联络表。"""
    if not items:
        return None
    f = _font(14)
    rows = (len(items) + cols - 1) // cols
    tw, th = thumb
    sheet = Image.new("RGB", (cols * tw, rows * th), "white")
    d = ImageDraw.Draw(sheet)
    for i, (label, path) in enumerate(items):
        try:
            im = Image.open(path).convert("RGB")
            im.thumbnail((tw - 6, th - 24))
        except Exception:
            continue
        x = (i % cols) * tw
        y = (i // cols) * th
        sheet.paste(im, (x + (tw - im.width) // 2, y + 22))
        if labels:
            d.text((x + 4, y + 4), str(label)[:28], fill="black", font=f)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    sheet.save(out_path, quality=90)
    return out_path


def _ref_bundle(project_dir, scene, out_path):
    """把该镜的角色/场景/道具资产图拼成一排，供身份核对。"""
    names = []
    for key in ("characters_in_scene", "characters_in_segment", "scenes", "props"):
        v = scene.get(key)
        if isinstance(v, list):
            names.extend(str(x) for x in v)
    seen, paths = set(), []
    for n in names:
        if n in seen:
            continue
        seen.add(n)
        for table, field in SHEET_FIELDS.items():
            for path in (project_dir / table).glob(n + ".png"):
                paths.append((n, str(path)))
                break
    if not paths:
        return None
    return _contact_sheet(paths, out_path, thumb=(160, 220), cols=min(4, len(paths)))


def _collect_assets(project_dir, project):
    items = []
    for table, field in SHEET_FIELDS.items():
        for name, entry in (project.get(table) or {}).items():
            rel = (entry or {}).get(field)
            items.append((table[:-1], name, str(project_dir / rel) if rel else None, None))
    return items


def _collect_storyboards(project_dir, script):
    items = []
    for sc in (script.get("scenes") or []):
        sid = sc.get("scene_id") or sc.get("shot_id")
        rel = (sc.get("generated_assets") or {}).get("storyboard_image")
        items.append(("storyboard", sid, str(project_dir / rel) if rel else None, sc))
    return items


def _collect_videos(project_dir, script, project=None):
    if (project or {}).get("generation_mode") == "reference_video":
        items = []
        for unit in (script.get("video_units") or []):
            uid = unit.get("unit_id")
            path = project_dir / "reference_videos" / (str(uid) + ".mp4")
            items.append(("video", uid, str(path), unit))
        return items
    items = []
    for sc in (script.get("scenes") or []):
        sid = sc.get("scene_id") or sc.get("shot_id")
        rel = (sc.get("generated_assets") or {}).get("video_clip")
        items.append(("video", sid, str(project_dir / rel) if rel else None, sc))
    return items


def audit(project, stage, project_root, script_name, out_dir, scan_fps=0.0):
    project_dir = Path(project_root) / project
    out_dir = Path(out_dir)
    if not out_dir.is_absolute():
        out_dir = project_dir / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    project_json = _load(project_dir / "project.json")
    script = _load(project_dir / "scripts" / script_name)
    if stage == "asset":
        items = _collect_assets(project_dir, project_json)
        aspect = project_json.get("aspect_ratio")
    elif stage == "storyboard":
        items = _collect_storyboards(project_dir, script)
        aspect = project_json.get("aspect_ratio")
    else:
        items = _collect_videos(project_dir, script, project_json)
        aspect = project_json.get("aspect_ratio")

    findings = {}
    sheet_items = []
    for kind, unit, path, sc in items:
        rec = {"kind": kind, "unit": unit, "path": path, "findings": []}
        if not path or not os.path.isfile(path):
            rec["findings"].append({"code": "missing", "detail": path or "未登记路径"})
            findings[unit] = rec
            continue
        if stage in ("asset", "storyboard"):
            try:
                im = Image.open(path)
                rec["width"], rec["height"] = im.size
            except Exception as exc:
                rec["findings"].append({"code": "unreadable", "detail": str(exc)})
            if rec.get("width") and rec.get("height") and aspect:
                # 9:16 / 16:9 等粗检
                want = {"9:16": 9 / 16, "16:9": 16 / 9, "21:9": 21 / 9,
                        "4:3": 4 / 3, "1:1": 1.0}.get(aspect)
                # ArcReel 的 16:9 实际输出是 1280x704（比例 1.818），与标准 16:9
                # （1.778）差 0.04；容差放到 0.06，避免把合法输出误判成画幅不符。
                if want and abs((rec["width"] / rec["height"]) - want) > 0.06:
                    rec["findings"].append({"code": "aspect_mismatch",
                                            "detail": "%sx%s vs %s" % (rec["width"], rec["height"], aspect)})
            luma = _luma(path)
            rec["luma"] = round(luma, 1) if luma is not None else None
            if luma is not None and luma < 25:
                rec["findings"].append({"code": "underexposed", "detail": "YAVG=%.1f" % luma})
            if stage == "storyboard":
                count, ratio = _text_like(path)
                rec["text_like"] = {"count": count, "area_ratio": round(ratio, 5)}
                if count >= 10 and ratio > 0.004:
                    rec["findings"].append({"code": "text_like",
                                            "detail": "底部疑似文字 count=%d ratio=%.4f" % (count, ratio)})
                else:
                    c2, r2 = _text_like(path, bottom_only=False)
                    if c2 >= 12 and r2 > 0.003:
                        rec["findings"].append({"code": "text_like_anywhere",
                                                "detail": "全画面疑似文字 count=%d ratio=%.4f" % (c2, r2)})
            sheet_items.append((unit, path))
            if stage == "storyboard" and sc is not None:
                _ref_bundle(project_dir, sc, str(out_dir / "storyboard" / ("%s_refs.jpg" % unit)))
        else:
            probe = _video_probe(path)
            rec.update(probe)
            if not probe:
                rec["findings"].append({"code": "probe_failed", "detail": "ffprobe 失败"})
            elif probe.get("duration", 0) <= 0:
                rec["findings"].append({"code": "no_duration", "detail": "时长不可读"})
            if probe.get("has_audio"):
                vol = _mean_volume(path)
                rec["mean_volume_db"] = vol
                if vol is not None and vol > -60:
                    rec["findings"].append({"code": "native_audio_non_silent",
                                            "detail": "原生音轨 mean_volume=%.1f dB" % vol})
                else:
                    rec["findings"].append({"code": "native_audio",
                                            "detail": "有原生音轨（可能静音）"})
            frames = _sample_frames(path, str(out_dir / "video" / unit), unit,
                                    probe.get("duration", 0), scan_fps=scan_fps)
            rec["frames"] = frames
            ls = [x for x in (_luma(f) for f in frames) if x is not None]
            if ls:
                rec["luma"] = round(sum(ls) / len(ls), 1)
                if min(ls) < 25:
                    rec["findings"].append({"code": "underexposed_frame",
                                            "detail": "最低帧 YAVG=%.1f" % min(ls)})
            bottom_hit = False
            for f in frames:
                c, r = _text_like(f)
                if c >= 10 and r > 0.004:
                    rec["findings"].append({"code": "text_like_frame",
                                            "detail": "帧 %s 底部疑似文字 count=%d ratio=%.4f"
                                                      % (os.path.basename(f), c, r)})
                    bottom_hit = True
                    break
            if not bottom_hit:
                # 底部没抓到，再扫全部已抽帧的全画面，防烧字在中间/顶部
                for f in frames:
                    c2, r2 = _text_like(f, bottom_only=False)
                    if c2 >= 12 and r2 > 0.003:
                        rec["findings"].append({"code": "text_like_anywhere",
                                                "detail": "帧 %s 全画面疑似文字 count=%d ratio=%.4f"
                                                          % (os.path.basename(f), c2, r2)})
                        break
            if frames:
                _contact_sheet([(unit + " " + os.path.basename(f), f) for f in frames],
                               str(out_dir / "video" / ("%s_frames.jpg" % unit)),
                               thumb=(160, 280), cols=min(len(frames), 6))
                sheet_items.append((unit, frames[0]))
        findings[unit] = rec

    contact = _contact_sheet(sheet_items, str(out_dir / ("%s_contact.jpg" % stage)),
                             thumb=(200, 340) if stage != "video" else (160, 280))
    report = {"project": project, "stage": stage, "aspect_ratio": aspect,
              "items": findings, "contact_sheet": contact}

    review_path = out_dir / ("pixel_review_%s.json" % stage)
    if not review_path.is_file():
        template = {"stage": stage, "reviewer": "", "items": {}}
        for unit, rec in findings.items():
            notes = "；".join(f["detail"] for f in rec["findings"]) or "人工核对角色/道具/构图"
            template["items"][unit] = {"status": "review_required", "note": notes,
                                       "evidence": rec.get("path")}
        review_path.write_text(json.dumps(template, ensure_ascii=False, indent=1), encoding="utf-8")
        report["review_status"] = "template_written"
        report["review_path"] = str(review_path)
        print("=" * 68)
        print("像素层验收｜%s｜%s" % (project, stage))
        print("=" * 68)
        print("联络表：%s" % contact)
        print("已写 review 模板：%s" % review_path)
        print("逐条看过联络表/参考对照后，把 status 改成 pass / fail / waived（waived 必须写 note）。")
        print("未审完 → 不许进下一步。")
        for unit, rec in findings.items():
            if rec["findings"]:
                print("  %-7s %s" % (unit, "；".join(f["detail"] for f in rec["findings"])[:150]))
        print("结果：1 项 FAIL（review 未完成）")
        return 1, report

    review = _load(review_path)
    fails, pending = [], []
    for unit, rec in findings.items():
        item = (review.get("items") or {}).get(unit)
        if rec.get("kind") and any(f["code"] == "missing" for f in rec["findings"]):
            fails.append("%s 文件缺失" % unit)
            continue
        if not item:
            fails.append("%s 未在 review 中" % unit)
            continue
        status = item.get("status")
        if status == "fail":
            fails.append("%s review=fail" % unit)
        elif status == "waived":
            if not (item.get("note") or "").strip():
                fails.append("%s waived 但没有写理由" % unit)
        elif status != "pass":
            pending.append(unit)
    report["review_status"] = "pass" if not fails and not pending else "not_ready"
    report["review_path"] = str(review_path)
    report["fails"] = fails
    report["pending"] = pending
    print("=" * 68)
    print("像素层验收｜%s｜%s" % (project, stage))
    print("=" * 68)
    print("联络表：%s" % contact)
    print("review：%s" % review_path)
    for unit, rec in findings.items():
        if rec["findings"]:
            print("  %-7s %s" % (unit, "；".join(f["detail"] for f in rec["findings"])[:150]))
    if fails:
        print("  ❌ " + "；".join(fails))
    if pending:
        print("  ⏳ 未审：%s" % ", ".join(pending))
    print("结果：%d 项 FAIL，%d 项未审" % (len(fails), len(pending)))
    return (1 if fails or pending else 0), report


def main():
    ap = argparse.ArgumentParser(description="像素层验收闸门")
    ap.add_argument("--project", required=True)
    ap.add_argument("--stage", required=True, choices=STAGES)
    ap.add_argument("--project-root", default=DEFAULT_ROOT)
    ap.add_argument("--script", default="episode_1.json")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--scan-fps", type=float, default=0.0,
                    help="视频全帧扫描（如 2 表示 2fps；0=只抽 5 帧）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    out_dir = args.out_dir or os.path.join("build", "pixel_review")
    code, report = audit(args.project, args.stage, args.project_root, args.script,
                         out_dir, scan_fps=args.scan_fps)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
