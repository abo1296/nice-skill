# -*- coding: utf-8 -*-
"""约束块审计（硬闸门）：声明了 profile，对应短语必须进提示词。

生产稿写法见 references/constraint-blocks.md：
  ## 约束配置
  - default：character_lock, space_lock, no_bgm
  每镜 **exec**：constraints：one_take, physics_real

用法：
  python audit_constraints.py --production ep1-导演生产稿.md --prompts build/prompts.json
退出码：有 FAIL → 1；否则 0。
"""
import argparse
import json
import re

import compile_script_plan as csp
import constraint_profiles as cp


def parse_defaults(text):
    body = csp._section(text, "约束配置")
    for line in body.splitlines():
        m = re.match(r"[-*]?\s*default\s*[:：]\s*(.+)", line.strip())
        if m:
            return cp.normalize(m.group(1))
    return []


def _text(value):
    return value or ""


def check(text, prompts, episode):
    defaults = parse_defaults(text)
    parsed = csp.parse_shots(text)
    shots = parsed[0] if isinstance(parsed, tuple) else parsed

    fails, warns, checked = [], [], 0
    seen = set()
    for s in shots:
        sid = "E%dS%02d" % (episode, s["num"])
        seen.add(sid)
        own = (s.get("exec") or {}).get("constraints", "")
        profiles = cp.normalize(defaults + cp.normalize(own))
        unknown = cp.unknown(profiles)
        if unknown:
            fails.append("%s 未知 constraint profile：%s" % (sid, "、".join(unknown)))
        if not profiles:
            continue
        pr = prompts.get(sid)
        if not pr:
            fails.append("%s 有约束声明，但 prompts.json 里没有这一镜" % sid)
            continue
        checked += 1
        image = _text((pr.get("image_prompt") or {}).get("scene"))
        video = _text((pr.get("video_prompt") or {}).get("action"))
        for profile, phrase, phrase_en in cp.required_phrases_with_en(profiles, "image"):
            if phrase not in image and not (phrase_en and phrase_en in image):
                fails.append("%s [%s] image_prompt.scene 缺约束短语：%s（或英文：%s）"
                             % (sid, profile, phrase, phrase_en or "—"))
        for profile, phrase, phrase_en in cp.required_phrases_with_en(profiles, "video"):
            if phrase not in video and not (phrase_en and phrase_en in video):
                fails.append("%s [%s] video_prompt.action 缺约束短语：%s（或英文：%s）"
                             % (sid, profile, phrase, phrase_en or "—"))

    for sid in prompts:
        if sid not in seen:
            warns.append("prompts.json 有 %s，但生产稿里没有对应镜号（忽略）" % sid)
    return fails, warns, checked


def main():
    ap = argparse.ArgumentParser(description="约束块审计")
    ap.add_argument("--production", required=True)
    ap.add_argument("--prompts", required=True)
    ap.add_argument("--episode", type=int, default=1)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    text = csp._read(args.production)
    prompts = json.load(open(args.prompts, encoding="utf-8-sig"))
    fails, warns, checked = check(text, prompts, args.episode)

    if args.json:
        print(json.dumps({"fails": fails, "warns": warns, "checked": checked},
                         ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("约束块审计")
        print("=" * 64)
        print("有约束声明的镜头:", checked)
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 64)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))

    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
