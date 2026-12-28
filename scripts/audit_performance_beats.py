# -*- coding: utf-8 -*-
"""表演节拍审计（硬闸门）：把生产稿里的「镜头内部时间线」当成可执行的表演节拍表来查。

查五件事：
  1. 每镜的节拍必须覆盖 0 → 镜头时长，不能有空档/重叠
  2. 节拍数量与镜头长度匹配（≥5s 至少 2 拍，≥10s 至少 3 拍）
  3. 每拍必须有可见的物理动作，不能只写「紧张/悲伤/愤怒」
  4. 单拍不能太长（>5s WARN，>7s FAIL）
  5. 对话镜至少要有一拍反应/呼吸/眼神，不能只有嘴在动

用法：
  python audit_performance_beats.py --production ep1-导演生产稿.md [--json]
退出码：有 FAIL → 1；只有 WARN → 0。
"""
from __future__ import annotations

import argparse
import json
import re

HEAD_RE = re.compile(
    r"^###[ \t]*分镜[ \t]*(?P<num>\d+)\s*[｜|]\s*(?P<tc>[^｜|]+?)\s*[｜|]\s*(?P<dur>\d+)\s*秒",
    re.M)
TIME_RE = re.compile(r"(\d+(?:\.\d+)?)\s*[–\-~—]\s*(\d+(?:\.\d+)?)\s*s")
PHYSICAL = (
    "手", "指", "肩", "眼", "视线", "呼吸", "喉", "下颌", "脚", "腿", "背", "头",
    "臂", "唇", "眉", "脸", "颈", "腰", "卡", "手机", "药", "门", "窗", "车",
    "身份证", "风衣", "衬衫", "卫衣", "西装", "柜", "抽屉", "桶", "跑道", "落叶",
    "门柱", "道闸", "镜", "屏幕", "光", "雨", "水", "纸", "盒", "声", "步",
    "头发", "衣", "鞋", "腕表", "手机屏", "地面", "墙", "床", "桌",
    "身", "跑", "走", "站", "坐", "躺", "转", "停", "影", "雾", "尘",
)
ABSTRACT_ONLY = (
    "紧张", "悲伤", "愤怒", "开心", "害怕", "惊讶", "痛苦", "无奈", "震惊",
    "绝望", "喜悦", "犹豫", "纠结", "复杂", "情绪", "气氛",
)
REACTION = ("呼吸", "眼", "视线", "喉", "下颌", "眉", "唇", "肩", "手", "指")


def parse_timeline(block: str):
    """从逐镜块里抓「镜头内部时间线」表格 → [(start, end, action, dialogue)]。"""
    m = re.search(r"\*\*镜头内部时间线\*\*\s*\n(.*?)(?=\n\*\*|\Z)", block, re.S)
    if not m:
        return []
    rows = []
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 7:
            continue
        if cells[0] in ("内部时间", "---") or set(cells[0]) <= {"-", " "}:
            continue
        tm = TIME_RE.search(cells[0])
        if not tm:
            continue
        rows.append({
            "start": float(tm.group(1)),
            "end": float(tm.group(2)),
            "action": cells[6],
            "dialogue": cells[7] if len(cells) > 7 else "",
        })
    return rows


def has_physical(text: str) -> bool:
    return any(w in text for w in PHYSICAL)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--production", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    text = open(args.production, encoding="utf-8").read()
    heads = list(HEAD_RE.finditer(text))
    fails, warns = [], []
    if not heads:
        fails.append("没有解析到任何 `### 分镜 NN ｜ … ｜ N秒` 标题")

    checked = 0
    for i, m in enumerate(heads):
        sid = "分镜 %s" % m.group("num")
        dur = float(m.group("dur"))
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        block = text[m.start():end]
        rows = parse_timeline(block)
        if not rows:
            fails.append("%s 没有「镜头内部时间线」表格，表演无法执行" % sid)
            continue
        checked += 1

        # 覆盖
        if abs(rows[0]["start"]) > 0.1:
            fails.append("%s 第一拍从 %.1fs 开始，开头没有表演" % (sid, rows[0]["start"]))
        if abs(rows[-1]["end"] - dur) > 0.2:
            fails.append("%s 最后一拍结束于 %.1fs，镜头时长 %.0fs，结尾没有表演"
                         % (sid, rows[-1]["end"], dur))
        for a, b in zip(rows, rows[1:]):
            if b["start"] < a["end"] - 0.05:
                fails.append("%s 节拍重叠：%.1fs–%.1fs 与 %.1fs–%.1fs"
                             % (sid, a["start"], a["end"], b["start"], b["end"]))
            elif b["start"] - a["end"] > 0.25:
                fails.append("%s 节拍空档 %.1fs（%.1fs–%.1fs 没人/没动作）"
                             % (sid, b["start"] - a["end"], a["end"], b["start"]))

        # 数量
        need = 3 if dur >= 10 else (2 if dur >= 5 else 1)
        if len(rows) < need:
            fails.append("%s 只有 %d 拍，%.0fs 至少需要 %d 拍" % (sid, len(rows), dur, need))

        # 可见性 / 长度
        has_reaction = False
        for r in rows:
            act = r["action"]
            if not has_physical(act):
                abstract = [w for w in ABSTRACT_ONLY if w in act]
                fails.append("%s %.1f–%.1fs 没有可见动作%s"
                             % (sid, r["start"], r["end"],
                                "（只有「%s」）" % "、".join(abstract) if abstract else ""))
            if any(w in act for w in REACTION):
                has_reaction = True
            span = r["end"] - r["start"]
            if span > 7:
                fails.append("%s %.1f–%.1fs 单拍 %.1fs 太长，表演会空" % (sid, r["start"], r["end"], span))
            elif span > 5:
                warns.append("%s %.1f–%.1fs 单拍 %.1fs，确认不是静止等待"
                             % (sid, r["start"], r["end"], span))

        # 对话镜要有反应拍
        if any(r["dialogue"] and r["dialogue"] not in ("无", "无（旁白）") for r in rows):
            if not has_reaction:
                warns.append("%s 有台词但没有呼吸/眼神/手部反应拍，容易念稿" % sid)

    payload = {"shots": checked, "fails": fails, "warns": warns}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 68)
        print("表演节拍审计")
        print("=" * 68)
        print("检查镜头：%d" % checked)
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 68)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
