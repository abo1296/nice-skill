# -*- coding: utf-8 -*-
"""切点设计硬闸门：生产稿的「画面意图 / 剪辑动机」不能是模板复读。

解决的问题（2026-10-30 kongshou 前 4 镜）：每镜都写
「用中近景留住…这一下的身体反应，让观众先于台词读出结果」
和「让观众看清这一镜的新信息」——
格式全绿，但真正的切点依据（动作高点 / 视线 / 因果 / 相似物 / 声音桥）一句没写，
接起来就是用户说的「不流畅」。

规则：
  1. 每镜必须有画面意图、与上一镜关系、过渡方式、剪辑动机；
  2. 画面意图、剪辑动机不得跨镜逐字复读（模板复读 = FAIL）；
  3. 通用套话（「让观众看清这一镜的新信息」等）出现即 WARN；
  4. 同场硬切的剪辑动机必须落在一个具体载体上（动作/视线/表情/道具/声音/构图/景别/节奏）；
  5. 【过渡方式】与 exec 的 entry.transition 不一致 → WARN；
  6. 连续 3 镜同一衔接方式 → WARN（容易匀速）。

用法：
  python scripts/audit_cut_design.py <导演生产稿.md> [--json]
退出码：有 FAIL → 1。
"""
from __future__ import annotations

import argparse
import io
import json
import re
from collections import defaultdict

GENERIC = (
    "让观众看清这一镜的新信息",
    "推进叙事",
    "交代信息",
    "承接上一镜",
    "建立氛围",
)
CARRIERS = ("动作", "视线", "表情", "反应", "道具", "手", "脚", "声音", "台词",
            "光", "构图", "景别", "节奏", "情绪", "因果", "相似", "遮挡", "匹配")
OPENING = ("", "—", "-", "—（开场）", "—(开场)", "（开场）", "(开场)", "开场")


def _norm(text):
    return re.sub(r"\s+", "", text or "")


def _grab(block, pattern):
    hit = re.search(pattern, block, re.M)
    return hit.group(1).strip() if hit else ""


def parse_blocks(text):
    heads = list(re.finditer(r"^###\s*分镜\s*(\d+)[^\n]*$", text or "", re.M))
    out = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        block = text[m.start():end]
        intent = _grab(block, r"^画面意图[：:]\s*(.+)$")
        conn = _grab(block, r"^\*\*怎么接上一镜\*\*[：:]\s*(.+)$")
        relation = _grab(block, r"【与上一镜关系】\s*([^｜|]+)")
        transition = _grab(block, r"【过渡方式】\s*([^｜|]+)")
        motive = _grab(block, r"【剪辑动机】\s*([^｜|]+)")
        entry_transition = _grab(block, r"^entry\.transition[：:]\s*(.+)$")
        out.append({
            "num": int(m.group(1)),
            "intent": intent,
            "conn": conn,
            "relation": relation,
            "transition": transition,
            "motive": motive,
            "entry_transition": entry_transition,
        })
    return out


def audit(blocks):
    fails, warns = [], []
    if not blocks:
        return ["没有解析到逐镜块"], warns

    for b in blocks:
        sid = "分镜%02d" % b["num"]
        for key, label in (("intent", "画面意图"), ("relation", "与上一镜关系"),
                           ("transition", "过渡方式"), ("motive", "剪辑动机")):
            if not b[key]:
                fails.append("%s 缺「%s」" % (sid, label))

    # 逐字复读：模板套话会让每镜看起来一样，观众感觉不到切点动机。
    for key, label in (("intent", "画面意图"), ("motive", "剪辑动机")):
        groups = defaultdict(list)
        for b in blocks:
            if b[key]:
                groups[_norm(b[key])].append(b["num"])
        for text, nums in groups.items():
            if len(nums) > 1:
                fails.append("%s 在 %d 镜重复（分镜 %s）——每镜必须写这一镜自己的动机"
                             % (label, len(nums), "、".join("%02d" % n for n in nums)))

    # 通用套话
    for b in blocks:
        sid = "分镜%02d" % b["num"]
        for phrase in GENERIC:
            if phrase in b["motive"]:
                warns.append("%s 剪辑动机是套话「%s」——写清切点落在什么上"
                             % (sid, phrase))
                break

    # 同场硬切：动机要落在具体载体上
    for b in blocks:
        sid = "分镜%02d" % b["num"]
        if b["relation"].strip() in OPENING:
            continue
        if b["transition"] in ("硬切", "切"):
            if b["motive"] and not any(c in b["motive"] for c in CARRIERS):
                warns.append("%s 硬切但剪辑动机没写切点载体（动作/视线/表情/道具/声音/构图/景别）"
                             % sid)

    # 过渡方式与 exec 不一致
    for b in blocks:
        a, e = _norm(b["transition"]), _norm(b["entry_transition"])
        if a and e and a != e:
            warns.append("分镜%02d 【过渡方式】「%s」与 entry.transition「%s」不一致"
                         % (b["num"], b["transition"], b["entry_transition"]))

    # 连续同一衔接方式
    run, prev = 1, None
    for i, b in enumerate(blocks):
        cur = (_norm(b["transition"]), _norm(b["relation"]))
        if prev is not None and cur == prev and cur[0]:
            run += 1
            if run == 3:
                warns.append("分镜%02d 起连续 %d 镜同一衔接方式（%s），容易匀速"
                             % (blocks[i - 2]["num"], run, b["transition"]))
        else:
            run = 1
        prev = cur
    return fails, warns


def main():
    ap = argparse.ArgumentParser(description="切点设计硬闸门")
    ap.add_argument("production", help="导演生产稿 .md")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    text = io.open(args.production, encoding="utf-8-sig").read()
    fails, warns = audit(parse_blocks(text))
    payload = {"production": args.production, "fails": fails, "warns": warns}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("切点设计硬闸门（画面意图 / 剪辑动机 / 同场切点依据）")
        print("=" * 64)
        for f in fails:
            print("  ❌", f)
        for w in warns:
            print("  ⚠️", w)
        print("-" * 64)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
