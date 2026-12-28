# -*- coding: utf-8 -*-
"""视频文字烧录 / 复杂动作 / 文字类道具的风险预检（v3.6.47）。

背景：reborn-revenge-v4 的 E1S18/E1S19 被 H3 把 action 里的动作描述直接渲染成
画面文字，直到最终审计才发现。这个脚本在批量出视频之前给每个镜头打分：

  - action 里的台词/说话动词、时间码多段、文字类道具（身份证/手机/照片/屏幕…）
  - 动作顺序词、第三人称动作密度、缺少“文字/字幕”负向约束
  - 参考图过多、时长过长

high 风险 → 建议先跑 1 条试片；medium → 人工看一眼提示词；low → 正常。

用法：
  python check_video_risks.py --prompts build/prompts.json \
      --script-plan build/script_plan.json --out build/video_risk_report.json
退出码：0 正常；--fail-on-high 且存在 high → 1。
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

TEXT_PROPS = ("身份证", "手机", "手机屏幕", "照片", "屏幕", "日历", "招牌",
              "书页", "信件", "纸张", "纸片", "文件", "证书")
# 负向约束里被逐一点名的“带字表面”（v3.6.89 实测高诱导）。
SURFACE_WORDS = ("垃圾桶", "墙面", "门牌", "包装", "外墙", "地面", "桌面")
SPEECH_RE = re.compile(r"说|问|回答|追问|喊|念|开口|告诉|叫|回应|低语|说道|问道|答道")
SEQ_RE = re.compile(r"先|然后|接着|最后|又|再|同时")
TIMECODE_RE = re.compile(r"\d+\s*[-–~至]\s*\d+\s*s\s*[：:]?", re.I)
NEG_TEXT_RE = re.compile(r"文字|字幕")
SUBTITLE_TAG_RE = re.compile(r"<d>|</d>|\(S\d+\)", re.I)
# ArcReel 原生台词记号 @[角色]{台词} 是允许的（shim 会翻成纯散文再下发）；
# 只有「裸 {画外音}」才会被 H3 连台词一起画到画面上。
NATIVE_MARK_RE = re.compile(r"@\[[^\]]+\]\{[^}]*\}")
BARE_BRACE_RE = re.compile(r"\{[^}]*\}")


def _load(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def _text(v):
    return v if isinstance(v, str) else ""


def _prompt_text(item):
    """返回 (scene, action, 完整文本)。"""
    if not isinstance(item, dict):
        return str(item or ""), "", str(item or "")
    image = item.get("image_prompt")
    video = item.get("video_prompt")
    if isinstance(image, dict):
        scene = image.get("scene") or ""
        comp = image.get("composition") or {}
        scene_full = scene + " " + " ".join(str(comp.get(k) or "") for k in ("shot_type", "lighting", "ambiance"))
    else:
        scene = image if isinstance(image, str) else ""
        scene_full = scene
    if isinstance(video, dict):
        action = video.get("action") or ""
    else:
        action = video if isinstance(video, str) else ""
    return scene_full, action, scene_full + "\n" + action


def _script_index(script_plan):
    out = {}
    for sc in (script_plan or {}).get("scenes") or []:
        sid = sc.get("scene_id") or sc.get("shot_id")
        if sid:
            out[str(sid)] = sc
    return out


def analyze(prompts, script_plan=None, units=None):
    """返回 {unit: {risk, score, reasons, test_recommended}}。"""
    sidx = _script_index(script_plan or {})
    result = {}
    for unit, item in (prompts or {}).items():
        unit = str(unit)
        if units and unit not in units:
            continue
        scene, action, full = _prompt_text(item)
        action_text = TIMECODE_RE.sub("", action).split("Avoid")[0].strip()  # 去时间码 + Avoid 行
        sc = sidx.get(unit) or {}
        props = [str(x) for x in (sc.get("props") or [])]
        duration = float(sc.get("duration_seconds") or 0)
        reasons = []
        score = 0

        def add(code, weight, detail):
            nonlocal score
            score += weight
            reasons.append({"code": code, "weight": weight, "detail": detail})

        if len(action) > 280:
            add("action_long", 1, "action %d 字，H3 容易把长段动作当文本" % len(action))

        tc = len(TIMECODE_RE.findall(action))
        if tc >= 3:
            add("timecode_heavy", 2, "%d 段时间码动作，逐句文本风险高" % tc)
        elif tc == 2:
            add("timecode_multi", 1, "2 段时间码动作")

        speech = SPEECH_RE.findall(action_text)
        if len(speech) >= 2:
            add("speech_verbs", 3, "说话动词 %d 个：%s" % (len(speech), "、".join(sorted(set(speech)))))
        elif speech:
            add("speech_verb", 2, "出现说话动词：%s" % "、".join(sorted(set(speech))))

        if SUBTITLE_TAG_RE.search(full):
            add("subtitle_tag", 4, "出现 H3 对白/字幕标签 <d>/(Sx)，会烧画面字幕")

        if BARE_BRACE_RE.search(NATIVE_MARK_RE.sub("", full)):
            add("speech_mark", 4,
                "出现裸花括号记号（{画外音}），本地 H3 会烧画面字幕；"
                "无归属旁白不要进视频正文（原生 @[角色]{台词} 是允许的）")

        if re.search(r"[“\"][^”\"]{2,}[”\"]", action_text) or re.search(r"[：:]\s*[^\s，。；]", action_text):
            add("quoted_text", 2, "action 出现引号/冒号文本，容易被画成字")

        text_props = [p for p in props if any(k in p for k in TEXT_PROPS)]
        text_props += [k for k in TEXT_PROPS if k in scene and k not in " ".join(text_props)]
        if text_props:
            add("text_props", 1, "文字类道具：%s" % "、".join(sorted(set(text_props))[:5]))
            if any(k in action for k in text_props):
                add("text_props_in_action", 1, "动作里直接操作文字类道具")

        if len(SEQ_RE.findall(action_text)) >= 2:
            add("sequential", 1, "动作顺序词多，接近逐句脚本")

        if action and not NEG_TEXT_RE.search(full):
            add("missing_negative_text", 1, "提示词没有“文字/字幕”负向约束")

        # 负向约束逐个点名带字表面 → 实测把整条片诱导成字幕版（2026-10-22 E1U01 v1→v2）：
        # v1 不点名（零字幕）；v2 追加「垃圾桶、墙面、门牌和包装也必须是纯色无字」后每句台词都烧字幕。
        surface_hits = [w for w in SURFACE_WORDS if w in full]
        if len(surface_hits) >= 2 and re.search(r"无字|纯色|不得出现", full):
            add("surface_text_list", 4,
                "负向约束逐个点名带字表面（%s），实测会诱导整条片烧字幕；"
                "只保留「所有牌子必须是空白木板」一句，表面用画面动作绕开"
                % "、".join(surface_hits))

        refs = item.get("reference_plan") or {}
        if isinstance(refs, dict) and (refs.get("level") == "heavy" or len(refs.get("refs") or []) >= 6):
            add("heavy_refs", 1, "参考图 ≥6 或 heavy，模型更容易把参考图里的字带进来")

        if duration >= 10:
            add("long_duration", 1, "单镜 %.0fs，长镜文字漂移概率更高" % duration)

        if len(re.findall(r"她|他", action_text)) >= 3:
            add("third_person_dense", 1, "第三人称动作密度高")

        if score >= 6:
            risk = "high"
        elif score >= 3:
            risk = "medium"
        else:
            risk = "low"
        result[unit] = {
            "risk": risk,
            "score": score,
            "reasons": reasons,
            "test_recommended": risk == "high",
            "duration_seconds": duration,
        }
    return result


def summarize(units):
    counts = {"high": 0, "medium": 0, "low": 0}
    for v in units.values():
        counts[v["risk"]] += 1
    return {"counts": counts, "high_units": [k for k, v in units.items() if v["risk"] == "high"]}


def main():
    ap = argparse.ArgumentParser(description="视频文字烧录/复杂动作风险预检")
    ap.add_argument("--prompts", required=True)
    ap.add_argument("--script-plan", default=None)
    ap.add_argument("--units", default=None, help="逗号分隔；省略=全部")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--fail-on-high", action="store_true")
    args = ap.parse_args()

    prompts = _load(args.prompts)
    script_plan = _load(args.script_plan) if args.script_plan else {}
    units = {u.strip() for u in args.units.split(",") if u.strip()} if args.units else None
    result = analyze(prompts, script_plan, units)
    summary = summarize(result)
    payload = {"prompts": args.prompts, "script_plan": args.script_plan,
               "units": result, "summary": summary}

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 68)
        print("视频风险预检")
        print("=" * 68)
        print("high %d ｜ medium %d ｜ low %d"
              % (summary["counts"]["high"], summary["counts"]["medium"], summary["counts"]["low"]))
        for unit, v in sorted(result.items()):
            if v["risk"] == "low":
                continue
            print("  %-7s %-6s score=%-2s  %s" % (
                unit, v["risk"], v["score"],
                "；".join(r["detail"] for r in v["reasons"])[:160]))
        if summary["high_units"]:
            print("\n建议先试片：%s" % ", ".join(summary["high_units"]))
        print("-" * 68)
        print("结果：%d high / %d medium / %d low"
              % (summary["counts"]["high"], summary["counts"]["medium"], summary["counts"]["low"]))
        if args.out:
            print("报告：%s" % args.out)

    if args.fail_on_high and summary["counts"]["high"]:
        raise SystemExit(1)
    raise SystemExit(0)


if __name__ == "__main__":
    main()
