# -*- coding: utf-8 -*-
"""导演生产稿存在性闸门：新项目必须先有可编译的生产稿。

只查「这份稿子能不能作为编译源」：
  1. 文件存在且非空；
  2. 六个必需节齐全（总账 / 人物锚 / 场景锚 / 走表 / 逐镜块 / 词库对齐）；
  3. 逐镜块数量与镜头账本一致；
  4. 每块至少有 exec、recipe、covers、scene_anchor、light（模板细节交给 check_templates）。

用法：
  python scripts/check_production_draft.py --production ep1-导演生产稿.md \
      --shot-ledger build/shot_ledger.json
退出码：0 通过；1 FAIL；2 缺输入。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--production", required=True)
    ap.add_argument("--shot-ledger", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if not os.path.isfile(args.production):
        print("❌ 缺导演生产稿：%s" % args.production)
        return 2
    text = io.open(args.production, encoding="utf-8").read()
    fails = []
    for head in ("剧本切分总账", "人物档案锚", "场景档案锚",
                 "总分镜走表", "逐镜块", "词库对齐"):
        if not re.search(r"^##\s*" + re.escape(head), text, re.M):
            fails.append("缺「## %s」节" % head)
    headers = re.findall(r"^###\s*分镜\s*\d+[^\n]*$", text, re.M)
    blocks = re.split(r"^###\s*分镜\s*\d+[^\n]*$", text, flags=re.M)[1:]
    if not headers:
        fails.append("没有 `### 分镜 NN ｜ …` 逐镜块")
    expected = None
    if args.shot_ledger:
        if not os.path.isfile(args.shot_ledger):
            print("❌ 缺镜头账本：%s" % args.shot_ledger)
            return 2
        ledger = json.load(open(args.shot_ledger, encoding="utf-8"))
        expected = len(ledger.get("shots") or [])
        if expected != len(headers):
            fails.append("生产稿 %d 镜，镜头账本 %d 镜，数量不一致"
                         % (len(headers), expected))
    for i, block in enumerate(blocks, 1):
        for key in ("**exec**", "recipe：", "covers：", "scene_anchor：", "light："):
            if key not in block:
                fails.append("分镜 %02d 缺 %s" % (i, key))

    payload = {"production": args.production, "shots": len(headers),
               "expected_shots": expected, "fails": fails}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("导演生产稿闸门")
        print("=" * 64)
        print("稿：%s" % args.production)
        print("镜数：%d%s" % (len(headers), "" if expected is None else " / 账本 %d" % expected))
        for f in fails:
            print("  ❌", f)
        print("-" * 64)
        print("结果：%d 项 FAIL" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
