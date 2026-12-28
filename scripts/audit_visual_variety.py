# -*- coding: utf-8 -*-
"""视觉多样性审计（硬闸门）：整集景别/运镜/色温是不是一条单调的直线。

查五件事：
  1. 景别分布：单一景别占比过高（>55% WARN，>70% FAIL）
  2. 连续重复：同景别连续 3 镜 WARN，连续 4 镜 FAIL
  3. 运镜分布：Static 占比 >80% WARN；≥15 镜至少 3 种运镜
  4. 景别覆盖：全片没有远景/中远景 WARN；特写占比 <20% 或 >75% WARN
  5. 色温曲线：同一场景内色温跨度 >2500K WARN，>4000K FAIL

用法：
  python audit_visual_variety.py --prompts build/prompts.json \
      --script-plan build/script_plan.json [--json]
退出码：有 FAIL → 1；只有 WARN → 0。
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter

K_RE = re.compile(r"(\d{3,5})\s*K")
CLOSE = {"Close-up", "Extreme Close-up", "Close Up", "Extreme Close Up"}
MEDIUM = {"Medium Close-up", "Medium Close Up", "Medium Shot"}
WIDE = {"Medium Long Shot", "Long Shot", "Full Shot", "Wide Shot", "Extreme Wide Shot"}


def category(shot_type: str) -> str:
    if shot_type in CLOSE:
        return "close"
    if shot_type in WIDE:
        return "wide"
    return "medium"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompts", required=True)
    ap.add_argument("--script-plan", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    prompts = json.load(open(args.prompts, encoding="utf-8"))
    plan = json.load(open(args.script_plan, encoding="utf-8"))
    if plan.get("video_units") or plan.get("units"):
        # reference_video 没有结构化 shot_type/camera_motion；这些值来自旧的
        # storyboard prompts，硬跑只会得到“10/10 medium + static”的假 FAIL。
        msg = ("N/A：reference_video 的景别/运镜写在 unit 正文里，"
               "没有结构化字段可机械统计；本审计不适用。")
        print(json.dumps({"status": "na", "message": msg}, ensure_ascii=False, indent=1)
              if args.json else msg)
        raise SystemExit(0)
    scenes = plan.get("scenes") or []
    fails, warns = [], []
    if not scenes:
        fails.append("script_plan 没有镜头")

    rows = []
    for s in scenes:
        sid = s.get("scene_id")
        p = prompts.get(sid) or {}
        comp = (p.get("image_prompt") or {}).get("composition") or {}
        shot_type = comp.get("shot_type") or "Unknown"
        motion = (p.get("video_prompt") or {}).get("camera_motion") or "Unknown"
        lighting = comp.get("lighting") or ""
        km = K_RE.search(lighting)
        rows.append({
            "shot_id": sid,
            "duration": float(s.get("duration_seconds") or 0),
            "segment_break": bool(s.get("segment_break")),
            "type": shot_type,
            "cat": category(shot_type),
            "motion": motion,
            "kelvin": int(km.group(1)) if km else None,
        })

    if rows:
        total = len(rows)
        # 1) 景别分布
        types = Counter(r["type"] for r in rows)
        cats = Counter(r["cat"] for r in rows)
        for name, n in types.items():
            ratio = n / total
            if ratio > 0.7:
                fails.append("景别「%s」占 %.0f%%（%d/%d），整集太单调" % (name, ratio * 100, n, total))
            elif ratio > 0.55:
                warns.append("景别「%s」占 %.0f%%，考虑插入别的景别" % (name, ratio * 100))
        close_ratio = cats.get("close", 0) / total
        if close_ratio > 0.75:
            warns.append("特写占 %.0f%%，观众会失去空间感" % (close_ratio * 100))
        elif close_ratio < 0.2:
            warns.append("特写只占 %.0f%%，情绪落点可能不够近" % (close_ratio * 100))
        if cats.get("wide", 0) == 0 and sum(r["duration"] for r in rows) > 30:
            warns.append("全片没有中远景/远景，缺少建立空间关系的镜头")

        # 2) 连续同景别
        run, run_type = 1, rows[0]["type"]
        for i in range(1, total):
            if rows[i]["type"] == run_type:
                run += 1
                if run == 4:
                    fails.append("%s 起连续 %d 镜都是「%s」" % (rows[i - 3]["shot_id"], run, run_type))
                elif run == 3:
                    warns.append("%s 起连续 3 镜都是「%s」" % (rows[i - 2]["shot_id"], run_type))
            else:
                run, run_type = 1, rows[i]["type"]

        # 3) 运镜分布
        motions = Counter(r["motion"] for r in rows)
        static_ratio = motions.get("Static", 0) / total
        if static_ratio > 0.8:
            warns.append("固定镜头占 %.0f%%，几乎没有运动" % (static_ratio * 100))
        if total >= 15 and len(motions) < 3:
            warns.append("全片只有 %d 种运镜，建议加入推/跟/摇" % len(motions))

        # 4) 色温曲线（按 segment_break 分场）
        scene_no, cur = 0, []
        for r in rows:
            if r["segment_break"] and cur:
                scene_no += 1
                _check_k(scene_no, cur, fails, warns)
                cur = []
            cur.append(r)
        if cur:
            scene_no += 1
            _check_k(scene_no, cur, fails, warns)

    payload = {
        "shots": len(rows),
        "shot_types": dict(Counter(r["type"] for r in rows)),
        "categories": dict(Counter(r["cat"] for r in rows)),
        "motions": dict(Counter(r["motion"] for r in rows)),
        "fails": fails,
        "warns": warns,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 68)
        print("视觉多样性审计")
        print("=" * 68)
        print("镜头 %d" % len(rows))
        print("景别：", " ｜ ".join("%s×%d" % (k, v) for k, v in payload["shot_types"].items()))
        print("运镜：", " ｜ ".join("%s×%d" % (k, v) for k, v in payload["motions"].items()))
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 68)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))
    raise SystemExit(1 if fails else 0)


def _check_k(scene_no, rows, fails, warns):
    ks = [r["kelvin"] for r in rows if r["kelvin"]]
    if len(ks) < 2:
        return
    span = max(ks) - min(ks)
    if span > 4000:
        fails.append("第 %d 场色温跨度 %dK（%d–%dK），光会像换了个地方"
                     % (scene_no, span, min(ks), max(ks)))
    elif span > 2500:
        warns.append("第 %d 场色温跨度 %dK（%d–%dK），确认是有意的光比"
                     % (scene_no, span, min(ks), max(ks)))


if __name__ == "__main__":
    main()
