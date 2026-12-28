# -*- coding: utf-8 -*-
"""镜头节奏闸门（v3.6.95；v3.6.116 补 storyboard 场景模式）。

解决的问题：分镜内容都对，但一个 unit 13–14 秒一镜到底，成片像舞台录像；
storyboard 项目又曾经完全空转（只认 reference_video 的 units[]，scenes[] 返回 0 unit）。

本脚本按内容类型（fast / standard / drama）核对：
  - reference_video：units[] 的镜头数 / 单镜时长 / 反应插入镜；
  - storyboard：scenes[]（正式脚本或 build/script_plan.json）按 shot_ledger 的
    成片时长核对单镜上限、台词密度（去标点字数 / 秒）、每 10 秒反应/插入镜。
  fast 台词密度目标 3.5–6.5 字/秒，硬边界 3.0–7.5（LibTV 67 镜案例中位 4.0）。

用法：
  python audit_shot_rhythm.py --project <项目目录> [--preset fast] [--shot-ledger ...]
  python audit_shot_rhythm.py --project <项目目录> --script-plan build/reference_units_audit.json
退出码：有 FAIL → 1；否则 0。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re

PUNCT_RE = re.compile(r"[\s，。！？；：、…—,.!?;:\"'“”‘’（）()《》【】\[\]-]+")
MARK_RE = re.compile(r"【镜头\s*(\d+)(?:\s*[|｜]\s*([0-9.]+))?】")
SPEECH_RE = re.compile(r"@\[([^\]]+)\]\{([^}]*)\}")


def _shots_from_text(text):
    """没有 shots[] 时，从正文的【镜头N|时长】标记还原镜头结构。

    闸门原先只认 script_plan 的 shots[]，跑 run_gates 时拿到的是 unit 正文，
    于是把已拆好的多镜 unit 全判成“一镜到底”。正文标记才是生成时的真相。
    """
    marks = list(MARK_RE.finditer(text or ""))
    if not marks or not any(m.group(2) for m in marks):
        return []
    shots = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        seg = text[m.end():end]
        shots.append({
            "duration_seconds": float(m.group(2) or 0),
            "dialogue": [{"speaker": a, "line": b} for a, b in SPEECH_RE.findall(seg)],
        })
    return shots

PRESETS = {
    # target_max: 节奏目标（用于算最少镜头数）；shot_max: 单镜硬上限
    # unit_max: 未拆镜时生成单元硬上限；max_line_chars: 单句台词字数上限
    # scene_* : storyboard 正式脚本（scenes）用的成片切镜上限；H3 统一生成 4s，剪辑裁到这里
    # cps_*   : 台词密度（去标点字数 / 成片秒）；LibTV 67 镜案例中位 4.0 字/秒
    # fast 档允许 6–8s 的情绪 hold（案例有 8.4/11.5/11.9s 的对话长镜），
    # 只是不允许整段 13s 一镜到底。
    "fast": {"target_max": 4.0, "shot_max": 8.0, "unit_max": 8.0,
             "max_line_chars": 14, "label": "思维案例/反转快切",
             "scene_shot_max": 4.5, "scene_warn_max": 3.5,
             "cps_min": 3.0, "cps_max": 7.5, "cps_warn_min": 3.5,
             "cps_warn_max": 6.5},
    "standard": {"target_max": 6.0, "shot_max": 10.0, "unit_max": 10.0,
                 "max_line_chars": 22, "label": "普通对话剧情",
                 "scene_shot_max": 6.5, "scene_warn_max": 5.0,
                 "cps_min": 2.5, "cps_max": 7.0, "cps_warn_min": 3.0,
                 "cps_warn_max": 6.5},
    "drama": {"target_max": 8.0, "shot_max": 12.0, "unit_max": 12.0,
              "max_line_chars": 32, "label": "情绪戏/长镜头",
              "scene_shot_max": 10.0, "scene_warn_max": 8.0,
              "cps_min": 2.0, "cps_max": 6.5, "cps_warn_min": 2.5,
              "cps_warn_max": 6.0},
}


def _load(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def _ledger_durations(project, ledger_path=None):
    """storyboard 的正式脚本场景时长是生成时长（H3 一律 4s）；成片切镜看账本。"""
    path = ledger_path or os.path.join(project, "build", "shot_ledger.json")
    if not os.path.isfile(path):
        return {}
    out = {}
    for s in (_load(path).get("shots") or []):
        sid = str(s.get("shot_id") or "").strip()
        if sid and s.get("duration_seconds") is not None:
            out[sid] = float(s["duration_seconds"])
    return out


def _scene_unit(scenes, ledger):
    """把 storyboard 的 scenes[] 转成一个虚拟 unit，让节奏闸门能审成片切镜。"""
    shots = []
    for s in scenes:
        sid = str(s.get("scene_id") or "").strip()
        dur = ledger.get(sid)
        if dur is None:
            dur = float(s.get("duration_seconds") or 0)
        dialogue = []
        for u in (s.get("utterances") or []):
            if (u.get("kind") or "dialogue") != "dialogue":
                continue
            text = str(u.get("text") or "").strip()
            if text:
                dialogue.append({"speaker": u.get("speaker"), "line": text})
        chars = [c for c in (s.get("characters_in_scene") or []) if str(c).strip()]
        kind = "dialogue" if dialogue else ("reaction" if chars else "insert")
        shots.append({"shot_id": sid or "?", "duration_seconds": dur,
                      "dialogue": dialogue, "kind": kind})
    return {"unit_id": "EP1", "mode": "scene",
            "duration_seconds": sum(x["duration_seconds"] for x in shots),
            "shots": shots}


def _units(project, plan_path=None, ledger_path=None):
    candidates = []
    if plan_path:
        candidates.append(plan_path)
    candidates += [
        # 镜头表是 shots[] 的唯一真相源，优先于只有 unit 正文的审计稿
        os.path.join(project, "build", "shot_design_v2.json"),
        os.path.join(project, "build", "reference_units_audit.json"),
        os.path.join(project, "drafts", "episode_1", "script_plan_reference_units.json"),
        # storyboard 正式脚本 / 本地 script_plan（scenes[]，不是 units[]）
        os.path.join(project, "build", "script_plan.json"),
        os.path.join(project, "scripts", "episode_1.json"),
    ]
    ledger = _ledger_durations(project, ledger_path)
    for path in candidates:
        if not os.path.isfile(path):
            continue
        data = _load(path)
        units = data.get("video_units") or data.get("units")
        if units:
            return units, path
        scenes = data.get("scenes") or (data.get("script") or {}).get("scenes")
        if scenes:
            return [_scene_unit(scenes, ledger)], path
    script = os.path.join(project, "scripts", "episode_1.json")
    if os.path.isfile(script):
        data = _load(script)
        units = data.get("video_units") or data.get("units")
        if units:
            return units, script
        scenes = data.get("scenes") or (data.get("script") or {}).get("scenes")
        if scenes:
            return [_scene_unit(scenes, ledger)], script
    return [], None


def _shot_dialogue_count(shot):
    lines = shot.get("dialogue") or []
    if isinstance(lines, str):
        return 1 if lines.strip() else 0
    return sum(1 for x in lines if (isinstance(x, dict) and str(x.get("line") or "").strip())
               or (isinstance(x, str) and x.strip()))


def audit_unit(unit, preset):
    uid = unit.get("unit_id") or unit.get("id") or "?"
    dur = float(unit.get("duration_seconds") or unit.get("duration") or 0)
    shots = unit.get("shots") or []
    if not shots:
        shots = _shots_from_text(unit.get("text") or "")
    rec = {"unit_id": uid, "duration_seconds": dur, "shots": len(shots),
           "fails": [], "warns": []}

    if not shots:
        if dur > preset["unit_max"]:
            rec["fails"].append(
                "一镜到底过长：%.1fs > %.1fs（%s）；拆成 shots[] 或独立 4s unit"
                % (dur, preset["unit_max"], preset["label"]))
        else:
            rec["warns"].append("没有 shots[]，无法核对切镜密度与单镜时长")
        return rec

    is_long_take = any(str(s.get("kind") or "").lower() == "long_take" for s in shots)
    required = max(1, int(math.ceil(dur / preset["target_max"])))
    if not is_long_take and len(shots) < required:
        rec["fails"].append(
            "镜头数不足：%d 个 < %d 个（%.1fs / 单镜上限 %.1fs）"
            % (len(shots), required, dur, preset["target_max"]))

    scene_mode = unit.get("mode") == "scene"
    non_dialogue = 0
    dialogue_run = 0
    for i, shot in enumerate(shots, 1):
        sd = float(shot.get("duration_seconds") or shot.get("duration") or 0)
        sid = shot.get("shot_id") or shot.get("id") or ("%sS%d" % (uid, i))
        kind = str(shot.get("kind") or shot.get("shot_type") or "").lower()
        lines = _shot_dialogue_count(shot)
        if scene_mode:
            limit = preset["scene_shot_max"]
            warn_limit = preset["scene_warn_max"]
        else:
            limit = 12.0 if kind == "long_take" else preset["shot_max"]
            warn_limit = preset["target_max"] + 0.5
        if kind == "long_take" and not str(shot.get("movement") or "").strip():
            rec["fails"].append("%s 声明 long_take 但没有写 movement" % sid)
        if sd <= 0:
            rec["warns"].append("%s 没有 duration_seconds" % sid)
        elif sd > limit:
            rec["fails"].append(
                "%s 单镜 %.1fs > %.1fs 上限（%s）"
                % (sid, sd, limit, preset["label"]))
        elif sd > warn_limit:
            rec["warns"].append(
                "%s 单镜 %.1fs 偏长（目标 %.1fs）；情绪 hold 可保留，否则拆镜"
                % (sid, sd, warn_limit))
        if lines == 0 or kind in ("reaction", "insert", "environment", "action"):
            non_dialogue += 1
            dialogue_run = 0
        else:
            dialogue_run += 1
            if scene_mode and dialogue_run >= 6:
                rec["fails"].append(
                    "从 %s 起连续 %d 镜都是说话镜，没有反应/插入镜"
                    % (sid, dialogue_run))
            elif scene_mode and dialogue_run == 4:
                rec["warns"].append(
                    "从 %s 起连续 %d 镜都是说话镜，建议插反应镜" % (sid, dialogue_run))
        if lines > 2:
            rec["warns"].append("%s 一个镜头塞了 %d 句台词，容易拖" % (sid, lines))
        chars = 0
        for item in (shot.get("dialogue") or []):
            text = item.get("line") if isinstance(item, dict) else item
            n = len(PUNCT_RE.sub("", str(text or "")))
            chars += n
            if n > preset["max_line_chars"]:
                rec["warns"].append(
                    "%s 台词 %d 字 > %d 字，建议拆成两句/两镜"
                    % (sid, n, preset["max_line_chars"]))
        # storyboard 成片切镜：台词密度 = 去标点字数 / 成片秒。
        # LibTV 67 镜案例中位 4.0 字/秒；低于 3.0 = 镜头太长/语速太慢。
        if scene_mode and sd > 0 and chars > 0:
            cps = chars / sd
            if cps < preset["cps_min"] or cps > preset["cps_max"]:
                rec["fails"].append(
                    "%s 台词密度 %.1f 字/秒（%.1f 字 / %.2fs）不在 %.1f–%.1f；"
                    "太慢就砍时长或拆句，太快就加时长"
                    % (sid, cps, chars, sd, preset["cps_min"], preset["cps_max"]))
            elif cps < preset["cps_warn_min"] or cps > preset["cps_warn_max"]:
                rec["warns"].append(
                    "%s 台词密度 %.1f 字/秒偏%s（LibTV 中位 4.0）"
                    % (sid, cps, "慢" if cps < preset["cps_warn_min"] else "快"))

    if dur >= 8 and non_dialogue == 0 and not is_long_take:
        rec["fails"].append("整段 %.1fs 全是说话镜，没有反应镜/插入镜" % dur)

    # storyboard：每 10 秒窗口至少一个非说话镜（反应/插入），别让观众连看两张嘴。
    if scene_mode:
        spans, t = [], 0.0
        for shot in shots:
            d = float(shot.get("duration_seconds") or shot.get("duration") or 0)
            spans.append((t, t + d, _shot_dialogue_count(shot) == 0))
            t += d
        w0 = 0.0
        while w0 + 10.0 <= dur + 1e-6:
            inside = [nd for a, b, nd in spans if a < w0 + 10.0 and b > w0]
            if inside and not any(inside):
                rec["fails"].append(
                    "%.0f–%.0fs 这 10 秒全是说话镜，没有反应/插入镜" % (w0, w0 + 10))
                break
            w0 += 10.0

    # 角度重复：有 angle 字段时，禁止连续同景别+同角度（正反打换人不算重复）。
    sizes = [str(s.get("size") or "").strip() for s in shots]
    for i in range(1, len(shots)):
        a, b = shots[i - 1], shots[i]
        same_size = sizes[i] and sizes[i] == sizes[i - 1]
        same_angle = (a.get("angle") and b.get("angle")
                      and a.get("angle") == b.get("angle"))
        if same_size and same_angle:
            rec["warns"].append("第 %d/%d 镜连续同景别同角度，建议换机位"
                                % (i, i + 1))
    return rec


def main():
    ap = argparse.ArgumentParser(description="镜头节奏闸门")
    ap.add_argument("--project", required=True, help="项目目录（含 project.json）")
    ap.add_argument("--script-plan", default=None, help="带 units/shots 的 plan")
    ap.add_argument("--shot-ledger", default=None,
                    help="镜头账本；storyboard 用它取成片切镜时长（正式脚本里是 4s 生成时长）")
    ap.add_argument("--preset", choices=sorted(PRESETS), default=None,
                    help="节奏档；省略时读 project.json 的 rhythm_preset，再缺省 standard")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    pj_path = os.path.join(args.project, "project.json")
    if not os.path.isfile(pj_path):
        raise SystemExit("project.json not found: " + pj_path)
    pj = _load(pj_path)
    preset_name = args.preset or pj.get("rhythm_preset") or "standard"
    if preset_name not in PRESETS:
        raise SystemExit("未知 rhythm_preset：%s（可选 %s）"
                         % (preset_name, ", ".join(sorted(PRESETS))))
    preset = PRESETS[preset_name]

    units, plan_path = _units(args.project, args.script_plan, args.shot_ledger)
    items = [audit_unit(u, preset) for u in units]
    fails = ["%s：%s" % (r["unit_id"], x) for r in items for x in r["fails"]]
    warns = ["%s：%s" % (r["unit_id"], x) for r in items for x in r["warns"]]
    payload = {
        "project": args.project,
        "plan": plan_path,
        "preset": preset_name,
        "preset_label": preset["label"],
        "target_max_seconds": preset["target_max"],
        "unit_max_seconds": preset["unit_max"],
        "units": len(units),
        "total_seconds": round(sum(float(u.get("duration_seconds") or u.get("duration") or 0)
                                   for u in units), 2),
        "fails": fails,
        "warns": warns,
        "items": items,
    }
    out = args.out or os.path.join(args.project, "build", "shot_rhythm_report.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("镜头节奏闸门 · preset=%s（%s）" % (preset_name, preset["label"]))
        print("=" * 64)
        for r in items:
            print("  %-8s %-4s %.1fs shots=%d"
                  % (r["unit_id"], "FAIL" if r["fails"] else "PASS",
                     r["duration_seconds"], r["shots"]))
            for x in r["fails"]:
                print("      ❌", x)
            for x in r["warns"]:
                print("      ⚠️", x)
        print("结果：%d unit，%d FAIL，%d WARN" % (len(items), len(fails), len(warns)))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
