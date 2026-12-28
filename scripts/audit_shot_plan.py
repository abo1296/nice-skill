# -*- coding: utf-8 -*-
"""镜头账本审计（硬闸门）：镜头数、时长、密度、节拍覆盖、生产稿对账。

原则：`shot_ledger.json` 是镜头数的唯一真相源。
生产稿、shot_intents、故事包都必须和它对上；对不上就 FAIL。

用法：
  python audit_shot_plan.py --ledger build/shot_ledger.json --target 120 \
      --story build/story_package.json --intents build/shot_intents.json \
      --production ep1-导演生产稿.md
退出码：有 FAIL → 1；只有 WARN → 0。
"""
from __future__ import annotations

import argparse
import json
import re

TIERS = {
    "premium": {"min": 5.0, "max": 12.0},
    "mass": {"min": 3.0, "max": 8.0},
    "film": {"min": 4.0, "max": 15.0},
}
HARD_MAX = 15.0
PUNCT_RE = re.compile(r"[\s，。、“”‘’；：,.;:!?！？…—\-（）()\[\]【】]")
HEADER_RE = re.compile(r"^###\s*分镜\s*(\d+)\s*｜[^｜]*｜\s*([0-9.]+)\s*秒", re.M)


def _s(v) -> str:
    return (v or "").strip() if isinstance(v, str) else ""


def spoken_chars(text: str) -> int:
    return len(PUNCT_RE.sub("", text or ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--target", type=float, default=None)
    ap.add_argument("--story", default=None)
    ap.add_argument("--intents", default=None)
    ap.add_argument("--production", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        ledger = json.load(open(args.ledger, encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print("❌ 读取镜头账本失败：%s" % exc)
        raise SystemExit(1)

    shots = ledger.get("shots") or []
    tier_name = _s(ledger.get("tier")) or "premium"
    tier = TIERS.get(tier_name, TIERS["premium"])
    fails, warns = [], []
    if not shots:
        fails.append("镜头账本为空")

    seen = set()
    total = 0.0
    for s in shots:
        sid = _s(s.get("shot_id"))
        if not sid:
            fails.append("镜头缺 shot_id")
            continue
        if sid in seen:
            fails.append("shot_id 重复：%s" % sid)
        seen.add(sid)
        try:
            d = float(s.get("duration_seconds") or 0)
        except (TypeError, ValueError):
            d = 0.0
        if d <= 0:
            fails.append("%s 时长非法：%r" % (sid, s.get("duration_seconds")))
            continue
        total += d
        if d > HARD_MAX:
            fails.append("%s 时长 %.1fs 超过平台硬顶 %.0fs" % (sid, d, HARD_MAX))
        elif tier_name != "rhythm" and (d < tier["min"] or d > tier["max"]):
            warns.append("%s 时长 %.1fs 不在档位 %.0f–%.0fs 内" % (sid, d, tier["min"], tier["max"]))
        points = s.get("information_points") or []
        if len(points) > 2:
            fails.append("%s 信息点 %d 个（上限 2）" % (sid, len(points)))
        speech = _s(s.get("speech"))
        if speech:
            rate = spoken_chars(speech) / d
            limit = 6.5 if tier_name == "rhythm" else 5.0
            soft = 6.0 if tier_name == "rhythm" else 4.5
            if rate > limit:
                fails.append("%s 台词 %.1f 字/秒（上限 %.1f）" % (sid, rate, limit))
            elif rate > soft:
                warns.append("%s 台词 %.1f 字/秒，没有表演余量" % (sid, rate))

    target = args.target if args.target is not None else ledger.get("target_duration")
    if target:
        delta = abs(total - float(target))
        if delta > 2.0:
            fails.append("镜头总时长 %.1fs 与目标 %.1fs 偏差 %.1fs（>2s）" % (total, float(target), delta))
        elif delta > 0.5:
            warns.append("镜头总时长 %.1fs 与目标 %.1fs 偏差 %.1fs" % (total, float(target), delta))

    # 故事包：每个节拍至少有一条镜头，镜头指向的节拍必须存在
    if args.story:
        try:
            story = json.load(open(args.story, encoding="utf-8"))
            beat_ids = {_s(b.get("id")) or "B%d" % i
                        for i, b in enumerate(story.get("beats") or [], 1)}
            used = {_s(s.get("beat_id")) for s in shots if _s(s.get("beat_id"))}
            missing = beat_ids - used
            if missing:
                fails.append("这些节拍没有镜头：%s" % "、".join(sorted(missing)))
            unknown = used - beat_ids
            if unknown:
                fails.append("镜头指向不存在的节拍：%s" % "、".join(sorted(unknown)))
        except Exception as exc:  # noqa: BLE001
            fails.append("读取故事包失败，无法核对节拍覆盖：%s" % exc)

    # 逐镜意图：shot_id 与时长必须逐条一致
    if args.intents:
        try:
            intents = json.load(open(args.intents, encoding="utf-8"))
            i_shots = intents.get("shots") or []
            i_map = {_s(x.get("shot_id")): x for x in i_shots}
            if set(i_map) != seen:
                fails.append("shot_intents 与镜头账本的 shot_id 不一致：账本 %d 条，意图 %d 条"
                             % (len(seen), len(i_map)))
            for s in shots:
                sid = _s(s.get("shot_id"))
                if sid not in i_map:
                    continue
                try:
                    idur = float(i_map[sid].get("duration_seconds") or 0)
                except (TypeError, ValueError):
                    idur = 0.0
                if abs(idur - float(s.get("duration_seconds") or 0)) > 0.01:
                    fails.append("%s 时长不一致：账本 %.1fs，意图 %.1fs"
                                 % (sid, float(s.get("duration_seconds") or 0), idur))
        except Exception as exc:  # noqa: BLE001
            fails.append("读取逐镜意图失败，无法对账：%s" % exc)

    # 生产稿：镜数与每镜时长必须逐条一致
    if args.production:
        try:
            text = open(args.production, encoding="utf-8").read()
            headers = HEADER_RE.findall(text)
            if len(headers) != len(shots):
                fails.append("生产稿镜数 %d 与镜头账本 %d 不一致" % (len(headers), len(shots)))
            else:
                for i, (num, dur) in enumerate(headers):
                    expected = float(shots[i].get("duration_seconds") or 0)
                    if abs(float(dur) - expected) > 0.01:
                        fails.append("生产稿第 %s 镜时长 %ss 与账本 %.1fs 不一致"
                                     % (num, dur, expected))
        except Exception as exc:  # noqa: BLE001
            fails.append("读取生产稿失败，无法对账：%s" % exc)

    payload = {"tier": tier_name, "scene_count": ledger.get("scene_count"),
               "shot_count": len(shots), "total_seconds": round(total, 1),
               "target": target, "fails": fails, "warns": warns}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 68)
        print("镜头账本审计")
        print("=" * 68)
        print("档位 %s ｜ 场景 %s ｜ 镜头 %d ｜ 合计 %.1fs"
              % (tier_name, ledger.get("scene_count"), len(shots), total))
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 68)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
