# -*- coding: utf-8 -*-
"""导演规划账本审计（硬闸门）：场次 / 台词统计 / 情绪曲线 / 表演依据 / 场间过渡。

对应 Toonflow「导演规划」阶段：先分场、统计台词、标情绪和表演依据、写场间过渡，
确认后才允许拆片段和镜头。没有这份账本，不许写分镜表。

用法：
  python audit_director_plan.py --plan build/director_plan.json \
      --scene-ledger build/scene_ledger.json
退出码：有 FAIL → 1。
"""
from __future__ import annotations

import argparse
import json
import re

VALID_TRANSITIONS = {
    "hard_cut", "match_action", "match_eye", "sound_bridge", "occlusion",
    "light_match", "dissolve", "fade_out", "whip_pan", "none",
}
PUNCT_RE = re.compile(r"[\s，。、“”‘’；：,.;:!?！？…—\-（）()\[\]【】]")


def _s(v) -> str:
    return (v or "").strip() if isinstance(v, str) else ""


def spoken_chars(text: str) -> int:
    return len(PUNCT_RE.sub("", text or ""))


def dialogue_text(value) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return "".join(
            (_s(x.get("text")) if isinstance(x, dict) else _s(x)) for x in value
        )
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--scene-ledger", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        plan = json.load(open(args.plan, encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print("❌ 读取导演规划失败：%s" % exc)
        raise SystemExit(1)

    ledger_scenes = []
    if args.scene_ledger:
        try:
            ledger = json.load(open(args.scene_ledger, encoding="utf-8"))
            ledger_scenes = ledger.get("scenes") or []
        except Exception as exc:  # noqa: BLE001
            print("❌ 读取场景账本失败：%s" % exc)
            raise SystemExit(1)

    scenes = plan.get("scenes") or []
    fails, warns = [], []
    if not scenes:
        fails.append("导演规划为空")

    ledger_by_id = {_s(s.get("scene_id")): s for s in ledger_scenes}
    plan_ids = {_s(s.get("scene_id")) for s in scenes}
    if ledger_scenes:
        missing = set(ledger_by_id) - plan_ids
        extra = plan_ids - set(ledger_by_id)
        if missing:
            fails.append("导演规划漏场：%s" % "、".join(sorted(missing)))
        if extra:
            fails.append("导演规划出现场景账本里没有的场：%s" % "、".join(sorted(extra)))

    for i, sc in enumerate(scenes):
        sid = _s(sc.get("scene_id")) or "第%d场" % (i + 1)
        if not _s(sc.get("location")):
            fails.append("%s 缺 location" % sid)
        chars = sc.get("characters") or []
        if not isinstance(chars, list) or not chars:
            fails.append("%s 缺 characters（本场有谁）" % sid)

        lines = sc.get("dialogue_lines")
        dchars = sc.get("dialogue_chars")
        if not isinstance(lines, int) or lines < 0:
            fails.append("%s dialogue_lines 必须是非负整数" % sid)
        if not isinstance(dchars, int) or dchars < 0:
            fails.append("%s dialogue_chars 必须是非负整数" % sid)
        if isinstance(dchars, int) and dchars > 0 and isinstance(lines, int) and lines == 0:
            fails.append("%s 有 %d 字台词但 dialogue_lines=0" % (sid, dchars))

        # 与场景账本逐场对账
        src = ledger_by_id.get(sid)
        if src is not None and isinstance(dchars, int):
            expect = spoken_chars(dialogue_text(src.get("dialogue")))
            if dchars != expect:
                fails.append("%s 台词字数不一致：导演规划 %d，场景账本 %d" % (sid, dchars, expect))

        es, ee = sc.get("emotion_start"), sc.get("emotion_end")
        if not isinstance(es, (int, float)) or not isinstance(ee, (int, float)):
            fails.append("%s 缺 emotion_start/emotion_end（0–10）" % sid)
        else:
            if not (0 <= es <= 10 and 0 <= ee <= 10):
                fails.append("%s 情绪值必须在 0–10：%s→%s" % (sid, es, ee))
            if es == ee:
                fails.append("%s 情绪没有变化（%s→%s）—— 本场要么删，要么改" % (sid, es, ee))

        if not _s(sc.get("emotion_note")):
            warns.append("%s 缺 emotion_note（一句话情绪基调）" % sid)
        anchors = sc.get("performance_anchors") or []
        if not isinstance(anchors, list) or not anchors:
            fails.append("%s 缺 performance_anchors（可见的表演依据）" % sid)

        trans = _s(sc.get("transition_to_next")) or "none"
        if trans not in VALID_TRANSITIONS:
            fails.append("%s transition_to_next 非法：%s" % (sid, trans))
        if i == len(scenes) - 1:
            if trans not in ("fade_out", "none"):
                warns.append("最后一场建议 fade_out 或 none，当前 %s" % trans)
        elif trans == "none":
            warns.append("%s 不是最后一场，但没有写 transition_to_next" % sid)
        if not _s(sc.get("transition_note")) and trans not in ("none", "hard_cut"):
            warns.append("%s 过渡 %s 没有 transition_note" % (sid, trans))
        if "proposed_transition" not in sc:
            warns.append("%s 缺 proposed_transition（新增过场必须标为拟增补）" % sid)

    payload = {"scenes": len(scenes), "fails": fails, "warns": warns}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 68)
        print("导演规划账本审计")
        print("=" * 68)
        print("场次：%d" % len(scenes))
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 68)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
