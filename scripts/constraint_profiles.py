# -*- coding: utf-8 -*-
"""约束块定义（单一真相源）。

`compile_prompts.py` 用它生成提示词，`audit_constraints.py` 用它做硬校验。
两边共用同一份短语，避免「文档写一套、代码写另一套」。

target:
  image = 追加进 image_prompt.scene
  video = 追加进 video_prompt.action
  both  = 两边都追加
"""
import re

PROFILES = {
    "character_lock": {
        "label": "人物一致性",
        "target": "both",
        "phrases": [
            "人物外貌、发型、服装与配饰全程保持一致",
            "禁止换脸、复制或分身",
        ],
        "phrases_en": [
            "Keep every character's face, hairstyle, clothing and accessories consistent throughout",
            "No face swapping, duplication or cloned bodies",
        ],
    },
    "prop_lock": {
        "label": "道具连续性",
        "target": "both",
        "phrases": [
            "关键道具不能消失、换手、变形或改变材质",
        ],
        "phrases_en": [
            "Key props must not disappear, change hands, deform or change material",
        ],
    },
    "space_lock": {
        "label": "空间连续性",
        "target": "both",
        "phrases": [
            "背景结构、机位关系与光位保持不变",
        ],
        "phrases_en": [
            "Keep the background structure, camera relationship and lighting positions unchanged",
        ],
    },
    "one_take": {
        "label": "一镜到底",
        "target": "video",
        "phrases": [
            "一镜到底，禁止切镜、跳切、转场与黑场",
        ],
        "phrases_en": [
            "One continuous take; no cuts, jump cuts, transitions or black frames",
        ],
    },
    "lip_sync": {
        "label": "口型同步",
        "target": "video",
        "phrases": [
            "口型与人声逐字同步，不自行配音、不改台词、不重复、不跳拍",
        ],
        "phrases_en": [
            "Lip movements match the spoken audio exactly; do not add or alter dialogue, "
            "repeat lines or skip beats",
        ],
    },
    "no_bgm": {
        "label": "无 BGM",
        "target": "video",
        "phrases": [
            "不要 BGM、字幕或额外台词",
        ],
        "phrases_en": [
            "No BGM, no subtitles and no extra dialogue",
        ],
    },
    "physics_real": {
        "label": "物理写实",
        "target": "video",
        "phrases": [
            "动作具备真实重量、惯性、碰撞反馈与脚底接触",
        ],
        "phrases_en": [
            "Motion has real weight, inertia, collision feedback and firm foot contact",
        ],
    },
    "character_swap": {
        "label": "参考视频换人",
        "target": "video",
        "phrases": [
            "保留原视频的动作、运镜、背景、音乐与卡点，只替换人物",
        ],
        "phrases_en": [
            "Keep the original action, camera movement, background, music and beat; "
            "replace only the characters",
        ],
    },
    "product_lock": {
        "label": "产品一致性",
        "target": "both",
        "phrases": [
            "产品外形、logo、配色、材质与比例不得改变",
        ],
        "phrases_en": [
            "Keep the product's shape, brand colors, material and proportions unchanged",
        ],
    },
}

_SPLIT = re.compile(r"[,，、;；/\s]+")


def normalize(names):
    """把 `one_take, no_bgm` / 列表 / None 统一成去重后的 profile 名列表。"""
    if not names:
        return []
    if isinstance(names, str):
        names = _SPLIT.split(names)
    out = []
    for n in names:
        n = (n or "").strip()
        if n and n not in out:
            out.append(n)
    return out


def unknown(names):
    return [n for n in normalize(names) if n not in PROFILES]


def phrases_for(names, target, lang="zh"):
    """返回指定 target（image/video）应追加的短语，去重保序。

    `lang="en"` 取英文短语（AI 英文提示词 / 英文视频动作路径用）。
    """
    key = "phrases_en" if lang == "en" else "phrases"
    out = []
    for n in normalize(names):
        p = PROFILES.get(n)
        if not p:
            continue
        if p["target"] not in (target, "both"):
            continue
        for phrase in (p.get(key) or []):
            if phrase not in out:
                out.append(phrase)
    return out


def required_phrases(names, target):
    """审计用：[(profile, phrase), ...]，只返回该 target 应出现的中文短语。"""
    out = []
    for n in normalize(names):
        p = PROFILES.get(n)
        if not p:
            continue
        if p["target"] not in (target, "both"):
            continue
        for phrase in p["phrases"]:
            out.append((n, phrase))
    return out


def required_phrases_with_en(names, target):
    """审计用：[(profile, 中文短语, 英文短语), ...]；英文缺失时为空串。"""
    out = []
    for n in normalize(names):
        p = PROFILES.get(n)
        if not p:
            continue
        if p["target"] not in (target, "both"):
            continue
        en = p.get("phrases_en") or []
        for i, phrase in enumerate(p["phrases"]):
            out.append((n, phrase, en[i] if i < len(en) else ""))
    return out


def all_phrases():
    """全部中英文约束短语（审计前剥离用）。"""
    out = []
    for p in PROFILES.values():
        for phrase in list(p["phrases"]) + list(p.get("phrases_en") or []):
            if phrase not in out:
                out.append(phrase)
    return out


def strip_phrases(text):
    """删掉文本里已知的约束短语（长句优先），避免约束词被当成画面内容审计。"""
    for phrase in sorted(all_phrases(), key=len, reverse=True):
        text = (text or "").replace(phrase, "")
    return re.sub(r"[；;]\s*(?=[；;。.])", "", text)
