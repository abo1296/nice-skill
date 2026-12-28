# -*- coding: utf-8 -*-
"""写稿查词：中文词 → oip-visual-v2 标准标签（含别名表 / 否定词表）。

这是 OIP 词库的「查词入口」——写生产稿 exec 的视觉字段（景别/光线/镜头/风格…）时，
不知道标准标签叫啥、或用户用了口语词，用它查。

用法：
  python taxonomy_lookup.py 电影感            # 别名 → visual_style:cinematic
  python taxonomy_lookup.py 不要文字          # 否定词 → 排除 quality_flags:embedded-text
  python taxonomy_lookup.py --dims            # 列出全部 12 维度
  python taxonomy_lookup.py --dim 光线        # 列出某维度全部标签（中文名 + key）
"""
import argparse
import io
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAX = os.path.join(ROOT, "references", "taxonomy")

#: 维度 key → 常用叫法（写稿时说的「景别」其实是 composition 维度）
DIM_ALIASES = {
    "主体": "subject_type", "人物": "human_attributes", "风格": "visual_style",
    "视觉风格": "visual_style", "构图": "composition", "景别": "composition",
    "镜头": "camera_lens", "相机": "camera_lens", "光线": "lighting",
    "灯光": "lighting", "色彩": "color_palette", "氛围": "mood", "情绪": "mood",
    "场景": "scene", "用途": "usage", "质量": "quality_flags", "标记": "quality_flags",
}


def _load(name):
    with io.open(os.path.join(TAX, name), encoding="utf-8") as f:
        return json.load(f)


def load_taxonomy():
    """→ (zh_to_tags, dimensions)"""
    data = _load("oip-visual-v2.json")
    zh_to_tags = {}
    for d in data["dimensions"]:
        for lab in d["labels"]:
            zh = lab["display"]["zh"]
            tag = "%s:%s" % (d["key"], lab["key"])
            zh_to_tags.setdefault(zh, []).append(tag)
    return zh_to_tags, data["dimensions"]


def load_intent():
    """→ (alias_map 别名→[标签...], neg_map 否定词→[排除标签...])"""
    data = _load("oip-visual-v2-intent.json")
    alias_map = {}
    for tag, spec in data.get("label_aliases", {}).items():
        for a in spec.get("aliases", []):
            alias_map.setdefault(a, []).append(tag)
    neg_map = {}
    for tag, aliases in data.get("negative_aliases", {}).items():
        for a in aliases:
            neg_map.setdefault(a, []).append(tag)
    return alias_map, neg_map


def load_concepts():
    """→ (concepts {id: dict}, alias→[concept_id...]) 概念映射（题材词展开成标签+词法约束）"""
    data = _load("oip-visual-v2-intent.json")
    concepts = {}
    alias_to_cid = {}
    for c in data.get("concepts", []):
        concepts[c["id"]] = c
        for a in c.get("aliases", []):
            alias_to_cid.setdefault(a, []).append(c["id"])
    return concepts, alias_to_cid


def main():
    ap = argparse.ArgumentParser(description="OIP 词库查词（185 标签 + 别名表 + 否定词表）")
    ap.add_argument("word", nargs="?", help="要查的中文词 / 短语")
    ap.add_argument("--dims", action="store_true", help="列出全部维度")
    ap.add_argument("--dim", help="列出某维度全部标签（如 光线 / 景别 / 风格）")
    args = ap.parse_args()

    zh_to_tags, dimensions = load_taxonomy()
    alias_map, neg_map = load_intent()
    concepts, alias_to_cid = load_concepts()

    if args.dims:
        for d in dimensions:
            n = len(d["labels"])
            print("%-18s %-6s %s（%d 标签）"
                  % (d["key"], d["display"]["zh"], d["display"]["en"], n))
        return

    if args.dim:
        key = DIM_ALIASES.get(args.dim, args.dim)
        dim = next((d for d in dimensions if d["key"] == key), None)
        if not dim:
            raise SystemExit("❌ 没有这个维度：%s（用 --dims 看全部）" % args.dim)
        print("%s（%s，%d 标签）：" % (dim["display"]["zh"], dim["key"], len(dim["labels"])))
        for lab in dim["labels"]:
            extra = "  [%s]" % lab.get("group") if lab.get("group") else ""
            print("  %-12s %s%s" % (lab["display"]["zh"], lab["key"], extra))
        return

    if not args.word:
        ap.print_help()
        return

    w = args.word.strip()
    # 1. 直接命中标签中文名
    if w in zh_to_tags:
        print("✅ 标签直击：%s → %s" % (w, " / ".join(zh_to_tags[w])))
        return
    # 2. 别名表（含子串匹配，因为用户可能写「电影感风格」这类带后缀）
    hits = [(a, tags) for a, tags in alias_map.items() if a in w or w in a]
    if hits:
        hits.sort(key=lambda x: len(x[0]), reverse=True)
        for a, tags in hits[:5]:
            print("🔗 别名：%s → %s" % (a, " / ".join(tags)))
        return
    # 3. 否定词表
    hits = [(a, tags) for a, tags in neg_map.items() if a in w or w in a]
    if hits:
        for a, tags in hits[:5]:
            print("🚫 否定词：%s → 排除 %s" % (a, " / ".join(tags)))
        return
    # 4. 概念映射（题材/概念 → 展开成标签 + 词法约束 + 人工验证参考）
    hits = [(a, cids) for a, cids in alias_to_cid.items() if a in w or w in a]
    if hits:
        hits.sort(key=lambda x: len(x[0]), reverse=True)
        for a, cids in hits[:3]:
            for cid in cids:
                c = concepts[cid]
                parts = []
                if c.get("must"):
                    parts.append("必须有 " + " / ".join(c["must"]))
                if c.get("should"):
                    parts.append("最好有 " + " / ".join(c["should"]))
                if c.get("forbidden"):
                    parts.append("排除 " + " / ".join(c["forbidden"]))
                if c.get("require_lexical"):
                    parts.append("⚠️ 词法必须命中（不能只写别的糊弄）")
                if c.get("verified_tweet_ids"):
                    parts.append("✅ %d 条人工验证参考" % len(c["verified_tweet_ids"]))
                print("💡 概念 %s（触发「%s」）：%s" % (cid, a, "；".join(parts)))
        return
    print("❌ 没查到「%s」—— 试 --dims 或 --dim 看词表，或换标准标签名。" % w)


if __name__ == "__main__":
    main()
