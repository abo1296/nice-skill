# -*- coding: utf-8 -*-
"""成片级审片（硬闸门）：把整集当作一个观众体验来审，而不是逐镜审。

查六件事：
  1. 镜头顺序与总时长：每镜恰好出现一次，成片时长与账本一致
  2. 首 3 秒：开场必须有信息或声音，不能空镜干等
  3. 信息节奏：任意两处新信息之间不得长时间断供
  4. 台词容量：每镜的台词估算时长必须装得下
  5. 场次切换：换场景的镜头必须标 segment_break
  6. 结尾钩子：最后一镜必须落在最后一个节拍，且故事包有可拍的钩子

用法：
  python audit_episode_cut.py --script-plan build/script_plan.json \
      --story build/story_package.json --ledger build/shot_ledger_story.json \
      [--cut-map cut_map.json] [--video final_cut.mp4] [--json]
退出码：有 FAIL → 1；只有 WARN → 0。

cut_map 格式（可选，剪辑后必给）：
  {"shots": [{"shot_id": "E1S01", "start": 0.0, "end": 9.0}, ...]}
不给时：有 shot_ledger 就按它的成片时长推算，否则退回 script_plan 的生成时长。
script_plan.duration_seconds 是生成素材时长（本地 H3 可能 4s），成片节奏按账本/cut_map 计算。
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess

PUNCT_RE = re.compile(r"[\s，。、“”‘’；：,.;:!?！？…—\-（）()\[\]【】]")
PAUSE_RE = re.compile(r"[，。；：、！？!?…—]")
TERMINAL = "。！？!?…"


def _s(v) -> str:
    return (v or "").strip() if isinstance(v, str) else ""


def spoken_chars(text: str) -> int:
    return len(PUNCT_RE.sub("", text or ""))


def speech_seconds(text: str, rate: float = 5.0, buffer: float = 0.2) -> float:
    """估算台词占用的成片秒数。

    本地 H3 实测 voiced rate 约 5–6 字/秒（S01 10 字/2.3s、S04 9 字/1.6s）；
    分镜剪辑可以把首尾静音裁掉，所以 buffer 取 0.2s，而不是旧版的 0.8s。
    TTS 旁白项目如语速偏慢，用 `--rate 4.0 --buffer 0.8`。
    """
    text = _s(text)
    if not text:
        return 0.0
    chars = spoken_chars(text)
    pauses = len(PAUSE_RE.findall(text)) * 0.4
    return chars / rate + pauses + buffer


def probe_duration(path: str):
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", path],
            capture_output=True, text=True, timeout=60, check=False)
        return float(out.stdout.strip()) if out.stdout.strip() else None
    except Exception:  # noqa: BLE001
        return None


def load_cut_map(path, plan_scenes, final_shots=None):
    if path:
        data = json.load(open(path, encoding="utf-8"))
        rows = data.get("shots") if isinstance(data, dict) else data
        return [{"shot_id": _s(r.get("shot_id")),
                 "start": float(r.get("start") or 0),
                 "end": float(r.get("end") or 0)} for r in (rows or [])]
    out, t = [], 0.0
    source = final_shots or plan_scenes
    for s in source:
        d = float(s.get("duration_seconds") or 0)
        sid = _s(s.get("shot_id") or s.get("scene_id"))
        out.append({"shot_id": sid, "start": round(t, 3), "end": round(t + d, 3)})
        t += d
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script-plan", required=True)
    ap.add_argument("--story", default=None)
    ap.add_argument("--ledger", default=None)
    ap.add_argument("--cut-map", default=None)
    ap.add_argument("--video", default=None)
    ap.add_argument("--hook-seconds", type=float, default=3.0)
    ap.add_argument("--max-info-gap", type=float, default=15.0)
    ap.add_argument("--duration-tolerance", type=float, default=2.0)
    ap.add_argument("--rate", type=float, default=5.0,
                    help="台词字/秒；本地 H3 实测 5–6，TTS 慢语速用 4.0")
    ap.add_argument("--buffer", type=float, default=0.2,
                    help="每镜首尾留白；分镜可裁静音用 0.2，TTS 用 0.8")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    plan = json.load(open(args.script_plan, encoding="utf-8"))
    scenes = plan.get("scenes") or []
    fails, warns = [], []
    if not scenes:
        fails.append("script_plan 没有镜头")
        scenes = []

    shots = {_s(s.get("scene_id")): s for s in scenes}
    order = [_s(s.get("scene_id")) for s in scenes]

    ledger = json.load(open(args.ledger, encoding="utf-8")) if args.ledger else {}
    lshots = ledger.get("shots") or []
    info_by_sid = {}
    if lshots and len(lshots) == len(scenes):
        for s, l in zip(scenes, lshots):
            info_by_sid[_s(s.get("scene_id"))] = l.get("information_points") or []

    # 1) 时长与顺序
    total = 0.0
    for s in scenes:
        sid = _s(s.get("scene_id"))
        try:
            d = float(s.get("duration_seconds") or 0)
        except (TypeError, ValueError):
            d = 0.0
        if d <= 0:
            fails.append("%s 时长非法：%r" % (sid, s.get("duration_seconds")))
        total += d
    if lshots:
        total = sum(float(s.get("duration_seconds") or 0) for s in lshots)

    cut = load_cut_map(args.cut_map, scenes, lshots)
    cut_ids = [c["shot_id"] for c in cut]
    if len(cut_ids) != len(set(cut_ids)):
        fails.append("cut_map 有重复镜头")
    missing = [sid for sid in order if sid not in cut_ids]
    unknown = [sid for sid in cut_ids if sid not in shots]
    if missing:
        fails.append("cut_map 漏镜：%s" % "、".join(missing))
    if unknown:
        fails.append("cut_map 出现 script_plan 里没有的镜头：%s" % "、".join(unknown))
    if not missing and not unknown:
        idx = {sid: i for i, sid in enumerate(order)}
        seq = [idx[sid] for sid in cut_ids if sid in idx]
        if seq != sorted(seq):
            fails.append("cut_map 镜头顺序与 script_plan 不一致")

    cut_total = 0.0
    prev_end = None
    for c in cut:
        if c["end"] <= c["start"]:
            fails.append("%s cut 区间非法：%.2f–%.2f" % (c["shot_id"], c["start"], c["end"]))
        if prev_end is not None:
            if c["start"] < prev_end - 0.05:
                fails.append("%s 与上一镜重叠：%.2f < %.2f" % (c["shot_id"], c["start"], prev_end))
            elif c["start"] - prev_end > 0.5:
                warns.append("剪辑空档 %.2fs（%s 前）" % (c["start"] - prev_end, c["shot_id"]))
        if c["end"] > cut_total:
            cut_total = c["end"]
        prev_end = c["end"]

    if abs(cut_total - total) > args.duration_tolerance:
        fails.append("cut 总长 %.1fs 与镜头账本 %.1fs 偏差超过 %.1fs"
                     % (cut_total, total, args.duration_tolerance))

    cut_durations = {c["shot_id"]: c["end"] - c["start"] for c in cut}

    # 2) 视频实测
    if args.video:
        vd = probe_duration(args.video)
        if vd is None:
            warns.append("读不到视频时长（ffprobe 不可用或文件无效）：%s" % args.video)
        else:
            if vd < total - 0.5:
                fails.append("成片 %.1fs 短于镜头账本 %.1fs，疑似漏镜/截断" % (vd, total))
            elif abs(vd - total) > args.duration_tolerance:
                warns.append("成片 %.1fs 与镜头账本 %.1fs 偏差 %.1fs"
                             % (vd, total, vd - total))

    # 3) 首 3 秒
    if scenes:
        first = scenes[0]
        f_points = info_by_sid.get(_s(first.get("scene_id")), [])
        f_utts = first.get("utterances") or []
        if not f_points and not f_utts:
            fails.append("开场镜 %s 既无信息点也无台词/旁白，前 %.0fs 是空镜"
                         % (_s(first.get("scene_id")), args.hook_seconds))
        if f_utts:
            first_text = "".join(_s(u.get("text")) for u in f_utts)
            if speech_seconds(first_text, args.rate, args.buffer) > 0 and not f_points:
                warns.append("开场镜只有声音没有信息点，钩子可能不够硬")
        if cut_durations.get(_s(first.get("scene_id")), 0) > 12:
            warns.append("开场镜 %.0fs 偏长，前 3 秒钩子容易被稀释"
                         % cut_durations[_s(first.get("scene_id"))])

    # 4) 信息节奏
    events = []
    for c in cut:
        if info_by_sid.get(c["shot_id"]):
            events.append(c["start"])
    if cut:
        events = sorted(set([0.0] + events))
        for a, b in zip(events, events[1:]):
            gap = b - a
            if gap > args.max_info_gap * 2:
                fails.append("信息断供 %.0fs（%.1fs–%.1fs），观众会走神" % (gap, a, b))
            elif gap > args.max_info_gap:
                warns.append("信息间隔 %.0fs（%.1fs–%.1fs），建议补一个信息点"
                             % (gap, a, b))
        if cut_total > 30:
            need = max(1, int(math.ceil(cut_total / args.max_info_gap)))
            if len(events) < need:
                warns.append("全片只有 %d 处信息点，按 %.0fs 一档建议至少 %d 处"
                             % (len(events), args.max_info_gap, need))

    # 5) 台词容量
    for s in scenes:
        sid = _s(s.get("scene_id"))
        d = cut_durations.get(sid, float(s.get("duration_seconds") or 0))
        text = "".join(_s(u.get("text")) for u in (s.get("utterances") or []))
        need = speech_seconds(text, args.rate, args.buffer)
        if need > d:
            fails.append("%s 台词约 %.1fs 装不进 %.0fs" % (sid, need, d))
        elif d > 0 and need > d * 0.9:
            warns.append("%s 台词占 %.0f%%，几乎没有表演余量" % (sid, need / d * 100))

    # 6) 场次切换
    prev_locs = None
    for s in scenes:
        sid = _s(s.get("scene_id"))
        locs = tuple(sorted(_s(x) for x in (s.get("scenes") or [])))
        if prev_locs is not None and locs and prev_locs and locs != prev_locs:
            if not s.get("segment_break"):
                warns.append("%s 换了场景（%s → %s）但没标 segment_break"
                             % (sid, "、".join(prev_locs), "、".join(locs)))
        if locs:
            prev_locs = locs

    # 7) 结尾钩子
    if args.story:
        story = json.load(open(args.story, encoding="utf-8"))
        hook = story.get("hook") or {}
        missing_hook = [k for k in ("expectation", "mechanism", "shootable_break", "next_response")
                        if not _s(hook.get(k))]
        if missing_hook:
            fails.append("故事包 hook 缺字段：%s" % "、".join(missing_hook))
        beats = story.get("beats") or []
        if beats and scenes:
            last_beat = _s((beats[-1] or {}).get("id")) or "B%d" % len(beats)
            if lshots and _s(lshots[-1].get("beat_id")) != last_beat:
                fails.append("最后一镜落在节拍 %s，不是故事最后一个节拍 %s"
                             % (_s(lshots[-1].get("beat_id")), last_beat))

    # 8) 时长单调
    durs = [cut_durations.get(_s(s.get("scene_id")),
                              float(s.get("duration_seconds") or 0)) for s in scenes]
    run = 1
    for i in range(1, len(durs)):
        if abs(durs[i] - durs[i - 1]) <= 0.5:
            run += 1
            if run == 3:
                warns.append("连续 3 镜时长几乎相同（%s 起），剪辑节奏可能发平"
                             % _s(scenes[i - 2].get("scene_id")))
        else:
            run = 1

    payload = {
        "shot_count": len(scenes),
        "total_seconds": round(total, 1),
        "cut_seconds": round(cut_total, 1),
        "video_seconds": probe_duration(args.video) if args.video else None,
        "information_events": len(events) if cut else 0,
        "fails": fails,
        "warns": warns,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 68)
        print("成片级审片（整集观众体验）")
        print("=" * 68)
        print("镜头 %d ｜ 账本 %.1fs ｜ 剪辑 %.1fs ｜ 视频 %s"
              % (len(scenes), total, cut_total,
                 ("%.1fs" % payload["video_seconds"]) if payload["video_seconds"] else "未给"))
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 68)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
