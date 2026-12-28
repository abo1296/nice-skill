# -*- coding: utf-8 -*-
"""画面人数闸门（v3.6.97）。

解决的问题：改写提示词后声音对了，但模型把同一角色复制成两个人
（实测 E1U03：前景一个房东，背景又站一个房东）。

规则：每个 unit 的出场人物数 = 参考清单里的角色数（scene/prop 不算）。
逐帧检测人脸数；任意采样帧的人脸数 > 出场人物数 → FAIL（多出的人只能
是复制人或路人）。

⚠️ 尽力而为：侧脸、背身、太小的脸可能漏检（实测 E1U03 背景复制人没被
YuNet 抓到）。本闸门通过 ≠ 没复制人；**必须同时看该 unit 的联络表人工数一遍**。

用法：
  python audit_character_count.py --project <项目目录>
  python audit_character_count.py --project <项目目录> --units E1U03
  python audit_character_count.py --video <mp4> --expected 2   # 单文件自测
退出码：有 FAIL → 1。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_asset_review import load_face_detector  # noqa: E402


def _load(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def _units(project, plan_path=None):
    candidates = []
    if plan_path:
        candidates.append(plan_path)
    candidates += [
        os.path.join(project, "build", "reference_units_audit.json"),
        os.path.join(project, "drafts", "episode_1", "script_plan_reference_units.json"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            data = _load(path)
            units = data.get("units")
            if units:
                return units, path
    script = os.path.join(project, "scripts", "episode_1.json")
    if os.path.isfile(script):
        data = _load(script)
        units = data.get("video_units") or data.get("units")
        if units:
            return units, script
    return [], None


def _expected_people(unit, character_names):
    if unit.get("expected_people") is not None:
        return int(unit["expected_people"])
    refs = unit.get("visual_refs") or []
    if refs:
        return sum(1 for name in refs if name in character_names)
    text = str(unit.get("text") or "")
    found = set()
    for name in character_names:
        if ("@[%s]" % name) in text or ("<%s>" % name) in text:
            found.add(name)
    return len(found)


def _count_faces(detector, video, scan_fps, expected):
    cap = cv2.VideoCapture(video)
    if not cap.isOpened():
        return None
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    step = max(1, int(round(fps / max(0.1, scan_fps))))
    idx = 0
    sampled = 0
    max_faces = 0
    over = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx % step == 0:
            h, w = frame.shape[:2]
            detector.setInputSize((w, h))
            _ret, faces = detector.detect(frame)
            n = 0 if faces is None else len(faces)
            sampled += 1
            max_faces = max(max_faces, n)
            if n > expected:
                over.append({"time": round(idx / fps, 2), "faces": n})
        idx += 1
    cap.release()
    return {"sampled_frames": sampled, "max_faces": max_faces,
            "expected_people": expected, "over_frames": over[:20],
            "over_count": len(over)}


def main():
    ap = argparse.ArgumentParser(description="画面人数闸门")
    ap.add_argument("--project", default=None, help="项目目录（含 project.json）")
    ap.add_argument("--script-plan", default=None)
    ap.add_argument("--units", default=None, help="只查这些 unit，逗号分隔")
    ap.add_argument("--scan-fps", type=float, default=2.0)
    ap.add_argument("--video", default=None, help="单文件自测")
    ap.add_argument("--expected", type=int, default=None, help="单文件自测的预期人数")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    detector, reason = load_face_detector()
    if detector is None:
        print("N/A：人脸检测不可用（%s）" % reason)
        return 0

    items, fails, warns = [], [], []
    if args.video:
        if args.expected is None:
            raise SystemExit("--video 模式必须给 --expected")
        rec = {"unit_id": os.path.basename(args.video), "video": args.video,
               "fails": [], "warns": []}
        stat = _count_faces(detector, args.video, args.scan_fps, args.expected)
        if stat is None:
            rec["fails"].append("无法打开视频")
        else:
            rec.update(stat)
            if stat["over_count"]:
                rec["fails"].append(
                    "画面人数超过预期：最多 %d 人 > %d 人（%d 帧）"
                    % (stat["max_faces"], args.expected, stat["over_count"]))
        if rec["fails"]:
            fails.extend("%s：%s" % (rec["unit_id"], x) for x in rec["fails"])
        items.append(rec)
    elif args.project:
        pj = _load(os.path.join(args.project, "project.json"))
        character_names = set((pj.get("characters") or {}).keys())
        units, plan_path = _units(args.project, args.script_plan)
        if args.units:
            wanted = {x.strip() for x in args.units.split(",") if x.strip()}
            units = [u for u in units if str(u.get("unit_id")) in wanted]
        for unit in units:
            uid = unit.get("unit_id") or "?"
            video = os.path.join(args.project, "reference_videos", uid + ".mp4")
            rec = {"unit_id": uid, "video": video, "fails": [], "warns": []}
            expected = _expected_people(unit, character_names)
            rec["expected_people"] = expected
            if expected <= 0:
                rec["warns"].append("没有识别到出场角色，跳过")
            elif not os.path.isfile(video):
                rec["fails"].append("缺成片")
            else:
                stat = _count_faces(detector, video, args.scan_fps, expected)
                if stat is None:
                    rec["fails"].append("无法打开视频")
                else:
                    rec.update(stat)
                    if stat["over_count"]:
                        rec["fails"].append(
                            "画面人数超过预期：最多 %d 人 > %d 人（%d 帧）"
                            % (stat["max_faces"], expected, stat["over_count"]))
            if rec["fails"]:
                fails.extend("%s：%s" % (uid, x) for x in rec["fails"])
            if rec["warns"]:
                warns.extend("%s：%s" % (uid, x) for x in rec["warns"])
            items.append(rec)
    else:
        raise SystemExit("要么给 --project，要么给 --video + --expected")

    payload = {"project": args.project, "scan_fps": args.scan_fps,
               "fails": fails, "warns": warns, "items": items}
    out = args.out or (os.path.join(args.project, "build", "character_count_report.json")
                       if args.project else None)
    if out:
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("画面人数闸门")
        print("=" * 64)
        for r in items:
            print("  %-10s %-4s expected=%s max_faces=%s over=%s"
                  % (r.get("unit_id"), "FAIL" if r.get("fails") else "PASS",
                     r.get("expected_people", "-"), r.get("max_faces", "-"),
                     r.get("over_count", "-")))
            for x in r.get("fails", []):
                print("      ❌", x)
            for x in r.get("warns", []):
                print("      ⚠️", x)
        print("结果：%d 项，%d FAIL，%d WARN" % (len(items), len(fails), len(warns)))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
