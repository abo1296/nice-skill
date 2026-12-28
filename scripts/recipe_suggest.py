# -*- coding: utf-8 -*-
"""配方推荐器（v3.6.62）。

输入一句镜头意图，输出 Top N 配方 + 推荐理由；**不自动改稿**。

用法：
  python recipe_suggest.py --text "两人隔案对峙，女主把婚书拍在桌上"
  python recipe_suggest.py --text "产品特写，手指点开运动模式" --layer atomic --top 5
  python recipe_suggest.py --text "开场打脸" --layer combo
  python recipe_suggest.py --text "古风情绪片" --layer project

评分：
  - 标签命中：+5/个；口语同义词命中：+2/个
  - 名称整词出现在意图里：+4
  - 用配方词表做最长匹配分词，分词重叠：+0.8/个
  - 字符 bigram 兜底：+0.25/个
  - 已验证：+1（只在内容分 >0 时加）
"""
from __future__ import annotations

import argparse
import io
import json
import re
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / "references" / "recipe-library"
FILES = [
    ("atomic", "shot_recipes.json"),
    ("combo", "combo_recipes.json"),
    ("project", "project_recipes.json"),
]
PUNCT = re.compile(r"[\s，。；、：！？,.;:!?\"'“”‘’（）()《》\[\]【】]+")

# 口语 → 配方标签。值必须能在配方 tags 里找到才有意义。
ALIASES = {
    "打脸": ["反转", "冲突", "爽点", "打脸"],
    "爽": ["爽点", "反转"],
    "吵架": ["对峙", "冲突", "爆发"],
    "争执": ["对峙", "冲突"],
    "谈判": ["谈判", "拉扯", "条件", "交易"],
    "威胁": ["威胁", "压迫"],
    "古装": ["古风", "年代", "短剧"],
    "古风": ["古风", "年代"],
    "产品": ["产品", "演示", "功能", "广告"],
    "广告": ["广告", "TVC", "产品"],
    "美食": ["美食", "食物"],
    "吃货": ["美食", "食物"],
    "回忆": ["回忆", "闪回", "记忆"],
    "打斗": ["打斗", "动作", "武器"],
    "哭": ["哭", "眼泪", "情绪"],
    "眼神": ["眼神", "近景", "特写"],
    "手机": ["手机", "竖屏", "屏录"],
    "监控": ["监控"],
    "宠物": ["宠物", "动物"],
    "一镜到底": ["长镜", "一镜到底", "连贯"],
    "转场": ["转场", "遮挡", "匹配"],
    "卡点": ["卡点", "节奏", "MV"],
    "空镜": ["空镜", "静物", "环境"],
    "分屏": ["分屏", "合成"],
    "换人": ["换人", "一致性"],
    "群像": ["群像", "群众"],
    "产品演示": ["产品", "演示", "功能"],
}

# 通用词：配方标签不全时，至少能把「两人/画面/情绪」这类词切出来。
COMMON_WORDS = {
    "两人", "三人", "众人", "单人", "双人", "人物", "角色", "主角", "女主", "男主",
    "对手", "宾客", "群众", "群像", "画面", "镜头", "镜头语言", "动作", "表情",
    "眼神", "情绪", "关系", "场景", "空间", "细节", "故事", "视频", "短剧",
    "广告", "产品", "道具", "食物", "美食", "室内", "室外", "夜晚", "白天",
    "光线", "颜色", "时间", "回忆", "闪回", "开场", "结尾", "钩子", "悬念",
    "冲突", "对峙", "反转", "节奏", "压迫", "氛围", "特写", "近景", "中景",
    "全景", "远景", "俯拍", "仰拍", "跟拍", "长镜", "手持", "固定", "运镜",
}


def _clean(text: str) -> str:
    return PUNCT.sub("", text or "")


def _bigrams(text: str) -> set:
    text = _clean(text)
    return {text[i:i + 2] for i in range(len(text) - 1)}


def build_lexicon(items) -> set:
    """词表 = 配方标签 + 名称片段 + 通用词，长度 ≥2。"""
    words = set(COMMON_WORDS)
    for item in items:
        words.update(t for t in (item.get("tags") or []) if t and len(t) >= 2)
        for name in (item.get("name") or "").split("（"):
            name = name.strip("） ")
            if 2 <= len(name) <= 8:
                words.add(name)
    return words


def segment(text: str, lexicon: set) -> list:
    """正向最长匹配；词表里没有的字逐个跳过。"""
    text = _clean(text)
    out = []
    i = 0
    max_len = max((len(w) for w in lexicon), default=1)
    while i < len(text):
        for size in range(min(max_len, len(text) - i), 1, -1):
            piece = text[i:i + size]
            if piece in lexicon:
                out.append(piece)
                i += size
                break
        else:
            i += 1
    return out




def load():
    status_path = LIB / "recipe-status.json"
    verified = set()
    if status_path.is_file():
        with io.open(status_path, encoding="utf-8") as f:
            verified = set(json.load(f).get("verified") or [])
    items = []
    for layer, name in FILES:
        path = LIB / name
        if not path.is_file():
            continue
        with io.open(path, encoding="utf-8") as f:
            for item in json.load(f):
                item = dict(item)
                item["_layer"] = layer
                item["_verified"] = item.get("id") in verified
                items.append(item)
    return items


