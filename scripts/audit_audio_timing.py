# -*- coding: utf-8 -*-
"""声音时间轴审计（硬闸门）：台词/旁白/TTS/BGM 是否装得进镜头。

查五件事：
  1. 每镜台词估算时长 ≤ 镜头时长（超过 90% 给 WARN）
  2. 实际 TTS wav（可选 --tts-dir）时长 ≤ 镜头时长；缺文件 → FAIL
  3. 跨镜断句：同一说话人一句话被拆到两镜、前句没有收尾标点 → WARN
  4. BGM 覆盖：BGM 短于全片 → FAIL
  5. 长静默：连续无台词的镜头超过阈值 → WARN

音色绑定不在这里查：ArcReel 的 speech composition / audio versions 已有唯一账本。

用法：
  python audit_audio_timing.py --script-plan build/script_plan.json \
      [--ledger build/shot_ledger_story.json] [--tts-dir <WORK_ROOT>/_voiceout] \
      [--bgm bgm.mp3] [--json]
退出码：有 FAIL → 1；只有 WARN → 0。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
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


def speech_seconds(text: str, rate: float = 4.0, buffer: float = 0.8) -> float:
    text = _s(text)
    if not text:
        return 0.0
    return spoken_chars(text) / rate + len(PAUSE_RE.findall(text)) * 0.4 + buffer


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


def find_tts(tts_dir: str, sid: str):
    if not tts_dir:
        return None
    patterns = [os.path.join(tts_dir, sid + ".wav"),
                os.path.join(tts_dir, sid + "_*.wav"),
                os.path.join(tts_dir, sid + "*.wav")]
    for p in patterns:
        hits = sorted(glob.glob(p))
        if hits:
            return hits[0]
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script-plan", required=True)
    ap.add_argument("--ledger", default=None)
    ap.add_argument("--tts-dir", default=None)
    ap.add_argument("--bgm", default=None)
    ap.add_argument("--rate", type=float, default=4.0)
    ap.add_argument("--allow-missing-tts", action="store_true")
    ap.add_argument("--long-silence", type=float, default=20.0)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    plan = json.load(open(args.script_plan, encoding="utf-8"))
    scenes = plan.get("scenes") or []
    fails, warns = [], []
    if not scenes:
        fails.append("script_plan 没有镜头")

    info_by_sid = {}
    if args.ledger:
        ledger = json.load(open(args.ledger, encoding="utf-8"))
        lshots = ledger.get("shots") or []
        if len(lshots) == len(scenes):
            for s, l in zip(scenes, lshots):
                info_by_sid[_s(s.get("scene_id"))] = l.get("information_points") or []

    total = sum(float(s.get("duration_seconds") or 0) for s in scenes)
    speech_total = 0.0
    voiced = []
    silent_run = 0.0
    prev_last = None

    for s in scenes:
        sid = _s(s.get("scene_id"))
        d = float(s.get("duration_seconds") or 0)
        utts = s.get("utterances") or []
        est = sum(speech_seconds(u.get("text"), args.rate) for u in utts)
        speech_total += est
        voiced.append(bool(utts))

        if est > d:
            fails.append("%s 台词约 %.1fs 装不进 %.0fs" % (sid, est, d))
        elif d > 0 and est > d * 0.9:
            warns.append("%s 台词占 %.0f%%，没有表演余量" % (sid, est / d * 100))

        if args.tts_dir:
            wav = find_tts(args.tts_dir, sid)
            if not wav:
                if not args.allow_missing_tts and utts:
                    fails.append("%s 有台词但没有对应 TTS 文件（%s*.wav）" % (sid, sid))
            else:
                ad = probe_duration(wav)
                if ad is None:
                    warns.append("%s TTS 文件读不到时长：%s" % (sid, wav))
                elif ad > d:
                    fails.append("%s TTS %.1fs 超过镜头 %.0fs（超 %.1fs）"
                                 % (sid, ad, d, ad - d))
                elif ad > d * 0.95:
                    warns.append("%s TTS 占 %.0f%%，几乎没留呼吸" % (sid, ad / d * 100))
                elif ad < max(0.5, est * 0.2):
                    warns.append("%s TTS %.1fs 明显短于估算 %.1fs，检查是否漏句"
                                 % (sid, ad, est))

        # 跨镜断句
        if utts:
            last = utts[-1]
            if prev_last is not None:
                prev_sp = _s(prev_last.get("speaker"))
                cur_sp = _s(last.get("speaker"))
                prev_text = _s(prev_last.get("text"))
                if prev_sp == cur_sp and prev_text and prev_text[-1] not in TERMINAL:
                    warns.append("%s → %s 同一说话人的台词被拆在两句，前句没有收尾标点"
                                 % (_s(prev_last.get("_sid")), sid))
            for u in utts:
                u["_sid"] = sid
            prev_last = last
        else:
            silent_run += d
            if silent_run >= args.long_silence:
                if not info_by_sid.get(sid):
                    warns.append("连续 %.0fs 没台词也没信息点（到 %s）" % (silent_run, sid))
                silent_run = 0.0

    if total > 0:
        ratio = speech_total / total
        if ratio > 0.9:
            warns.append("台词覆盖 %.0f%%，几乎墙对墙，建议留呼吸" % (ratio * 100))
        elif ratio < 0.1 and total > 30:
            warns.append("台词只占 %.0f%%，确认纯视觉段落观众能读懂" % (ratio * 100))

    if args.bgm:
        bd = probe_duration(args.bgm)
        if bd is None:
            warns.append("读不到 BGM 时长：%s" % args.bgm)
        elif total > 0 and bd < total - 0.5:
            fails.append("BGM %.1fs 短于全片 %.1fs，结尾会掉音乐" % (bd, total))
        elif total > 0 and bd > total + 10:
            warns.append("BGM %.1fs 明显长于全片 %.1fs，确认剪辑点" % (bd, total))

    payload = {
        "shot_count": len(scenes),
        "total_seconds": round(total, 1),
        "speech_seconds": round(speech_total, 1),
        "speech_ratio": round(speech_total / total, 3) if total else 0,
        "voiced_shots": sum(1 for v in voiced if v),
        "fails": fails,
        "warns": warns,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 68)
        print("声音时间轴审计")
        print("=" * 68)
        print("镜头 %d ｜ 全片 %.1fs ｜ 台词约 %.1fs（%.0f%%）｜ 有声镜 %d"
              % (len(scenes), total, speech_total,
                 (speech_total / total * 100) if total else 0, payload["voiced_shots"]))
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 68)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
