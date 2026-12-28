# -*- coding: utf-8 -*-
"""把 build/rhythm_plan.json 转成 build/scene_ledger.json（每镜一场）。

配方是镜头数的唯一真相源；场次账本必须由它派生，不能另手写一套。
rhythm_plan 的每个 shot 可选带 `location` / `characters`；缺了会在输出里点名。

用法：
  python scripts/rhythm_to_scene_ledger.py --rhythm build/rhythm_plan.json \
      --out build/scene_ledger.json
"""
from __future__ import annotations

import argparse
import json


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rhythm", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--episode", type=int, default=1)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    plan = json.load(open(args.rhythm, encoding="utf-8"))
    shots = plan.get("shots") or []
    if not shots:
        print("❌ rhythm_plan 没有 shots")
        return 1

    scenes, missing_loc, missing_chars = [], [], []
    for s in shots:
        sid = s.get("shot_id")
        loc = (s.get("location") or "").strip()
        chars = s.get("characters") or []
        if not loc:
            missing_loc.append(sid)
        if s.get("type") == "speaker" and not chars:
            missing_chars.append(sid)
        dialogue = []
        if s.get("speaker") and s.get("line"):
            dialogue.append({"speaker": s["speaker"], "text": s["line"]})
        scenes.append({
            "scene_id": sid,
            "beat_id": s.get("beat_id") or "",
            "location": loc,
            "characters": chars,
            "dialogue": dialogue,
            "duration_seconds": s.get("duration_seconds"),
            "objective": s.get("action") or "",
            "summary": s.get("action") or "",
            "information_points": [],
            "action_beats": [s.get("action")] if s.get("action") else [],
            "hold_seconds": 0,
            "shot_type": s.get("type"),
        })

    out = {
        "episode": args.episode,
        "target_duration_seconds": sum(float(s.get("duration_seconds") or 0) for s in shots),
        "source": "rhythm_plan",
        "scenes": scenes,
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)

    if args.json:
        print(json.dumps({"scenes": len(scenes),
                          "missing_location": missing_loc,
                          "missing_characters": missing_chars},
                         ensure_ascii=False, indent=1))
    else:
        print("场次账本已按配方生成：%d 场 / %.1fs"
              % (len(scenes), out["target_duration_seconds"]))
        if missing_loc:
            print("⚠️ 这些镜缺 location，导演层要补：%s" % "、".join(missing_loc))
        if missing_chars:
            print("⚠️ 这些说话人镜缺 characters，导演层要补：%s" % "、".join(missing_chars))
        print("已写", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
