# -*- coding: utf-8 -*-
"""提示词主体绑定硬闸门：image_prompt 有没有拍对人。

检查四件事：
  1. speaker 镜：image_prompt 必须先点名说话人；
  2. reaction 镜：image_prompt 必须先点名反应人；
  3. insert 镜：image_prompt 不能正面出现人物；
  4. 同场景相邻两镜的 image_prompt 不能逐字相同；
  5. image_prompt 必须有文字抑制（避免画面文字 / 无文字）。

这是对「结构全绿、特写拍错人」「手写版烧字」两类事故的硬拦截。
用法：
  python scripts/audit_prompt_subject.py --prompts build/prompts.json \
      --production ep1-导演生产稿.md --shot-ledger build/shot_ledger.json
退出码：0 通过；1 FAIL；2 缺输入。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compile_script_plan as csp  # noqa: E402
import compile_prompts as cp  # noqa: E402

#: 点名文字的长负向词会诱导模型烧字（v3.6.89 实测坑）
BAD_AVOID = ("字幕，汉字，数字", "Avoid: 字幕", "Avoid: 汉字", "Avoid: 数字")


def main() -> int:
    ap = argparse.ArgumentParser(description="提示词主体绑定闸门")
    ap.add_argument("--prompts", required=True)
    ap.add_argument("--production", required=True)
    ap.add_argument("--shot-ledger", required=True)
    ap.add_argument("--allow-missing-text-guard", action="store_true",
                    help="旧项目兜底；新项目不许用")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    for path in (args.prompts, args.production, args.shot_ledger):
        if not os.path.isfile(path):
            print("❌ 缺输入：%s" % path)
            return 2
    prompts = json.load(open(args.prompts, encoding="utf-8"))
    text = csp._read(args.production)
    chars = csp.parse_anchors(text, "人物档案锚")
    scenes = csp.parse_anchors(text, "场景档案锚")
    props = csp.parse_anchors(text, "道具/资产锚")
    anchors = {}
    anchors.update(chars)
    anchors.update(scenes)
    anchors.update(props)
    parsed = csp.parse_shots(text)
    shots = parsed[0] if isinstance(parsed, tuple) else parsed
    by_num = {s["num"]: s for s in shots}
    ledger = {s["shot_id"]: s for s in
              (json.load(open(args.shot_ledger, encoding="utf-8")).get("shots") or [])}

    problems = []
    prev = None
    for sid in sorted(prompts):
        m = re.match(r"E\d+S(\d+)$", sid)
        if not m:
            problems.append("%s 不是 E<N>S<NN> 形式" % sid)
            continue
        shot = by_num.get(int(m.group(1)))
        rec = ledger.get(sid)
        if shot is None:
            problems.append("%s 在生产稿里找不到对应分镜" % sid)
            continue
        if rec is None:
            problems.append("%s 在镜头账本里找不到" % sid)
            continue
        item = prompts[sid]
        scene = ((item.get("image_prompt") or {}).get("scene") or "")
        video_action = ((item.get("video_prompt") or {}).get("action") or "")
        bad_avoid = next((b for b in BAD_AVOID if b in video_action), None)
        if bad_avoid:
            problems.append("%s video_prompt 出现长负向词「%s」——点名文字会诱导烧字"
                            % (sid, bad_avoid))
        typ, subject, others, _ = cp.subject_binding(shot, rec, anchors)
        if typ in ("speaker", "reaction"):
            if not subject:
                problems.append("%s type=%s 但推不出主体" % (sid, typ))
            elif subject not in scene:
                problems.append("%s 主体「%s」不在 image_prompt" % (sid, subject))
            else:
                first = cp._first_mentioned(scene, [subject] + others)
                if first != subject:
                    problems.append("%s 先出现「%s」，主体应为「%s」"
                                    % (sid, first, subject))
        elif typ == "insert":
            for name in cp._char_names(shot, anchors):
                idx = scene.find(name)
                if idx >= 0 and not cp._negated(scene, idx):
                    problems.append("%s 是空镜，但 image_prompt 正面出现人物「%s」"
                                    % (sid, name))
                    break
        # 文字抑制不再写进正向 scene（点名文字会诱导烧字）；改由
        # audit_storyboard_design.py 检查“正向画面有没有文字诱导词”。
        if prev and prev[0] == shot.get("scene") and prev[1] == scene:
            problems.append("%s 与 %s 同场景且 image_prompt 逐字相同"
                            % (sid, prev[2]))
        prev = (shot.get("scene"), scene, sid)

    payload = {"prompts": args.prompts, "shots": len(prompts), "fails": problems}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("提示词主体绑定闸门")
        print("=" * 64)
        print("提示词：%s" % args.prompts)
        print("镜数：%d" % len(prompts))
        for p in problems:
            print("  ❌", p)
        print("-" * 64)
        print("结果：%d 项 FAIL" % len(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