def _project_assets(path):
    p = Path(path)
    if p.is_dir():
        p = p / "project.json"
    with io.open(p, encoding="utf-8") as f:
        data = json.load(f)

    def has(name):
        value = data.get(name)
        return bool(value) if isinstance(value, (dict, list)) else False

    return {"character": has("characters"), "scene": has("scenes"),
            "prop": has("props") or has("products")}


def _assets_ok(item, assets):
    if not assets:
        return True
    for need in item.get("required_assets") or []:
        key = ("character" if need.startswith(("character", "crowd", "pet"))
               else "scene" if need.startswith("scene")
               else "prop")
        if not assets.get(key):
            return False
    return True


def _duration_ok(item, duration):
    if not duration or not item.get("duration"):
        return True
    lo, hi = item["duration"]
    return lo <= duration <= hi


def score(item, text, query_tokens, lexicon, grams):
    tags = item.get("tags") or []
    matched_tags = [t for t in tags if t and t in text]
    s = 5.0 * len(matched_tags)

    # 同义词：口语「打脸」能命中 tag「反转/冲突」
    alias_hits = []
    for spoken, mapped in ALIASES.items():
        if spoken in text:
            for tag in mapped:
                if tag in tags and tag not in matched_tags and tag not in alias_hits:
                    alias_hits.append(tag)
    s += 2.0 * len(alias_hits)

    name = item.get("name") or ""
    if name and name in text:
        s += 4.0
    blob = " ".join([name, item.get("when") or "", " ".join(tags)])
    recipe_tokens = set(segment(blob, lexicon))
    overlap = sorted(set(query_tokens) & recipe_tokens)
    s += 0.8 * len(overlap)

    bigrams = grams & _bigrams(blob)
    s += 0.25 * len(bigrams)

    # 只有内容分 >0 才加"已验证"分，避免验证过的配方在完全无关时也冒出来
    if s <= 0:
        return 0.0, matched_tags, alias_hits, overlap, []
    if item.get("_verified"):
        s += 1.0
    return round(s, 2), matched_tags, alias_hits, overlap, sorted(bigrams)


def main():
    ap = argparse.ArgumentParser(description="配方推荐")
    ap.add_argument("--text", required=True, help="镜头意图/段落功能")
    ap.add_argument("--layer", choices=("atomic", "combo", "project", "all"),
                    default="atomic")
    ap.add_argument("--top", type=int, default=3)
    ap.add_argument("--project", default=None,
                    help="项目目录或 project.json；用来过滤缺资产的配方")
    ap.add_argument("--duration", type=float, default=None,
                    help="本镜时长（秒）；用来过滤时长不匹配的镜头配方")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    text = _clean(args.text)
    grams = _bigrams(text)
    assets = _project_assets(args.project) if args.project else None
    all_items = load()
    lexicon = build_lexicon(all_items)
    query_tokens = segment(text, lexicon)
    items = all_items
    if args.layer != "all":
        items = [x for x in items if x["_layer"] == args.layer]
    if args.layer == "atomic":
        items = [x for x in items if (x.get("template") or {}).get("action")]
    items = [x for x in items
             if _assets_ok(x, assets) and _duration_ok(x, args.duration)]

    ranked = []
    for item in items:
        s, tags, alias_hits, overlap, bigram_hits = score(
            item, text, query_tokens, lexicon, grams)
        if s <= 0:
            continue
        ranked.append({
            "id": item.get("id"),
            "name": item.get("name"),
            "layer": item["_layer"],
            "verified": item["_verified"],
            "score": s,
            "matched_tags": tags,
            "matched_aliases": alias_hits,
            "matched_terms": overlap[:10],
            "matched_bigrams": bigram_hits[:8],
            "when": item.get("when"),
        })
    ranked.sort(key=lambda x: (-x["score"], x["id"]))
    ranked = ranked[:max(1, args.top)]

    if args.json:
        print(json.dumps(ranked, ensure_ascii=False, indent=1))
        return
    if not ranked:
        print("没有匹配的配方；换个说法或加 --layer all")
        return
    for i, r in enumerate(ranked, 1):
        state = "已验证" if r["verified"] else "未验证"
        print("%d. %-26s [%s/%s] 分数 %.1f" %
              (i, r["id"], r["layer"], state, r["score"]))
        print("   %s" % r["name"])
        print("   何时用：%s" % r["when"])
        if r["matched_tags"]:
            print("   命中标签：%s" % "、".join(r["matched_tags"]))
        if r["matched_aliases"]:
            print("   同义词命中：%s" % "、".join(r["matched_aliases"]))
        if r["matched_terms"]:
            print("   分词命中：%s" % "、".join(r["matched_terms"]))
        if r["matched_bigrams"]:
            print("   相近词：%s" % "、".join(r["matched_bigrams"]))
    print("\n提示：推荐只作参考；确认后再写 recipe：<id> + recipe_vars。")


if __name__ == "__main__":
    main()
