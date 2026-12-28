# -*- coding: utf-8 -*-
"""从 ArcReel 官方剪辑时间线生成 cut_map（只读）。

为什么不在本地另算：
  成片的真相源是 ArcReel 的剪辑时间线（`read_timeline`）。本地再按账本推算一份
  cut_map，就是第二本账——时间线里改过 trim / 顺序 / 插删片段，本地账本不会知道。
  本脚本只把官方时间线摊平成 `audit_episode_cut` 认识的 cut_map 格式：

  {"shots": [{"shot_id": "E1S01", "start": 0.0, "end": 3.4, "clips": ["c1"]}, ...]}

  同一 unit 相邻的多段会合并成一行；不相邻则直接 FAIL（cut_map 无法一一对应）。
  可选 `--ledger` 与镜头账本对账（缺镜 / 多镜 / 顺序不一致 → FAIL）。

用法：
  python scripts/timeline_to_cut_map.py --project <项目名> --timeline <tl-id> \
      --ledger build/shot_ledger.json --out-cut-map build/cut_map.json
  python scripts/timeline_to_cut_map.py --input build/timeline_raw.json \
      --out-cut-map build/cut_map.json

退出码：0 无 FAIL；1 有 FAIL；2 输入/RPC 错误。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mcp as arcreel_mcp  # noqa: E402
from arcreel_tools import unwrap  # noqa: E402


class CutMapError(RuntimeError):
    pass


def load_input(path):
    try:
        with open(path, encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise CutMapError("--input 读不了：%s" % exc)
    if isinstance(data, dict) and "response" in data:
        data = data["response"]
    data, _images, _text = unwrap(data)
    return data


def fetch_timeline(project, timeline):
    try:
        res = arcreel_mcp.call("read_timeline",
                               {"project": project, "timeline": timeline})
    except Exception as exc:  # noqa: BLE001
        raise CutMapError("调用 read_timeline 失败：%s" % exc)
    if res.get("_rpc_error"):
        raise CutMapError("read_timeline RPC 错误：%s"
                          % json.dumps(res["_rpc_error"], ensure_ascii=False))
    if res.get("_isError"):
        raise CutMapError("read_timeline 拒绝：%s"
                          % (res.get("_text") or "").strip()[:800])
    data, _images, _text = unwrap(res)
    return data


def build_rows(clips):
    """按播放顺序把 clips 合成 cut_map 行；同 unit 必须相邻。"""
    rows = []
    fails = []
    last_unit = None
    last_row = None
    for index, clip in enumerate(clips, 1):
        cid = str(clip.get("id") or "c%d" % index)
        unit = str(clip.get("unit_id") or "").strip()
        status = clip.get("status") or "ready"
        try:
            start = float(clip.get("start") or 0)
            duration = float(clip.get("duration") or 0)
        except (TypeError, ValueError):
            fails.append("%s 的 start/duration 不是数字" % cid)
            continue
        if not unit:
            fails.append("%s 缺 unit_id" % cid)
            continue
        if status == "video_missing":
            fails.append("%s（%s）视频缺失，成片无法渲染" % (cid, unit))
            continue
        if status == "unit_deleted":
            fails.append("%s（%s）引用的单元已从脚本删除" % (cid, unit))
            continue
        if duration <= 0:
            fails.append("%s（%s）时长为 0" % (cid, unit))
            continue
        if unit == last_unit and last_row is not None:
            last_row["end"] = round(max(last_row["end"], start + duration), 3)
            last_row["clips"].append(cid)
            continue
        if unit in {row["shot_id"] for row in rows}:
            fails.append("单元 %s 在时间线里被拆成不相邻的多段（%s），"
                         "cut_map 无法一一对应；先用 edit_timeline 合并" % (unit, cid))
            continue
        row = {"shot_id": unit, "start": round(start, 3),
               "end": round(start + duration, 3), "clips": [cid]}
        rows.append(row)
        last_unit = unit
        last_row = row
    return rows, fails


def check_ledger(rows, ledger):
    fails = []
    shots = ledger.get("shots") or []
    want = [str(s.get("shot_id") or s.get("scene_id") or "").strip() for s in shots]
    want = [sid for sid in want if sid]
    got = [row["shot_id"] for row in rows]
    missing = [sid for sid in want if sid not in got]
    unknown = [sid for sid in got if sid not in want]
    if missing:
        fails.append("时间线漏镜（账本有、时间线没有）：%s" % "、".join(missing))
    if unknown:
        fails.append("时间线多镜（时间线有、账本没有）：%s" % "、".join(unknown))
    if not missing and not unknown:
        idx = {sid: i for i, sid in enumerate(want)}
        seq = [idx[sid] for sid in got if sid in idx]
        if seq != sorted(seq):
            fails.append("时间线镜头顺序与镜头账本不一致")
    return fails


def main():
    ap = argparse.ArgumentParser(description="官方剪辑时间线 → cut_map（只读）")
    ap.add_argument("--project", help="ArcReel 项目名")
    ap.add_argument("--timeline", help="时间线 id")
    ap.add_argument("--input", default=None,
                    help="离线：读取已保存的 read_timeline 返回 JSON")
    ap.add_argument("--ledger", default=None, help="可选：镜头账本，用于对账")
    ap.add_argument("--out-cut-map", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        if args.input:
            data = load_input(args.input)
        else:
            if not args.project or not args.timeline:
                ap.error("--input 模式之外必须给 --project 与 --timeline")
            data = fetch_timeline(args.project, args.timeline)
        if not isinstance(data, dict):
            raise CutMapError("时间线返回不是 JSON 对象")
        clips = data.get("clips")
        if not isinstance(clips, list) or not clips:
            raise CutMapError("时间线没有 clips；返回：%s"
                              % json.dumps(data, ensure_ascii=False)[:600])
    except CutMapError as exc:
        print("❌ %s" % exc, file=sys.stderr)
        return 2

    rows, fails = build_rows(clips)
    blocking = [issue for issue in (data.get("issues") or [])
                if (issue.get("severity") or "") == "blocking"]
    for issue in blocking:
        fails.append("时间线 blocking issue：%s %s"
                     % (issue.get("code", ""), issue.get("applies_to", "")))
    if args.ledger:
        try:
            with open(args.ledger, encoding="utf-8-sig") as fh:
                ledger = json.load(fh)
        except (OSError, ValueError) as exc:
            print("❌ 镜头账本读不了：%s" % exc, file=sys.stderr)
            return 2
        fails.extend(check_ledger(rows, ledger))

    if fails:
        for failure in fails:
            print("❌", failure)
        print("未写 cut_map。")
        return 1

    duration = data.get("duration")
    if duration is None:
        duration = rows[-1]["end"] if rows else 0
    cut_map = {"source": "arcReel_timeline",
               "timeline": data.get("timeline_id") or args.timeline,
               "revision": data.get("revision"),
               "duration": round(float(duration or 0), 3),
               "shots": rows}
    os.makedirs(os.path.dirname(os.path.abspath(args.out_cut_map)), exist_ok=True)
    with open(args.out_cut_map, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(cut_map, fh, ensure_ascii=False, indent=1)

    if args.json:
        print(json.dumps(cut_map, ensure_ascii=False, indent=2))
    else:
        print("cut_map 已生成：%d 镜 / %.2fs" % (len(rows), float(duration or 0)))
        for row in rows:
            print("  %-8s %7.2f–%7.2fs  %s"
                  % (row["shot_id"], row["start"], row["end"],
                     ",".join(row["clips"])))
        print("  → %s" % os.path.abspath(args.out_cut_map))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
