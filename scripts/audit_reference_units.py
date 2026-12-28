# -*- coding: utf-8 -*-
"""reference_video 单元预检（v3.6.79）。

在花 80 分钟/条的本地生成之前，拦住会直接让 unit 失败的硬问题：
  - 同一 unit 混角色台词 + 画外音（character_and_narrator_mixed）
  - 说话人未登记为角色资产（unregistered_speaker）
  - 视觉参考图 > 5（本地模型静默丢参考）
  - 引用了未登记的资产
  - unit 时长不在 4–15 秒
用法：
  python audit_reference_units.py --project <项目目录>
  python audit_reference_units.py --project <项目目录> --script-plan <json> --json
退出码：有 FAIL → 1；非 reference_video 项目 → 0（N/A）。
"""
from __future__ import annotations

import argparse
import json
import os
import re

DIALOGUE_RE = re.compile(r"@\[([^\]]+)\]\{([^}]*)\}")
BARE_VOICE_RE = re.compile(r"(?<!\])\{([^}]*)\}")
ANCHOR_RE = re.compile(r"@\[([^\]]+)\]")


def _load(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def _units(project, script_plan=None):
    if script_plan:
        data = _load(script_plan)
        return data.get("units") or data.get("video_units") or []
    plan = os.path.join(project, "drafts", "episode_1", "script_plan_reference_units.json")
    if os.path.isfile(plan):
        return _load(plan).get("units") or []
    script = os.path.join(project, "scripts", "episode_1.json")
    if os.path.isfile(script):
        return _load(script).get("video_units") or []
    return []


def main():
    ap = argparse.ArgumentParser(description="reference_video 单元预检")
    ap.add_argument("--project", required=True)
    ap.add_argument("--script-plan", default=None)
    ap.add_argument("--max-refs", type=int, default=5)
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    project_json = _load(os.path.join(args.project, "project.json"))
    if project_json.get("generation_mode") != "reference_video":
        print("N/A：不是 reference_video 项目")
        return 0

    chars = set((project_json.get("characters") or {}).keys())
    scenes = set((project_json.get("scenes") or {}).keys())
    props = set((project_json.get("props") or {}).keys())
    known = chars | scenes | props

    units = _units(args.project, args.script_plan)
    fails, warns, items = [], [], []
    total = 0.0
    for idx, unit in enumerate(units, 1):
        uid = unit.get("unit_id") or "E1U%02d" % idx
        text = str(unit.get("text") or "")
        dur = float(unit.get("duration_seconds") or 0)
        total += dur
        rec = {"unit_id": uid, "duration_seconds": dur, "fails": [], "warns": []}

        if not text.strip():
            rec["fails"].append("unit text 为空")
        if dur < 4 or dur > 15:
            rec["fails"].append("时长 %.1fs 不在 4–15 秒" % dur)

        # 纯散文对白（H3 本地路径）用结构化 dialogue 记账；旧记号脚本仍走正则。
        structured = unit.get("dialogue") or []
        dialogue = ([(str(d.get("speaker") or ""), str(d.get("line") or ""))
                     for d in structured if isinstance(d, dict)]
                    if structured else DIALOGUE_RE.findall(text))
        bare = BARE_VOICE_RE.findall(text)
        if dialogue and bare:
            rec["fails"].append("同一 unit 混角色台词和画外音（character_and_narrator_mixed）")
        elif not dialogue and not bare:
            rec["warns"].append("unit 无台词/画外音")

        for speaker, _line in dialogue:
            if speaker not in chars:
                rec["fails"].append("说话人未登记为角色：%s" % speaker)

        visual_text = DIALOGUE_RE.sub("", text)
        refs = []
        for name in ANCHOR_RE.findall(visual_text):
            if name not in refs:
                refs.append(name)
        rec["visual_refs"] = refs
        if len(refs) > args.max_refs:
            rec["fails"].append("视觉参考图 %d 张 > 上限 %d：%s"
                                % (len(refs), args.max_refs, "、".join(refs)))
        for name in refs:
            if name not in known:
                rec["fails"].append("引用未登记资产：%s" % name)

        rec["fails"] and fails.extend("%s：%s" % (uid, x) for x in rec["fails"])
        rec["warns"] and warns.extend("%s：%s" % (uid, x) for x in rec["warns"])
        items.append(rec)

    target = project_json.get("episode_target_duration")
    if target and abs(total - float(target)) > 2:
        warns.append("总时长 %.1fs 与目标 %ss 相差 >2s" % (total, target))

    payload = {
        "project": args.project,
        "generation_mode": "reference_video",
        "units": len(units),
        "total_duration_seconds": round(total, 2),
        "fails": fails,
        "warns": warns,
        "items": items,
    }
    out = args.out or os.path.join(args.project, "build", "reference_units_report.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("reference_video 单元预检")
        print("=" * 64)
        for r in items:
            print("  %-8s %-4s %.0fs refs=%d" % (
                r["unit_id"], "FAIL" if r["fails"] else "PASS",
                r["duration_seconds"], len(r.get("visual_refs") or [])))
            for x in r["fails"]:
                print("      ❌", x)
            for x in r["warns"]:
                print("      ⚠️", x)
        print("结果：%d unit，%d FAIL，%d WARN，总时长 %.1fs"
              % (len(items), len(fails), len(warns), total))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
