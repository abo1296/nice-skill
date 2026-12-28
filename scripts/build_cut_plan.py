# -*- coding: utf-8 -*-
"""从镜头账本生成成片剪辑计划：cut_map + apply_timeline 设计稿。

账本里有两种时长：
  duration_seconds            = 成片目标（如 2–4s）
  generation_duration_seconds = 生成素材时长（本地 H3 至少 4s）

本脚本把「生成素材 → 成片目标」的裁剪写成可执行文件：
  - cut_map.json          给 audit_episode_cut 核对成片总长与镜头顺序
  - timeline_design.json  给 apply_timeline.py 提交 set_trim

用法：
  python scripts/build_cut_plan.py --shot-ledger build/shot_ledger.json \
      --out-cut-map build/cut_map.json
  python scripts/build_cut_plan.py --shot-ledger build/shot_ledger.json \
      --timeline tl-xxxxxxxx --out-cut-map build/cut_map.json \
      --out-design build/timeline_design.json
退出码：0 成功；1 账本不合法；2 缺输入。
"""
from __future__ import annotations

import argparse
import json


def _load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), None
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)


def main() -> int:
    ap = argparse.ArgumentParser(description="镜头账本 → 成片 cut_map / 时间线裁剪设计")
    ap.add_argument("--shot-ledger", required=True)
    ap.add_argument("--out-cut-map", required=True)
    ap.add_argument("--timeline", help="ArcReel 时间线 id；给了才会写 --out-design")
    ap.add_argument("--out-design", help="apply_timeline.py 可用的设计稿 JSON")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.out_design and not args.timeline:
        print("❌ 写设计稿必须同时给 --timeline <时间线 id>")
        return 2
    ledger, error = _load(args.shot_ledger)
    if ledger is None:
        print("❌ 读取镜头账本失败：%s" % error)
        return 2
    shots = ledger.get("shots") or []
    if not shots:
        print("❌ 镜头账本没有 shots")
        return 1

    fails = []
    cut_rows, trims, reasons = [], {}, {}
    seen = set()
    cursor = 0.0
    for index, shot in enumerate(shots, 1):
        sid = str(shot.get("shot_id") or shot.get("scene_id") or "").strip()
        if not sid:
            fails.append("第 %d 镜缺 shot_id" % index)
            continue
        if sid in seen:
            fails.append("shot_id 重复：%s" % sid)
            continue
        seen.add(sid)
        try:
            final = float(shot.get("duration_seconds") or 0)
            generation = float(shot.get("generation_duration_seconds", final) or 0)
        except (TypeError, ValueError):
            fails.append("%s 时长不是数字" % sid)
            continue
        if final <= 0:
            fails.append("%s 成片目标时长必须为正" % sid)
            continue
        if generation <= 0:
            fails.append("%s 生成素材时长必须为正" % sid)
            continue
        if final > generation + 0.01:
            fails.append("%s 成片目标 %.2fs 长于素材 %.2fs，无法裁出来"
                         % (sid, final, generation))
            continue
        cut_rows.append({"shot_id": sid,
                         "start": round(cursor, 3),
                         "end": round(cursor + final, 3)})
        trims[sid] = {"source_in": 0.0, "source_out": round(final, 3)}
        reasons[sid] = "成片目标 %.2fs；素材 %.2fs，保留开头 %.2fs" % (
            final, generation, final)
        cursor += final

    if fails:
        for failure in fails:
            print("❌", failure)
        print("未写剪辑计划。")
        return 1

    cut_map = {"shots": cut_rows}
    with open(args.out_cut_map, "w", encoding="utf-8") as fh:
        json.dump(cut_map, fh, ensure_ascii=False, indent=1)

    design_path = None
    if args.out_design:
        design = {"timeline": args.timeline, "trims": trims, "reasons": reasons,
                  "summary": "配方成片时长裁切（build_cut_plan.py 生成）"}
        with open(args.out_design, "w", encoding="utf-8") as fh:
            json.dump(design, fh, ensure_ascii=False, indent=1)
        design_path = args.out_design

    payload = {"shots": len(cut_rows),
               "end": round(cursor, 3),
               "cut_map": args.out_cut_map,
               "design": design_path}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("剪辑计划已生成：%d 镜 / %.2fs" % (len(cut_rows), cursor))
        print("  cut_map：%s" % args.out_cut_map)
        if design_path:
            print("  设计稿 ：%s" % design_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
