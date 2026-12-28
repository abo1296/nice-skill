# -*- coding: utf-8 -*-
"""reference_video 成片容量审计（v3.6.79）。

storyboard 的 audit_episode_cut 按 scenes/信息点算；reference_video 只有 video_units。
这里查：
  - unit_id 是否 E1U01… 连续有序
  - 总时长 vs episode_target_duration
  - 每个 unit 的台词量是否装得进该 unit（按字/秒估算）
用法：
  python audit_reference_cut.py --project <项目目录> [--rate 4.0] [--json]
退出码：有 FAIL → 1；非 reference_video → 0（N/A）。
"""
from __future__ import annotations

import argparse
import json
import os
import re

DIALOGUE_RE = re.compile(r"@\[([^\]]+)\]\{([^}]*)\}")
BARE_VOICE_RE = re.compile(r"(?<!\])\{([^}]*)\}")
PUNCT = set("，。！？；：、…—,.!?;:")
UNIT_ID_RE = re.compile(r"^E(\d+)U(\d+)$")


def _parse_unit_id(value):
    """E1U1 与 E1U01 都解析成 (1, 1)；格式不对返回 None。"""
    match = UNIT_ID_RE.match(str(value or "").strip())
    return (int(match.group(1)), int(match.group(2))) if match else None


def _check_ids(raw_ids):
    """编号连续性与零填充检查。E1U1 与 E1U01 视为同一编号。"""
    fails, warns = [], []
    if not raw_ids:
        return fails, warns
    parsed = [_parse_unit_id(x) for x in raw_ids]
    bad = [raw_ids[i] for i, item in enumerate(parsed) if item is None]
    if bad:
        fails.append("unit_id 格式不合法（应为 E<集>U<号>）：%s" % "、".join(bad))
        return fails, warns
    episode = parsed[0][0]
    expected = [(episode, index) for index in range(1, len(raw_ids) + 1)]
    if parsed != expected:
        fails.append("unit 顺序/编号不连续：%s" % "、".join(raw_ids))
        return fails, warns
    canonical = ["E%dU%02d" % item for item in parsed]
    if raw_ids != canonical:
        warns.append("unit_id 未零填充（%s）；建议写成 %s"
                     % ("、".join(raw_ids), "、".join(canonical)))
    return fails, warns


def _check_duration(raw):
    """正式脚本的 duration_seconds 必须是整数；整数值的浮点只 WARN。"""
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, int):
        return None
    if isinstance(raw, float):
        if raw.is_integer():
            return ("warn", "duration_seconds 是浮点 %r；正式脚本必须写整数" % raw)
        return ("fail", "duration_seconds 不是整数（%r）；ArcReel 会拒收" % raw)
    return ("fail", "duration_seconds 类型非法（%r）" % (raw,))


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
    ap = argparse.ArgumentParser(description="reference_video 成片容量审计")
    ap.add_argument("--project", required=True)
    ap.add_argument("--script-plan", default=None)
    ap.add_argument("--rate", type=float, default=None,
                    help="字/秒；不传则读 project.json 的 speech_rate_chars_per_sec，再缺省 4.0")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    project_json = _load(os.path.join(args.project, "project.json"))
    if project_json.get("generation_mode") != "reference_video":
        print("N/A：不是 reference_video 项目")
        return 0

    rate = args.rate or float(project_json.get("speech_rate_chars_per_sec") or 4.0)
    units = _units(args.project, args.script_plan)
    fails, warns, items = [], [], []
    total = 0.0
    for idx, unit in enumerate(units, 1):
        uid = unit.get("unit_id") or "E1U%02d" % idx
        dur = float(unit.get("duration_seconds") or 0)
        total += dur
        text = str(unit.get("text") or "")
        structured = unit.get("dialogue") or []
        lines = ([(str(d.get("line") or "")) for d in structured if isinstance(d, dict)]
                 if structured else [x[1] for x in DIALOGUE_RE.findall(text)])
        lines += [] if structured else BARE_VOICE_RE.findall(text)
        chars = 0
        punct = 0
        for line in lines:
            for ch in line:
                if ch in PUNCT:
                    punct += 1
                elif not ch.isspace():
                    chars += 1
        # 本地 H3 原生对白语速明显快于 4 字/秒；项目/单元可覆盖，默认仍用保守口径。
        unit_rate = float(unit.get("speech_rate_chars_per_second")
                          or project_json.get("speech_rate_chars_per_second")
                          or rate)
        est = chars / max(0.1, unit_rate) + punct * 0.15
        rec = {"unit_id": uid, "duration_seconds": dur, "speech_chars": chars,
               "speech_rate": rate,
               "estimated_speech_seconds": round(est, 2), "fails": [], "warns": []}
        duration_issue = _check_duration(unit.get("duration_seconds"))
        if duration_issue:
            rec["fails" if duration_issue[0] == "fail" else "warns"].append(duration_issue[1])
        if dur < 4 or dur > 15:
            rec["fails"].append("时长 %.1fs 不在 4–15 秒" % dur)
        if est > dur + 0.2:
            rec["fails"].append("台词约 %.1fs 装不进 %.1fs" % (est, dur))
        elif est > dur - 1.0:
            rec["warns"].append("台词占 %.0f%%，几乎没有表演余量" % (est / max(0.1, dur) * 100))
        if not lines:
            rec["warns"].append("unit 无台词/画外音")
        if rec["fails"]:
            fails.extend("%s：%s" % (uid, x) for x in rec["fails"])
        if rec["warns"]:
            warns.extend("%s：%s" % (uid, x) for x in rec["warns"])
        items.append(rec)

    ids = [str(u.get("unit_id") or "") for u in units]
    id_fails, id_warns = _check_ids(ids)
    fails.extend(id_fails)
    warns.extend(id_warns)

    target = project_json.get("episode_target_duration")
    if target and abs(total - float(target)) > 2:
        warns.append("总时长 %.1fs 与目标 %ss 相差 >2s" % (total, target))

    payload = {
        "project": args.project,
        "units": len(units),
        "total_seconds": round(total, 2),
        "rate": rate,
        "fails": fails,
        "warns": warns,
        "items": items,
    }
    out = args.out or os.path.join(args.project, "build", "reference_cut_report.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("reference_video 成片容量审计")
        print("=" * 64)
        for r in items:
            print("  %-8s %-4s %.0fs 台词约 %.1fs"
                  % (r["unit_id"], "FAIL" if r["fails"] else "PASS",
                     r["duration_seconds"], r["estimated_speech_seconds"]))
            for x in r["fails"]:
                print("      ❌", x)
            for x in r["warns"]:
                print("      ⚠️", x)
        print("结果：%d unit，%d FAIL，%d WARN，总时长 %.1fs"
              % (len(items), len(fails), len(warns), total))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
