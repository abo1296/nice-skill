# -*- coding: utf-8 -*-
"""reference_video 台词忠实审计（v3.6.79）。

storyboard 的 audit_fidelity 按 scenes 对账，reference_video 只有 video_units。
这里按 unit 的 source_text 与正文台词对账：
  - source_text 必须是源文的逐字子串（允许首尾截取）
  - @[角色]{台词} 必须按顺序出现在 source_text 里
  - 正文台词不得多出 source_text 之外的句子
用法：
  python audit_reference_fidelity.py --project <项目目录> [--source <源文>] [--json]
退出码：有 FAIL → 1；非 reference_video → 0（N/A）。
"""
from __future__ import annotations

import argparse
import json
import os
import re

DIALOGUE_RE = re.compile(r"@\[([^\]]+)\]\{([^}]*)\}")


def _load(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def _norm(text):
    return re.sub(r"\s+", "", str(text or ""))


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
    ap = argparse.ArgumentParser(description="reference_video 台词忠实审计")
    ap.add_argument("--project", required=True)
    ap.add_argument("--source", default=None)
    ap.add_argument("--script-plan", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    project_json = _load(os.path.join(args.project, "project.json"))
    if project_json.get("generation_mode") != "reference_video":
        print("N/A：不是 reference_video 项目")
        return 0

    source_path = args.source or os.path.join(args.project, "source", "episode_1.txt")
    with open(source_path, encoding="utf-8-sig") as fh:
        source = fh.read()
    source_norm = _norm(source)

    units = _units(args.project, args.script_plan)
    fails, warns, items = [], [], []
    for idx, unit in enumerate(units, 1):
        uid = unit.get("unit_id") or "E1U%02d" % idx
        text = str(unit.get("text") or "")
        st = str(unit.get("source_text") or "")
        rec = {"unit_id": uid, "fails": [], "warns": []}

        if not st.strip():
            rec["warns"].append("source_text 为空，无法逐字对账")
        elif _norm(st) not in source_norm:
            rec["fails"].append("source_text 不是源文逐字子串")

        structured = unit.get("dialogue") or []
        dialogue = ([(str(d.get("speaker") or ""), str(d.get("line") or ""))
                     for d in structured if isinstance(d, dict)]
                    if structured else DIALOGUE_RE.findall(text))
        pos = 0
        for speaker, line in dialogue:
            needle = _norm(line)
            hay = _norm(st)
            found = hay.find(needle, pos)
            if found < 0:
                rec["fails"].append("台词未按顺序出现在 source_text：%s「%s」" % (speaker, line))
            else:
                pos = found + len(needle)
        if not dialogue:
            rec["warns"].append("unit 无 @[角色]{台词}（纯画面或画外音）")

        if rec["fails"]:
            fails.extend("%s：%s" % (uid, x) for x in rec["fails"])
        if rec["warns"]:
            warns.extend("%s：%s" % (uid, x) for x in rec["warns"])
        items.append(rec)

    payload = {
        "project": args.project,
        "source": source_path,
        "units": len(units),
        "fails": fails,
        "warns": warns,
        "items": items,
    }
    out = args.out or os.path.join(args.project, "build", "reference_fidelity_report.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("reference_video 台词忠实审计")
        print("=" * 64)
        for r in items:
            print("  %-8s %-4s" % (r["unit_id"], "FAIL" if r["fails"] else "PASS"))
            for x in r["fails"]:
                print("      ❌", x)
            for x in r["warns"]:
                print("      ⚠️", x)
        print("结果：%d unit，%d FAIL，%d WARN" % (len(items), len(fails), len(warns)))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
