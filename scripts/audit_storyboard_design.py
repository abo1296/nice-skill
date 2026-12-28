# -*- coding: utf-8 -*-
"""分镜设计硬闸门：参考图绑定 / 视线轴线 / 文字诱导词。

三类 FAIL（2026-10-30 真实事故）：
  1. 画面里出现了角色名，但 characters_in_scene 没挂他 → 模型自己编人
     （S02 过肩镜前景“老赵”被画成年轻黑发男人）。
  2. 人物镜没有视线/轴线，或写成“看镜头” → 说话对着镜头，不对人。
  3. 正向画面里点名“文字/字幕/招牌/包装/标签/logo/水印” → 诱导烧字/品牌 logo。

用法：
  python scripts/audit_storyboard_design.py \
      --prompts build/prompts.json --script-plan build/script_plan.json \
      --project-json <ArcReel 项目>/project.json
退出码：有 FAIL → 1。
"""
from __future__ import annotations

import argparse
import json
import os
import re

import constraint_profiles as cp

TEXT_WORDS = ("文字", "字幕", "招牌", "标签", "logo", "Logo", "水印")
# 英文提示词里点名这些词同样会诱导烧字；`texture` 不会命中（\b 边界）。
TEXT_WORDS_EN = re.compile(
    r"\b(?:texts?|signs?|signage|labels?|captions?|logos?|watermarks?)\b", re.I)
NEG = ("无", "没有", "避免", "不出现", "不得", "不要", "禁止", "不看",
       "不面对", "不直视", "不正对", "不", "not", "never", "without", "avoid")
EYE_BAD = ("看镜头", "面对镜头", "直视镜头", "正对镜头")
EYE_BAD_EN = ("looking at the camera", "look at the camera", "facing the camera",
              "looking into the camera", "direct eye contact")
EYE_GOOD = ("视线", "看向", "看着", "相对", "侧身", "侧对")
EYE_GOOD_EN = ("looking at", "looks at", "looking off-screen", "looking off screen",
               "in profile", "facing each other")
AXIS = ("不看镜头", "侧身", "侧对", "相对")
AXIS_EN = ("not at the camera", "in profile", "facing each other",
           "on one side of the axis")


def _load(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def _negated(text, idx):
    """否定只在本分句内生效：跨逗号/分号的「不看镜头，…有招牌」不算否定。"""
    prefix = text[max(0, idx - 12):idx]
    cut = max(prefix.rfind(p) for p in "，,。；;、\n")
    if cut >= 0:
        prefix = prefix[cut + 1:]
    prefix = prefix.lower()
    return any(n in prefix for n in NEG)


def _bad_hits(text, words):
    """命中且未被否定的词。`不看镜头` 不应算 `看镜头`。"""
    out = []
    for word in words:
        start = 0
        while True:
            idx = text.find(word, start)
            if idx < 0:
                break
            if not _negated(text, idx):
                out.append(word)
                break
            start = idx + len(word)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="分镜设计硬闸门")
    ap.add_argument("--prompts", required=True)
    ap.add_argument("--script-plan", required=True)
    ap.add_argument("--project-json", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    for path in (args.prompts, args.script_plan, args.project_json):
        if not os.path.isfile(path):
            print("❌ 缺输入：%s" % path)
            return 2
    prompts = _load(args.prompts)
    plan = _load(args.script_plan)
    project = _load(args.project_json)
    names = [str(x) for x in (project.get("characters") or {}) if str(x).strip()]

    fails = []
    for scene in plan.get("scenes") or []:
        sid = scene.get("scene_id") or ""
        pr = prompts.get(sid)
        if not pr:
            continue
        raw_text = ((pr.get("image_prompt") or {}).get("scene") or "")
        # 约束短语是系统追加的，不参与画面内容审计（否则英文约束里的 subtitle/logo 会误报）
        text = cp.strip_phrases(raw_text)
        if "@[" in raw_text:
            fails.append("%s scene 残留 @[角色] 锚点——必须由编译器转纯名字"
                         "（ArcReel 会渲染成「图N」，本地生图会当分格）" % sid)
        chars = [c for c in (scene.get("characters_in_scene") or [])
                 if str(c).strip() not in ("—", "-", "无")]

        # LibTV AI 英文提示词列：scene 必须是以英文为主的描述。
        probe = text
        for n in chars:
            probe = probe.replace(n, " ")
        latin = len(re.findall(r"[A-Za-z]", probe))
        cjk = len(re.findall(r"[\u4e00-\u9fff]", probe))
        if latin < 12 or cjk > 8:
            fails.append("%s image_prompt.scene 不是英文 AI 提示词（Latin %d / 中文 %d）"
                         "——在生产稿 exec 写 ai_prompt_en" % (sid, latin, cjk))

        mentioned = [n for n in names if n in text]
        missing = [n for n in mentioned if n not in chars]
        if missing:
            fails.append("%s 画面点名了「%s」，但 characters_in_scene 没挂参考图"
                         % (sid, "、".join(missing)))
        if chars and not any(n in text for n in chars):
            fails.append("%s characters_in_scene 有「%s」，画面正文却没点名"
                         % (sid, "、".join(chars)))

        if chars:
            bad = _bad_hits(text, EYE_BAD) + _bad_hits(text, EYE_BAD_EN)
            if bad:
                fails.append("%s 人物看镜头（%s）——必须看对方或画外"
                             % (sid, "、".join(bad)))
            has_eye = any(w in text for w in EYE_GOOD) or any(
                w in text for w in EYE_GOOD_EN)
            if not has_eye:
                fails.append("%s 缺视线落点（视线/看向/看着/looking at/in profile）" % sid)
            has_axis = any(w in text for w in AXIS) or any(
                w in text for w in AXIS_EN)
            if not has_axis:
                fails.append("%s 缺轴线/不看镜头（不看镜头/侧身/侧对/not at the camera）"
                             % sid)

        for word in TEXT_WORDS:
            start = 0
            while True:
                idx = text.find(word, start)
                if idx < 0:
                    break
                if not _negated(text, idx):
                    fails.append("%s 正向画面点名了文字类词「%s」——会诱导烧字"
                                 % (sid, word))
                    break
                start = idx + len(word)
        m = TEXT_WORDS_EN.search(text)
        if m:
            fails.append("%s 正向画面点名了文字类词「%s」——会诱导烧字"
                         % (sid, m.group(0)))

    payload = {"prompts": args.prompts, "fails": fails}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("分镜设计硬闸门（参考图 / 视线 / 文字诱导）")
        print("=" * 64)
        for f in fails:
            print("  ❌", f)
        print("-" * 64)
        print("结果：%d 项 FAIL" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
