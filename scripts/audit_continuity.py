# -*- coding: utf-8 -*-
"""镜头衔接审计（硬闸门）：相邻两镜的轴线 / 视线 / 运动方向 / 动作匹配 / 道具 / 光向。

为什么需要：AI 每个镜头独立生成，单看都对，剪在一起人物左右瞬移、视线同向、
道具换手。本脚本把「相邻镜关系」变成可检查数据。

用法：
  python audit_continuity.py --intents build/shot_intents.json
  python audit_continuity.py --intents ... --json
退出码：有 FAIL → 1；只有 WARN → 0。

字段格式见 references/director-thinking.md §六-B。
"""
from __future__ import annotations

import argparse
import json
import re

VALID_TRANSITIONS = {
    "hard_cut", "match_action", "match_eye", "sound_bridge", "occlusion",
    "light_match", "dissolve", "fade_out", "whip_pan",
}
VALID_DIRECTIONS = {"left", "right", "center", "up", "down", "toward_camera", "away"}


def _s(v) -> str:
    return (v or "").strip() if isinstance(v, str) else ""


def _norm(text: str) -> str:
    return re.sub(r"[\s，。、“”‘’；：,.;:!?！？]", "", text or "")


def _scene_of(shot: dict) -> str:
    return _s(shot.get("scene_id")) or _s(shot.get("beat_id")) or ""


def _time_of(shot: dict) -> str:
    cont = shot.get("continuity") or {}
    return _s(shot.get("time")) or _s(cont.get("time")) or "continuous"


CONT_KEYS = {
    "subjects", "space", "eyeline", "action", "props", "light", "time",
    "transition_from_prev", "axis_reason", "light_reason",
    "shot_size", "camera_angle",
}


def _cont(shot: dict) -> dict:
    """兼容两种写法：嵌套 continuity，或把字段平铺在镜头条目上。"""
    nested = shot.get("continuity")
    if isinstance(nested, dict) and nested:
        return nested
    return {k: shot[k] for k in CONT_KEYS if k in shot}


def check_single(shot: dict, index: int, fails, warns):
    sid = _s(shot.get("shot_id")) or "SHOT%d" % (index + 1)
    c = _cont(shot)
    transition = _s(c.get("transition_from_prev")) or _s(shot.get("transition_from_prev"))
    if index > 0:
        if not transition:
            fails.append("%s 缺 transition_from_prev（和上一镜怎么接？）" % sid)
        elif transition not in VALID_TRANSITIONS:
            fails.append("%s transition_from_prev 非法：%s（允许：%s）"
                         % (sid, transition, " / ".join(sorted(VALID_TRANSITIONS))))

    subjects = c.get("subjects") or []
    space = c.get("space") or {}
    if isinstance(subjects, list) and len(subjects) >= 2:
        for key in ("left", "right"):
            if not _s(space.get(key)):
                fails.append("%s 有 %d 个主体，但 space.%s 为空（谁在左/右？）"
                             % (sid, len(subjects), key))

    eyeline = c.get("eyeline") or {}
    direction = _s(eyeline.get("screen_direction")).lower()
    if direction and direction not in VALID_DIRECTIONS:
        fails.append("%s eyeline.screen_direction 非法：%s" % (sid, direction))


