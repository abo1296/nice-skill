# -*- coding: utf-8 -*-
"""审计场次级节奏合同 `pacing_profile`（可选字段，声明了才严查）。

规则见 references/rhythm-plan.md §四-B。与 rhythm_plan 的分工：
rhythm_plan 管**数量**（几镜/多长/多少字），pacing_profile 管**质感**
（信息率/表演能量/相机能量/剪辑密度/必要可读窗口）。

判定：
  - 读不到 scene_ledger 或 JSON 坏 → exit 2（失败关闭，不静默放行）
  - 没有 `pacing_profiles` → 默认 WARN（可选字段）；`--require` 时 FAIL
  - 有 `pacing_profiles`：
      * 不是 dict / 键为空 / 值不是 dict        → FAIL
      * 缺必填 `mode`                            → FAIL
      * 枚举值越界                               → FAIL
      * `required_readability` 不是非空字符串列表 → FAIL
      * 未知字段                                 → WARN（容许扩展）
      * 声明了但匹配不到任何 scene               → WARN
  - `--require` 时，每个 scene 必须能匹配到 profile（按 scene_id 或 location）

用法：
  python scripts/audit_pacing_profile.py --ledger build/scene_ledger.json
  python scripts/audit_pacing_profile.py --ledger build/scene_ledger.json --require --json
"""

from __future__ import annotations

import argparse
import json
import sys

ENUMS = {
    "mode": {"conversational_tension", "action_exchange", "observation", "montage", "reveal"},
    "information_rate": {"measured", "rapid", "sparse"},
    "performance_energy": {"restrained", "rising", "explosive"},
    "camera_energy": {"low", "medium", "high"},
    "editorial_density": {"sparse", "standard", "dense"},
}
KNOWN = set(ENUMS) | {"required_readability"}
REQUIRED = {"mode"}


def _scene_keys(scenes):
    """每个 scene 可用于匹配 profile 的键：scene_id 与 location。"""
    keys = set()
    for scene in scenes:
        if not isinstance(scene, dict):
            continue
        for field in ("scene_id", "location"):
            value = scene.get(field)
            if isinstance(value, str) and value.strip():
                keys.add(value.strip())
    return keys


def audit(ledger, require=False):
    errors, warnings, pending = [], [], []
    scenes = ledger.get("scenes") if isinstance(ledger, dict) else None
    if not isinstance(scenes, list) or not scenes:
        errors.append({"code": "NO_SCENES", "detail": "scene_ledger 没有 scenes[]"})
        return errors, warnings, []

    valid = ledger.get("pacing_profiles")
    if valid is None:
        message = "未声明场次节奏合同（可选字段）"
        if require:
            errors.append({"code": "PACING_REQUIRED", "detail": message})
        else:
            warnings.append({"code": "PACING_ABSENT", "detail": message})
        return errors, warnings, []
    if not isinstance(valid, dict):
        errors.append({"code": "PACING_NOT_OBJECT",
                       "detail": "pacing_profiles 必须是对象（profile 键 → 合同）"})
        return errors, warnings, []
    if not valid:
        errors.append({"code": "PACING_EMPTY", "detail": "pacing_profiles 是空对象"})
        return errors, warnings, []

    keys = _scene_keys(scenes)
    for name, profile in valid.items():
        label = str(name)
        if not label.strip():
            errors.append({"code": "EMPTY_PROFILE_KEY"})
            continue
        if not isinstance(profile, dict):
            errors.append({"code": "PROFILE_NOT_OBJECT", "profile": label})
            continue

        for field in REQUIRED:
            if field not in profile:
                errors.append({"code": "MISSING_FIELD", "profile": label, "field": field})

        for field, allowed in ENUMS.items():
            if field not in profile:
                continue
            value = profile[field]
            if value not in allowed:
                errors.append({"code": "INVALID_ENUM", "profile": label, "field": field,
                               "value": value, "allowed": sorted(allowed)})

        if "required_readability" in profile:
            value = profile["required_readability"]
            ok = (isinstance(value, list) and value
                  and all(isinstance(item, str) and item.strip() for item in value))
            if not ok:
                errors.append({"code": "INVALID_READABILITY", "profile": label,
                               "detail": "必须是非空字符串列表"})

        for field in sorted(set(profile) - KNOWN):
            warnings.append({"code": "UNKNOWN_FIELD", "profile": label, "field": field})

        if label not in keys:
            warnings.append({"code": "PROFILE_UNUSED", "profile": label,
                             "detail": "没有 scene 的 scene_id / location 与之匹配"})

    if require:
        covered = keys & set(valid)
        for scene in scenes:
            if not isinstance(scene, dict):
                continue
            sid = str(scene.get("scene_id") or "").strip()
            loc = str(scene.get("location") or "").strip()
            if sid in covered or (loc and loc in covered):
                continue
            pending.append(sid or loc or "<unnamed>")
        if pending:
            errors.append({"code": "SCENE_WITHOUT_PROFILE",
                           "scenes": sorted(set(pending))})

    unused = sorted(set(valid) - keys)
    return errors, warnings, unused


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--require", action="store_true",
                    help="强制每个 scene 都必须有匹配的 pacing_profile")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        with open(args.ledger, "r", encoding="utf-8-sig") as fh:
            ledger = json.load(fh)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "error", "detail": "读不到 %s：%s" % (args.ledger, exc)},
                         ensure_ascii=False), file=sys.stderr)
        return 2

    errors, warnings, unused = audit(ledger, require=args.require)

    status = "fail" if errors else "needs_review" if warnings else "pass"
    report = {"status": status, "errors": errors, "warnings": warnings,
              "unused_profiles": unused, "require": bool(args.require)}

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        for item in errors:
            print("❌ " + json.dumps(item, ensure_ascii=False))
        for item in warnings:
            print("⚠️ " + json.dumps(item, ensure_ascii=False))
        if unused:
            print("ℹ️ 未被任何 scene 使用的 profile：%s" % "、".join(unused))
        print("pacing_profile：%s（%d FAIL / %d WARN）"
              % (status.upper(), len(errors), len(warnings)))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
