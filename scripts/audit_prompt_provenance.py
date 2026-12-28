# -*- coding: utf-8 -*-
"""提示词来源闸门：prompts.json 必须由 compile_prompts.py 从生产稿编译而来。

手写 prompts.json 没有来源指纹，或指纹与当前文件不一致 → FAIL。
这是封死「绕过生产稿、直接手写提示词」的硬闸门。

用法：
  python scripts/audit_prompt_provenance.py --prompts build/prompts.json \
      --production ep1-导演生产稿.md --shot-ledger build/shot_ledger.json
退出码：0 通过；1 FAIL；2 缺输入。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompts", required=True)
    ap.add_argument("--production", default=None)
    ap.add_argument("--shot-ledger", default=None)
    ap.add_argument("--provenance", default=None)
    ap.add_argument("--allow-legacy", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if not os.path.isfile(args.prompts):
        print("❌ 缺提示词：%s" % args.prompts)
        return 2
    prov_path = args.provenance or os.path.join(
        os.path.dirname(os.path.abspath(args.prompts)), "prompts_provenance.json")
    fails = []
    if not os.path.isfile(prov_path):
        fails.append("缺来源指纹 %s —— 这份 prompts.json 是手写的，拒绝进入生成" % prov_path)
        prov = {}
    else:
        try:
            prov = json.load(open(prov_path, encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            prov = {}
            fails.append("来源指纹不可读：%s" % exc)
        else:
            if not isinstance(prov, dict) or not prov:
                fails.append("来源指纹为空或不是 JSON 对象，拒绝放行")
                prov = {}

    if prov:
        if prov.get("source") != "compile_prompts":
            fails.append("source=%r，只接受 compile_prompts" % prov.get("source"))
        if prov.get("legacy") and not args.allow_legacy:
            fails.append("来源标记为 legacy；新项目不允许走旧稿兜底")
        if prov.get("anchor_style") != "plain":
            fails.append("anchor_style=%r，必须为 plain（scene 里不能留 @[角色]）"
                         % prov.get("anchor_style"))
        if prov.get("prompts_sha256") != sha256(args.prompts):
            fails.append("提示词文件在编译后被改动（hash 不匹配）")
        if args.production:
            if not os.path.isfile(args.production):
                fails.append("缺生产稿：%s" % args.production)
            else:
                if prov.get("production_sha256") != sha256(args.production):
                    fails.append("生产稿在编译后被改动（hash 不匹配）；须重新编译提示词")
        if args.shot_ledger:
            if not os.path.isfile(args.shot_ledger):
                fails.append("缺镜头账本：%s" % args.shot_ledger)
            elif prov.get("shot_ledger_sha256") != sha256(args.shot_ledger):
                fails.append("镜头账本在编译后被改动（hash 不匹配）；须重新编译提示词")
            else:
                ledger = json.load(open(args.shot_ledger, encoding="utf-8"))
                expected = len(ledger.get("shots") or [])
                if int(prov.get("shots") or 0) != expected:
                    fails.append("提示词 %s 镜，账本 %d 镜" % (prov.get("shots"), expected))

    payload = {"prompts": args.prompts, "provenance": prov_path, "fails": fails}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("提示词来源闸门")
        print("=" * 64)
        print("提示词：%s" % args.prompts)
        print("指纹：%s" % prov_path)
        for f in fails:
            print("  ❌", f)
        print("-" * 64)
        print("结果：%d 项 FAIL" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