def check_pair(prev: dict, cur: dict, fails, warns):
    pid = _s(prev.get("shot_id")) or "上一镜"
    sid = _s(cur.get("shot_id")) or "本镜"
    pc, cc = _cont(prev), _cont(cur)
    same_scene = _scene_of(prev) and _scene_of(prev) == _scene_of(cur)
    continuous = _time_of(prev) == "continuous" and _time_of(cur) == "continuous"
    pair = "%s → %s" % (pid, sid)

    # 1) 轴线
    p_axis = _s((pc.get("space") or {}).get("axis_side")).upper()
    c_axis = _s((cc.get("space") or {}).get("axis_side")).upper()
    if same_scene and continuous and p_axis and c_axis and p_axis != c_axis:
        if not _s(cc.get("axis_reason")):
            fails.append("%s 越轴（axis %s → %s），但没有 axis_reason" % (pair, p_axis, c_axis))

    # 2) 视线相反
    pe, ce = pc.get("eyeline") or {}, cc.get("eyeline") or {}
    p_sub, c_sub = _s(pe.get("subject")), _s(ce.get("subject"))
    p_tgt, c_tgt = _s(pe.get("target")), _s(ce.get("target"))
    p_dir, c_dir = _s(pe.get("screen_direction")).lower(), _s(ce.get("screen_direction")).lower()
    # 反打：上一镜 A 看 B，这一镜 B 看 A → 视线方向必须相反。
    reverse_pair = p_sub and c_sub and p_tgt and c_tgt and p_sub == c_tgt and p_tgt == c_sub
    if reverse_pair and p_dir and c_dir and p_dir == c_dir and p_dir != "center":
        fails.append("%s 反打视线同向（A 看画面%s，B 也看画面%s），应相反"
                     % (pair, p_dir, c_dir))

    # 3) 运动方向
    p_move = _s((pc.get("action") or {}).get("movement_direction")).lower()
    c_move = _s((cc.get("action") or {}).get("movement_direction")).lower()
    if p_move and c_move and p_move != c_move:
        warns.append("%s 运动方向变化（%s → %s），确认不是人物瞬移" % (pair, p_move, c_move))

    # 4) 动作匹配
    transition = _s(cc.get("transition_from_prev")).lower()
    if transition == "match_action":
        p_end = _s((pc.get("action") or {}).get("end_pose"))
        c_start = _s((cc.get("action") or {}).get("start_pose"))
        if not p_end or not c_start:
            fails.append("%s 声明 match_action，但缺 end_pose/start_pose" % pair)
        elif _norm(p_end) != _norm(c_start):
            warns.append("%s 动作匹配措辞不一致：上一镜末「%s」 vs 本镜首「%s」"
                         % (pair, p_end[:20], c_start[:20]))

    # 5) 道具连续
    p_props = pc.get("props") or {}
    c_props = cc.get("props") or {}
    for name in set(p_props) & set(c_props):
        p_info, c_info = p_props.get(name) or {}, c_props.get(name) or {}
        for key, label in (("hand", "手"), ("position", "位置")):
            pv, cv = _s(p_info.get(key)), _s(c_info.get(key))
            if pv and cv and pv != cv:
                warns.append("%s 道具「%s」%s变化：%s → %s"
                             % (pair, name, label, pv, cv))

    # 6) 光向连续
    p_key = _s((pc.get("light") or {}).get("key_side")).lower()
    c_key = _s((cc.get("light") or {}).get("key_side")).lower()
    if same_scene and continuous and p_key and c_key and p_key != c_key:
        if not _s(cc.get("light_reason")):
            fails.append("%s 主光方向翻转（%s → %s），但没有 light_reason"
                         % (pair, p_key, c_key))

    # 7) 30° 规则
    p_subjects = tuple(sorted(pc.get("subjects") or []))
    c_subjects = tuple(sorted(cc.get("subjects") or []))
    p_size = _s(pc.get("shot_size")).upper()
    c_size = _s(cc.get("shot_size")).upper()
    p_angle = _s(pc.get("camera_angle")).lower()
    c_angle = _s(cc.get("camera_angle")).lower()
    if (p_subjects and p_subjects == c_subjects and p_size and p_size == c_size
            and p_angle and p_angle == c_angle):
        warns.append("%s 同主体 + 同景别 + 同角度 = 跳切风险，至少换一个维度" % pair)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--intents", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        with open(args.intents, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:  # noqa: BLE001
        print("❌ 读取逐镜意图失败：%s" % exc)
        raise SystemExit(1)

    shots = data.get("shots") or []
    fails, warns = [], []
    if not shots:
        fails.append("shots 为空")

    for i, shot in enumerate(shots):
        check_single(shot, i, fails, warns)
    for i in range(1, len(shots)):
        check_pair(shots[i - 1], shots[i], fails, warns)

    payload = {"shots": len(shots), "fails": fails, "warns": warns}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("镜头衔接审计")
        print("=" * 64)
        print("镜头：%d 个 ｜ 相邻对：%d 组" % (len(shots), max(0, len(shots) - 1)))
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 64)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
