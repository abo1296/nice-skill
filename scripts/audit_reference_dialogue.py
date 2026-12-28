# -*- coding: utf-8 -*-
"""reference_video 原生对白保留审计（v3.6.80）。

解决的问题：画面字幕闸门只能证明“没有烧字”，不能证明“说话声还在”。
本脚本用本地 Whisper 转写每个 unit 的音轨，与 script_plan 的结构化 dialogue 对账：
  - 视频必须有音轨
  - 转写必须覆盖台词的主要字符（默认 recall ≥ 0.5）
  - 台词为空/转写为空 → FAIL

依赖：`whisper` 在 WanGP 解释器里（脚本会自动切过去）。
用法：
  python audit_reference_dialogue.py --project <项目目录> [--model small] [--json]
退出码：有 FAIL → 1；非 reference_video → 0（N/A）。
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import tempfile

PUNCT_RE = re.compile(r"[\s，。！？；：、…—,.!?;:\"'“”‘’（）()《》【】\[\]-]+")

# 分镜说明被模型念出来的痕迹：这些词只该出现在提示词里，不该出现在台词里。
DIRECTION_HINTS = ("镜头", "画面", "画外", "特写", "推近", "拉远",
                   "嘴唇闭合", "不说话", "这一段", "这段", "这一场")
# 时间/场次标签（“深夜”“傍晚”）常被 H3 当台词念；只看转写开头，
# 避免把台词里合法的“下午四点半”误判。
TIME_WORDS = ("清晨", "白天", "傍晚", "深夜", "夜晚", "凌晨", "中午", "下午", "晚上", "早上")


def _load(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def _units(project, plan_path=None):
    """优先读 --script-plan；否则按官方 plan → 正式脚本 回退。

    官方 script_plan 往往没有结构化 dialogue（台词只存在正文里），此时
    会 WARN“无法核对”。审计用 plan（如 build/reference_units_audit.json）
    带 dialogue 时用 --script-plan 指过去。
    """
    if plan_path:
        if not os.path.isfile(plan_path):
            raise SystemExit("script plan not found: " + plan_path)
        return _load(plan_path).get("units") or []
    plan = os.path.join(project, "drafts", "episode_1", "script_plan_reference_units.json")
    if os.path.isfile(plan):
        return _load(plan).get("units") or []
    script = os.path.join(project, "scripts", "episode_1.json")
    if os.path.isfile(script):
        return _load(script).get("video_units") or []
    return []


def _norm(text):
    return PUNCT_RE.sub("", str(text or ""))


def _has_audio(path):
    try:
        p = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a",
             "-show_entries", "stream=index", "-of", "csv=p=0", path],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        return bool(p.stdout.strip())
    except Exception:  # noqa: BLE001
        return False


def _extract_wav(video, out_wav):
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", video,
           "-vn", "-ac", "1", "-ar", "16000", out_wav]
    subprocess.run(cmd, check=True, timeout=180)


def _recall(expected, transcript):
    if not expected:
        return 0.0
    matcher = difflib.SequenceMatcher(None, expected, transcript, autojunk=False)
    matched = sum(block.size for block in matcher.get_matching_blocks())
    return matched / float(len(expected))


def _extra_ratio(expected, transcript):
    """转写里“不是台词”的字符占比。recall 只查漏念，这里查多念。"""
    if not transcript:
        return 0.0
    matcher = difflib.SequenceMatcher(None, expected, transcript, autojunk=False)
    matched = sum(block.size for block in matcher.get_matching_blocks())
    return 1.0 - matched / float(len(transcript))


def _spoken_hints(expected, transcript):
    """转写里出现的分镜/场次用语（且台词里没有）→ 模型把说明念出来了。"""
    hits = [w for w in DIRECTION_HINTS if w in transcript and w not in expected]
    head = transcript[:4]
    hits += [w for w in TIME_WORDS if head.startswith(w) and w not in expected]
    return sorted(set(hits))


def _ensure_whisper():
    try:
        import whisper  # noqa: F401
        return
    except ImportError:
        pass
    wan = os.environ.get("WANGP_PYTHON") or os.path.join(os.environ.get("WANGP_ROOT", os.path.join(os.path.expanduser("~"), "WanGP")), "env_venv", "Scripts", "python.exe")
    if os.path.isfile(wan) and os.path.realpath(sys.executable) != os.path.realpath(wan):
        os.execv(wan, [wan, os.path.abspath(__file__)] + sys.argv[1:])
    raise SystemExit("❌ 找不到 whisper；请用 <WANGP_ROOT>\\env_venv\\Scripts\\python.exe 运行")


def main():
    ap = argparse.ArgumentParser(description="reference_video 原生对白保留审计")
    ap.add_argument("--project", required=True)
    ap.add_argument("--script-plan", default=None,
                    help="带结构化 dialogue 的 plan（如 build/reference_units_audit.json）")
    ap.add_argument("--units", default=None,
                    help="只查这些 unit，逗号分隔（如 E1U01）")
    ap.add_argument("--model", default="small", help="Whisper 模型（默认 small）")
    ap.add_argument("--min-recall", type=float, default=0.5,
                    help="台词字符召回下限（默认 0.5，容忍同音误写）")
    ap.add_argument("--max-extra", type=float, default=0.45,
                    help="转写里非台词字符占比上限（默认 0.45；超过即疑似念了分镜说明）")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    project_json = _load(os.path.join(args.project, "project.json"))
    if project_json.get("generation_mode") != "reference_video":
        print("N/A：不是 reference_video 项目")
        return 0

    _ensure_whisper()
    import whisper

    units = _units(args.project, args.script_plan)
    if args.units:
        wanted = {x.strip() for x in args.units.split(",") if x.strip()}
        units = [u for u in units if str(u.get("unit_id")) in wanted]
    model = whisper.load_model(args.model)
    fails, warns, items = [], [], []

    for idx, unit in enumerate(units, 1):
        uid = unit.get("unit_id") or "E1U%02d" % idx
        video = os.path.join(args.project, "reference_videos", uid + ".mp4")
        rec = {"unit_id": uid, "video": video, "fails": [], "warns": []}
        expected = _norm("".join(str(d.get("line") or "")
                                 for d in (unit.get("dialogue") or [])
                                 if isinstance(d, dict)))
        rec["expected_chars"] = len(expected)

        if not os.path.isfile(video):
            rec["fails"].append("缺成片")
        elif not _has_audio(video):
            rec["fails"].append("视频没有音轨（原生对白丢失）")
        elif not expected:
            rec["warns"].append("script_plan 没有结构化 dialogue，无法核对台词")
        else:
            with tempfile.TemporaryDirectory() as tmp:
                wav = os.path.join(tmp, uid + ".wav")
                _extract_wav(video, wav)
                result = model.transcribe(wav, language="zh", fp16=False)
            transcript = _norm(result.get("text"))
            rec["transcript"] = transcript
            rec["transcript_chars"] = len(transcript)
            recall = _recall(expected, transcript)
            rec["recall"] = round(recall, 3)
            extra = _extra_ratio(expected, transcript)
            rec["extra_ratio"] = round(extra, 3)
            hints = _spoken_hints(expected, transcript)
            if hints:
                rec["spoken_hints"] = hints
                rec["fails"].append(
                    "模型把分镜说明念出来了（%s）：转写「%s」"
                    % ("、".join(hints), transcript[:80]))
            elif extra > args.max_extra:
                rec["fails"].append(
                    "转写多余内容 %.0f%% > %.0f%%（疑似念了画面说明）：转写「%s」"
                    % (extra * 100, args.max_extra * 100, transcript[:80]))
            if not transcript:
                rec["fails"].append("音轨转写为空（没有可辨认对白）")
            elif recall < args.min_recall:
                rec["fails"].append(
                    "对白召回 %.0f%% < %.0f%%：转写「%s」"
                    % (recall * 100, args.min_recall * 100, transcript[:80]))

        if rec["fails"]:
            fails.extend("%s：%s" % (uid, x) for x in rec["fails"])
        if rec["warns"]:
            warns.extend("%s：%s" % (uid, x) for x in rec["warns"])
        items.append(rec)

    payload = {
        "project": args.project,
        "model": args.model,
        "min_recall": args.min_recall,
        "max_extra": args.max_extra,
        "fails": fails,
        "warns": warns,
        "items": items,
    }
    out = args.out or os.path.join(args.project, "build", "reference_dialogue_report.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("reference_video 原生对白保留审计")
        print("=" * 64)
        for r in items:
            status = "FAIL" if r["fails"] else "PASS"
            print("  %-8s %-4s recall=%s extra=%s" % (
                r["unit_id"], status,
                ("%.0f%%" % (r.get("recall", 0) * 100)) if "recall" in r else "-",
                ("%.0f%%" % (r.get("extra_ratio", 0) * 100)) if "extra_ratio" in r else "-"))
            for x in r["fails"]:
                print("      ❌", x)
            for x in r["warns"]:
                print("      ⚠️", x)
        print("结果：%d unit，%d FAIL，%d WARN" % (len(items), len(fails), len(warns)))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
