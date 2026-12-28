# -*- coding: utf-8 -*-
"""节奏配方闸门：检查 build/rhythm_plan.json 是否符合所选档位。

这是**配方层**，必须在写台词 / scene_ledger / plan_shots 之前通过。
背景见 references/rhythm-plan.md（2026-10-29 华莱士 14 镜/118s 事故）。

用法：
  python scripts/audit_rhythm_plan.py --rhythm build/rhythm_plan.json --preset fast
  python scripts/audit_rhythm_plan.py --project <项目目录> --preset fast
退出码：0 通过；1 有 FAIL；2 缺输入。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re

PRESETS = {
    "fast": {
        "shot_min": 2.0, "shot_max": 4.0, "hold_max": 8.0, "hold_ratio": 0.20,
        "shots_per_100s": (28, 42),
        "mix": {"speaker": (0.30, 0.50), "reaction": (0.20, 0.40), "insert": (0.20, 0.40)},
        "silent_min": 0.30,
        "line_chars": 14, "shot_chars": 20, "lines_per_shot": 2,
        "same_type_run": 3, "beat_min_shots": 2,
        "window_mode": "each", "window_types": ("reaction", "insert"),
    },
    "standard": {
        "shot_min": 4.0, "shot_max": 6.0, "hold_max": 10.0, "hold_ratio": 0.20,
        "shots_per_100s": (15, 25),
        "mix": {"speaker": (0.40, 0.60), "reaction": (0.15, 0.35), "insert": (0.15, 0.35)},
        "silent_min": 0.20,
        "line_chars": 20, "shot_chars": 32, "lines_per_shot": 3,
        "same_type_run": 4, "beat_min_shots": 2,
        "window_mode": "any", "window_types": ("reaction", "insert"),
    },
    "drama": {
        "shot_min": 6.0, "shot_max": 8.0, "hold_max": 12.0, "hold_ratio": 0.20,
        "shots_per_100s": (9, 14),
        "mix": {"speaker": (0.50, 0.70), "reaction": (0.10, 0.30), "insert": (0.10, 0.30)},
        "silent_min": 0.10,
        "line_chars": 24, "shot_chars": 48, "lines_per_shot": 4,
        "same_type_run": 5, "beat_min_shots": 1,
        "window_mode": None, "window_types": (),
    },
}
PUNCT = re.compile(r"[\s，。！？、；：,.!?;:…—\-（）()\[\]【】]")


def _chars(text: str) -> int:
    return len(PUNCT.sub("", text or ""))


def audit(plan: dict, preset: str, target: float | None) -> tuple[list[str], list[str]]:
    cfg = PRESETS[preset]
    fails: list[str] = []
    warns: list[str] = []

    if plan.get("preset") != preset:
        fails.append("plan.preset=%r 与要求的 %r 不一致" % (plan.get("preset"), preset))

    shots = plan.get("shots") or []
    if not shots:
        fails.append("shots 为空")
        return fails, warns

    total = sum(float(s.get("duration_seconds") or 0) for s in shots)
    target = target if target else float(plan.get("target_duration_seconds") or 0)
    if target <= 0:
        fails.append("缺 target_duration_seconds")
    elif abs(total - target) > target * 0.10:
        fails.append("镜头总时长 %.1fs 与目标 %.1fs 偏差超过 10%%" % (total, target))

    # 镜头 id / 字段
    ids = []
    hold = 0
    types = {"speaker": 0, "reaction": 0, "insert": 0}
    for i, s in enumerate(shots, 1):
        sid = str(s.get("shot_id") or "").strip()
        label = sid or "第%d镜" % i
        if not sid:
            fails.append("%s 缺 shot_id" % label)
        elif ids and sid <= ids[-1]:
            fails.append("%s shot_id 不是递增（前一镜 %s）" % (sid, ids[-1]))
        ids.append(sid)

        st = s.get("type")
        if st not in types:
            fails.append("%s type=%r 非法（只能 speaker/reaction/insert）" % (label, st))
            continue
        types[st] += 1

        dur = float(s.get("duration_seconds") or 0)
        if dur < cfg["shot_min"]:
            fails.append("%s 时长 %.1fs 低于档位下限 %.0fs" % (label, dur, cfg["shot_min"]))
        elif dur > cfg["shot_max"]:
            if dur <= cfg["hold_max"] and st != "insert":
                hold += 1
            else:
                fails.append("%s 时长 %.1fs 超过档位上限 %.0fs（hold 上限 %.0fs）"
                             % (label, dur, cfg["shot_max"], cfg["hold_max"]))

        if not str(s.get("beat_id") or "").strip():
            fails.append("%s 缺 beat_id" % label)
        if not str(s.get("action") or "").strip():
            fails.append("%s 缺 action（这一镜的可见动作）" % label)

        line = str(s.get("line") or "")
        if st == "speaker":
            if not str(s.get("speaker") or "").strip():
                fails.append("%s 是 speaker 镜但缺 speaker" % label)
            if not line.strip():
                fails.append("%s 是 speaker 镜但缺 line" % label)
            lines = [x for x in re.split(r"[。！？!?]", line) if x.strip()]
            if len(lines) > cfg["lines_per_shot"]:
                fails.append("%s 台词 %d 句（上限 %d）—— 拆成多镜"
                             % (label, len(lines), cfg["lines_per_shot"]))
            for ln in lines:
                n = _chars(ln)
                if n > cfg["line_chars"]:
                    fails.append("%s 单句 %d 字（上限 %d）—— 拆短句"
                                 % (label, n, cfg["line_chars"]))
            n = _chars(line)
            if n > cfg["shot_chars"]:
                fails.append("%s 台词合计 %d 字（上限 %d）—— 拆镜"
                             % (label, n, cfg["shot_chars"]))
        else:
            if line.strip():
                warns.append("%s 是 %s 镜却写了台词：%s" % (label, st, line[:20]))

    # 密度
    if total > 0:
        per100 = len(shots) * 100.0 / total
        lo, hi = cfg["shots_per_100s"]
        if per100 < lo:
            fails.append("每 100 秒 %.1f 镜，低于 %s 档下限 %d（镜头太稀，会像念稿）"
                         % (per100, preset, lo))
        elif per100 > hi:
            fails.append("每 100 秒 %.1f 镜，高于 %s 档上限 %d（碎到看不清，需合并镜头）"
                         % (per100, preset, hi))

    n = len(shots)
    for st, (lo, hi) in cfg["mix"].items():
        ratio = types[st] / n
        if ratio < lo:
            fails.append("%s 镜占比 %.0f%%，低于下限 %.0f%%（%d/%d）"
                         % (st, ratio * 100, lo * 100, types[st], n))
        elif ratio > hi:
            fails.append("%s 镜占比 %.0f%%，高于上限 %.0f%%（%d/%d）"
                         % (st, ratio * 100, hi * 100, types[st], n))

    silent = (types["reaction"] + types["insert"]) / n
    if silent < cfg["silent_min"]:
        fails.append("无台词镜（反应+插入）占比 %.0f%%，低于 %s 档下限 %.0f%%"
                     % (silent * 100, preset, cfg["silent_min"] * 100))

    hold_ratio = hold / n
    if hold_ratio > cfg["hold_ratio"]:
        fails.append("超过档位上限的 hold 镜 %d 个（%.0f%%），上限 %.0f%%"
                     % (hold, hold_ratio * 100, cfg["hold_ratio"] * 100))

    # 连续同类型
    run = 1
    for a, b in zip(shots, shots[1:]):
        if a.get("type") == b.get("type"):
            run += 1
            if run > cfg["same_type_run"]:
                fails.append("%s 起连续 %d 个同类型镜头（%s）—— 插入别的机位"
                             % (b.get("shot_id"), run, b.get("type")))
                run = 1
        else:
            run = 1

    # 每 10 秒固定时间窗，含最后一个不足 10 秒的窗口；跨边界的镜头计入两侧。
    if cfg["window_mode"] and total > 0:
        windows = [set() for _ in range(int(math.ceil(total / 10.0)))]
        cursor = 0.0
        for s in shots:
            start = cursor
            end = start + float(s.get("duration_seconds") or 0)
            cursor = end
            if end <= start:
                continue
            first = int(start // 10.0)
            last = int((end - 1e-9) // 10.0)
            for index in range(first, min(last + 1, len(windows))):
                windows[index].add(s.get("type"))
        last_index = len(windows) - 1
        for index, seen in enumerate(windows):
            start = index * 10
            end = min(start + 10, total)
            missing = [st for st in cfg["window_types"] if st not in seen]
            partial_tail = index == last_index and (end - start) < 9.99
            if partial_tail:
                # 收尾残窗不要求反应+插入都齐（会逼出填充镜），但至少不能全是说话人。
                if len(missing) == len(cfg["window_types"]):
                    fails.append("%.0f–%.1fs 收尾窗口没有反应镜或插入镜" % (start, end))
            elif cfg["window_mode"] == "each":
                for need in missing:
                    fails.append("%.0f–%.1fs 窗口没有 %s 镜" % (start, end, need))
            elif len(missing) == len(cfg["window_types"]):
                fails.append("%.0f–%.1fs 窗口没有反应镜或插入镜" % (start, end))

    # 每个 beat 至少 N 镜
    beats = {}
    for s in shots:
        beats.setdefault(str(s.get("beat_id") or ""), 0)
        beats[str(s.get("beat_id") or "")] += 1
    for bid, cnt in beats.items():
        if bid and cnt < cfg["beat_min_shots"]:
            fails.append("beat %s 只有 %d 镜，%s 档要求至少 %d 镜"
                         % (bid, cnt, preset, cfg["beat_min_shots"]))

    return fails, warns


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rhythm", help="build/rhythm_plan.json")
    ap.add_argument("--project", help="项目目录（会自动找 build/rhythm_plan.json）")
    ap.add_argument("--preset", choices=sorted(PRESETS), default="fast")
    ap.add_argument("--target", type=float, default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    path = args.rhythm
    if not path and args.project:
        path = os.path.join(args.project, "build", "rhythm_plan.json")
    if not path or not os.path.isfile(path):
        print("❌ 缺节奏配方：%s" % (path or "build/rhythm_plan.json"))
        print("   先按 references/rhythm-plan.md 写，再进入 scene_ledger / plan_shots。")
        print("   规则：project_profile.rhythm_preset 存在时，必须提供 rhythm_plan.json。")
        return 2

    try:
        plan = json.load(open(path, encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print("❌ 读取失败：%s" % exc)
        return 2

    fails, warns = audit(plan, args.preset, args.target)
    shots = plan.get("shots") or []
    total = sum(float(s.get("duration_seconds") or 0) for s in shots)

    if args.json:
        print(json.dumps({"fails": fails, "warns": warns,
                          "shots": len(shots), "total_seconds": total},
                         ensure_ascii=False, indent=1))
    else:
        print("=" * 68)
        print("节奏配方审计｜%s 档｜%d 镜 / %.1fs｜每 100 秒 %.1f 镜"
              % (args.preset, len(shots), total,
                 (len(shots) * 100 / total) if total else 0))
        print("=" * 68)
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 68)
        print("结果：%d 项 FAIL / %d 项 WARN" % (len(fails), len(warns)))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
