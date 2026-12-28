# -*- coding: utf-8 -*-
"""按节奏配方生成镜头账本（配方先行，镜头数不接受倒推）。

唯一真相源是 `build/rhythm_plan.json`；`build/scene_ledger.json` 必须是由它派生的
同一组镜头。这里做三件事：
  1. 重跑配方审计，0 FAIL 才继续；
  2. 核对场次账本的 scene_id 与配方逐条一致；
  3. 检查台词装得下（≤6.5 字/秒），并记录成片时长与生成素材时长。

用法：
  python scripts/plan_shots.py --ledger build/scene_ledger.json \
      --rhythm-plan build/rhythm_plan.json --min-generation-seconds 4 \
      --out build/shot_ledger.json
退出码：0 通过；1 配方/账本/台词容量 FAIL；2 缺输入。
"""
from __future__ import annotations

import argparse
import json
import re

from audit_rhythm_plan import PRESETS as RHYTHM_PRESETS
from audit_rhythm_plan import audit as audit_rhythm

PUNCT_RE = re.compile(r"[\s，。！？、；：,.!?;:…—\-（）()\[\]【】]")


def _s(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def spoken_chars(text: str) -> int:
    return len(PUNCT_RE.sub("", text or ""))


def _load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), None
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)


def main() -> int:
    ap = argparse.ArgumentParser(description="按节奏配方生成镜头账本")
    ap.add_argument("--ledger", required=True, help="由 rhythm_plan 派生的场次账本")
    ap.add_argument("--rhythm-plan", required=True, help="build/rhythm_plan.json；必填")
    ap.add_argument("--min-generation-seconds", type=float, default=None,
                    help="生成素材最短秒数；本地 H3 传 4，duration_seconds 仍保留成片目标")
    ap.add_argument("--out", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    plan, error = _load(args.rhythm_plan)
    if plan is None:
        print("❌ 读取 rhythm_plan 失败：%s" % error)
        return 2
    shots_in = plan.get("shots") or []
    if not shots_in:
        print("❌ rhythm_plan 没有 shots")
        return 1

    preset = plan.get("preset")
    if preset not in RHYTHM_PRESETS:
        print("❌ rhythm_plan.preset 非法：%r" % preset)
        return 1
    recipe_fails, recipe_warns = audit_rhythm(plan, preset, None)
    for warning in recipe_warns:
        print("⚠️", warning)
    if recipe_fails:
        for failure in recipe_fails:
            print("❌ 配方未过闸：", failure)
        print("未写镜头账本；先修 rhythm_plan，再重新运行。")
        return 1

    scene, error = _load(args.ledger)
    if scene is None:
        print("❌ 读取场次账本失败：%s" % error)
        return 2
    scene_ids = [_s(s.get("scene_id")) for s in (scene.get("scenes") or [])]
    recipe_ids = [_s(s.get("shot_id")) for s in shots_in]
    if scene_ids != recipe_ids:
        miss = [sid for sid in recipe_ids if sid not in set(scene_ids)]
        extra = [sid for sid in scene_ids if sid not in set(recipe_ids)]
        print("❌ 场次账本与配方镜头不一致：配方 %d / 账本 %d"
              % (len(recipe_ids), len(scene_ids)))
        if miss:
            print("   账本缺：%s" % "、".join(miss[:12]))
        if extra:
            print("   账本多：%s" % "、".join(extra[:12]))
        if not miss and not extra:
            print("   镜头集合相同但顺序不同；请用 rhythm_to_scene_ledger.py 重新派生。")
        return 1

    fails, shots = [], []
    total = 0.0
    for index, s in enumerate(shots_in, 1):
        sid = _s(s.get("shot_id")) or "E1S%02d" % index
        try:
            duration = float(s.get("duration_seconds") or 0)
        except (TypeError, ValueError):
            duration = 0.0
        line = _s(s.get("line"))
        rate = spoken_chars(line) / duration if duration > 0 else 0
        if duration <= 0:
            fails.append("%s 时长必须为正" % sid)
        if rate > 6.5:
            fails.append("%s 台词 %.1f 字/秒（本地 H3 上限 6.5）—— 缩短台词或加时长"
                         % (sid, rate))
        generation = max(duration, args.min_generation_seconds or duration)
        if args.min_generation_seconds is not None and generation < duration:
            fails.append("%s 生成时长 %.1fs 短于成片目标 %.1fs" % (sid, generation, duration))
        total += duration
        shots.append({
            "shot_id": sid,
            "scene_id": sid,
            "beat_id": _s(s.get("beat_id")),
            "type": _s(s.get("type")),
            "duration_seconds": duration,
            "generation_duration_seconds": generation,
            "information_points": [],
            "speech": line,
            "required_seconds": round(duration, 1),
            "split_index": 1,
            "split_count": 1,
        })

    target = float(plan.get("target_duration_seconds") or total)
    out = {
        "tier": "rhythm",
        "production_profile": "rhythm_plan",
        "duration_profile": preset,
        "generation_min_seconds": args.min_generation_seconds,
        "target_duration": target,
        "policy": "rhythm_plan",
        "natural_seconds": round(total, 1),
        "total_seconds": round(total, 1),
        "generation_seconds": round(sum(s["generation_duration_seconds"] for s in shots), 1),
        "delta_seconds": round(total - target, 1),
        "scene_count": len(shots),
        "shot_count": len(shots),
        "shots": shots,
        "fails": fails,
        "warns": [],
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)

    if not args.json:
        print("=" * 68)
        print("按节奏配方生成镜头账本｜%s 档｜%d 镜 / %.1fs（生成素材 %.1fs）"
              % (preset, len(shots), total, out["generation_seconds"]))
        print("=" * 68)
        for failure in fails:
            print("  ❌", failure)
        print("结果：%d 项 FAIL" % len(fails))
        print("已写", args.out)
    else:
        print(json.dumps({"shots": len(shots), "total_seconds": round(total, 1),
                          "generation_seconds": out["generation_seconds"],
                          "fails": fails}, ensure_ascii=False, indent=1))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
