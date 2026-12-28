# -*- coding: utf-8 -*-
"""跨层数量对账：配方 → 场次账本 → 镜头账本 → 逐镜意图 → 正式脚本 → 提示词。

配方是镜头数的唯一真相源。任何一层少几镜、多几镜、id 对不上，都必须在这里暴露，
不能等到成片才发现某几镜根本没写。缺文件和损坏 JSON 默认都是 FAIL；只有显式
--allow-missing（run_gates 的 A 模式）才把「尚不存在」记为 WARN，损坏 JSON 仍然 FAIL。

用法：
  python scripts/audit_pipeline_counts.py --project <项目目录>
  python scripts/audit_pipeline_counts.py --rhythm ... --scene-ledger ... --shot-ledger ... \
      --intents ... --script-plan ... --prompts ...
退出码：0 通过；1 有 FAIL；2 缺 rhythm_plan 或配方不可读。
"""
from __future__ import annotations

import argparse
import json
import os


def _load(path):
    """返回 (对象, 错误类型)。missing 与 invalid 必须区分，不能一起放行。"""
    if not path or not os.path.isfile(path):
        return None, "missing"
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), None
    except Exception as exc:  # noqa: BLE001
        return None, "invalid: %s" % exc


def _ids(obj, key):
    if not isinstance(obj, dict):
        return None
    items = obj.get(key) or []
    if not isinstance(items, list):
        return None
    ids = []
    for x in items:
        if isinstance(x, dict):
            sid = x.get("shot_id") or x.get("scene_id") or x.get("unit_id")
            if sid:
                ids.append(str(sid))
    return ids


def _duplicates(ids):
    seen, repeated = set(), set()
    for sid in ids:
        if sid in seen:
            repeated.add(sid)
        seen.add(sid)
    return sorted(repeated)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project")
    ap.add_argument("--rhythm")
    ap.add_argument("--scene-ledger")
    ap.add_argument("--shot-ledger")
    ap.add_argument("--intents")
    ap.add_argument("--script-plan")
    ap.add_argument("--prompts")
    ap.add_argument("--allow-missing", action="store_true",
                    help="仅 A 降级使用：下游尚不存在记 WARN；损坏 JSON 仍 FAIL")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    b = os.path.join(args.project, "build") if args.project else ""
    pick = lambda a, n: a or (os.path.join(b, n) if b else None)

    rhythm_path = pick(args.rhythm, "rhythm_plan.json")
    rhythm, rhythm_error = _load(rhythm_path)
    if rhythm is None:
        print("❌ 节奏配方%s：%s（无法对账）" % (
            "不可读" if rhythm_error and rhythm_error.startswith("invalid") else "缺失",
            rhythm_path or "build/rhythm_plan.json"))
        if rhythm_error and rhythm_error.startswith("invalid"):
            print("  ", rhythm_error)
        return 2

    scene, scene_error = _load(pick(args.scene_ledger, "scene_ledger.json"))
    shot, shot_error = _load(pick(args.shot_ledger, "shot_ledger.json"))
    intent, intent_error = _load(pick(args.intents, "shot_intents.json"))
    script, script_error = _load(pick(args.script_plan, "script_plan.json"))
    prompts, prompt_error = _load(pick(args.prompts, "prompts.json"))
    layers = [
        ("rhythm", "配方", _ids(rhythm, "shots"), None),
        ("scene", "场次账本", _ids(scene, "scenes"), scene_error),
        ("shot", "镜头账本", _ids(shot, "shots"), shot_error),
        ("intent", "逐镜意图", _ids(intent, "shots"), intent_error),
        ("script", "正式脚本", _ids(script, "scenes"), script_error),
        ("prompt", "提示词", sorted(prompts.keys()) if isinstance(prompts, dict) else None,
         prompt_error),
    ]

    base = layers[0][2]
    fails, warns, report = [], [], []
    if not base:
        fails.append("配方 shots 为空或格式非法，无法作为对账基准")
        base = []
    base_set = set(base)

    # 时长也是跨层契约：账本分别保存成片目标与生成素材时长，script_plan 只能用后者。
    if isinstance(shot, dict) and isinstance(script, dict):
        ledger_shots = shot.get("shots") or []
        if any("generation_duration_seconds" in s for s in ledger_shots if isinstance(s, dict)):
            expected = {
                str(s.get("shot_id")): float(s.get("generation_duration_seconds",
                                                   s.get("duration_seconds")) or 0)
                for s in ledger_shots if isinstance(s, dict) and s.get("shot_id")}
            for s in script.get("scenes") or []:
                sid = str(s.get("scene_id") or "")
                if sid not in expected:
                    continue
                actual = float(s.get("duration_seconds") or 0)
                if abs(actual - expected[sid]) > 0.01:
                    fails.append("%s 生成时长 %.1fs，与镜头账本 generation_duration_seconds %.1fs 不一致"
                                 % (sid, actual, expected[sid]))

    for key, label, ids, error in layers:
        if ids is None:
            invalid = error is None or error.startswith("invalid")
            if invalid:
                fails.append("%s 不可读或格式非法：%s" % (label, error))
            elif key == "rhythm" or not args.allow_missing:
                fails.append("%s 缺失（文件不存在）" % label)
                status = "invalid" if invalid else "missing"
            else:
                warns.append("%s 尚未生成（A 模式跳过对账）" % label)
                status = "missing"
            report.append({"key": key, "label": label, "count": None,
                           "status": status, "error": error})
            continue
        repeated = _duplicates(ids)
        ids_set = set(ids)
        missing = sorted(base_set - ids_set)
        extra = sorted(ids_set - base_set)
        status = "ok"
        if repeated:
            status = "mismatch"
            fails.append("%s 有重复 shot_id：%s" % (label, "、".join(repeated[:12])))
        if missing or extra:
            status = "mismatch"
            if missing:
                fails.append("%s 缺 %d 镜：%s" % (label, len(missing), "、".join(missing[:12])))
            if extra:
                fails.append("%s 多出 %d 镜：%s" % (label, len(extra), "、".join(extra[:12])))
        report.append({"key": key, "label": label, "count": len(ids),
                       "missing": missing, "extra": extra, "duplicates": repeated,
                       "status": status})

    if args.json:
        print(json.dumps({"base_count": len(base), "layers": report,
                          "fails": fails, "warns": warns}, ensure_ascii=False, indent=1))
    else:
        print("=" * 70)
        print("跨层数量对账｜基准：配方 %d 镜" % len(base))
        print("=" * 70)
        for r in report:
            if r["status"] == "missing":
                print("  ⏳ %-10s 未生成" % r["label"])
            elif r["status"] == "invalid":
                print("  ❌ %-10s 不可读或格式非法" % r["label"])
            elif r["status"] == "ok":
                print("  ✅ %-10s %d 镜，id 完全对齐" % (r["label"], r["count"]))
            else:
                print("  ❌ %-10s %d 镜，缺 %d / 多 %d / 重复 %d" % (
                    r["label"], r["count"], len(r.get("missing") or []),
                    len(r.get("extra") or []), len(r.get("duplicates") or [])))
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 70)
        print("结果：%d 项 FAIL / %d 项 WARN" % (len(fails), len(warns)))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
