# -*- coding: utf-8 -*-
"""FL2VA 分镜视频动作硬闸门：action 必须是英文。

本地 H3（fl2va）会把中文 Action 当剧本念出来；没台词的镜头还会烧成字幕。
因此分镜生视频项目的 `video_prompt.action` 必须是英文（中文只放在 utterances 台词里）。

用法：
  python scripts/audit_fl2va_action.py --prompts build/prompts.json
退出码：有 FAIL → 1。
"""
from __future__ import annotations

import argparse
import json
import os
import re

import constraint_profiles as cp

CJK = re.compile(r"[\u4e00-\u9fff]")
TEXT_PRIMING = ("文字", "字幕", "招牌", "标签", "logo", "Logo", "水印")
TEXT_PRIMING_EN = re.compile(
    r"\b(?:texts?|signs?|signage|labels?|captions?|logos?|watermarks?)\b", re.I)
AVOID = re.compile(r"\bavoid\s*:", re.I)


def main() -> int:
    ap = argparse.ArgumentParser(description="FL2VA 动作英文硬闸门")
    ap.add_argument("--prompts", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if not os.path.isfile(args.prompts):
        print("❌ 缺输入：%s" % args.prompts)
        return 2
    prompts = json.load(open(args.prompts, encoding="utf-8"))
    fails = []
    for sid in sorted(prompts):
        vp = prompts[sid].get("video_prompt") or {}
        # 约束短语是系统追加的，剥掉再查（英文约束里可能出现 subtitles 等词）
        action = cp.strip_phrases((vp.get("action") or "").strip())
        if not action:
            fails.append("%s video_prompt.action 为空" % sid)
            continue
        if "@[" in action:
            fails.append("%s action 残留 @[角色] 锚点——改成英文名字" % sid)
        if CJK.search(action):
            fails.append("%s action 含中文——H3 会念出来；改成英文 action_en，"
                         "角色名也不要带 `(中文)`" % sid)
        if AVOID.search(action):
            fails.append("%s action 内嵌 Avoid 行——删掉，渲染器会统一加" % sid)
        hit = next((w for w in TEXT_PRIMING if w in action), None)
        if hit:
            fails.append("%s action 点名文字类词「%s」——会诱导烧字" % (sid, hit))
        m = TEXT_PRIMING_EN.search(action)
        if m:
            fails.append("%s action 点名文字类词「%s」——会诱导烧字"
                         % (sid, m.group(0)))
    payload = {"prompts": args.prompts, "fails": fails}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("FL2VA 分镜动作硬闸门（英文 / 无内嵌 Avoid / 无文字诱导）")
        print("=" * 64)
        for f in fails:
            print("  ❌", f)
        print("-" * 64)
        print("结果：%d 项 FAIL" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
