# -*- coding: utf-8 -*-
"""素材审片薄封装：调 ArcReel `inspect_video_units`，把联系表与信号摊平成可读报告（只读）。

为什么用它，而不是自己抽帧：
  ArcReel 的 `inspect_video_units` 已经在本地算好三类信号并按版本缓存——
  BLACK（黑屏段）、FREEZE（卡帧段）、CUT（镜头切换点），还会给每个单元出联系表。
  本地再写一套抽帧/黑场检测就是第二本账。本脚本只做三件事：
  1. 调工具、落盘联系表（mcp.py 负责把图片写到磁盘）；
  2. 把 units/signals 整理成「单元 × 版本 × 时长 × 镜头 × 黑/冻区间」的表；
  3. 给可疑项打 WARN/FAIL，并写 build/footage_review.json。

用法：
  python scripts/review_footage.py --project umbrella-shirt-story --unit-ids E1S01-E1S08
  python scripts/review_footage.py --project umbrella-shirt-story --unit-ids E1S01 --version 2
  python scripts/review_footage.py --input build/footage_raw.json --out build/footage_review.json

约定：
  - 只读、不收费、不提交生成、不改版本；
  - 一次最多 24 个单元（服务器帧预算），超了会报 frame_budget_exceeded，分批调用；
  - BLACK/FREEZE 默认只 WARN（可能是有意黑场/静帧）；`--strict` 才 FAIL；
  - status=video_missing / video_unreadable 一律 FAIL。
  - 联系表图片路径在报告的 images 里；判断「错人/烧字」仍要自己看图。

退出码：0 无 FAIL；1 有 FAIL；2 RPC/输入/结构错误。
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mcp as arcreel_mcp  # noqa: E402

MAX_UNITS_PER_CALL = 24
BLACK_WARN_SECONDS = 1.0
BLACK_WARN_RATIO = 0.25
FREEZE_WARN_SECONDS = 1.5
FREEZE_WARN_RATIO = 0.35


class ReviewError(RuntimeError):
    pass


def parse_units(text):
    """'E1S01,E1S03' 或 'E1S01-E1S08' → 去重保序的 id 列表。"""
    units = []
    for raw in (text or "").split(","):
        item = raw.strip()
        if not item:
            continue
        m = re.match(r"^(.+?)(\d+)\s*-\s*(.+?)(\d+)$", item, re.I)
        if m and m.group(1).lower() == m.group(3).lower():
            prefix, start, end = m.group(1), int(m.group(2)), int(m.group(4))
            width = len(m.group(2))
            if end < start:
                raise ReviewError("单元范围倒序：%s" % item)
            for n in range(start, end + 1):
                units.append("%s%0*d" % (prefix, width, n))
        else:
            units.append(item)
    seen, out = set(), []
    for u in units:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def unwrap_payload(data):
    """structuredContent 可能包一层工具名：{"inspect_video_units": {...}}。"""
    if not isinstance(data, dict) or "units" in data:
        return data
    for key in ("inspect_video_units", "result", "value"):
        value = data.get(key)
        if isinstance(value, dict) and "units" in value:
            return value
    nested = [v for v in data.values() if isinstance(v, dict) and "units" in v]
    return nested[0] if len(nested) == 1 else data


def call_units(project, unit_ids, version=None, frames=8):
    if len(unit_ids) > MAX_UNITS_PER_CALL:
        raise ReviewError("一次最多看 %d 个单元（当前 %d）；请分批"
                          % (MAX_UNITS_PER_CALL, len(unit_ids)))
    args = {"project": project, "unit_ids": unit_ids, "frames": frames}
    if version is not None:
        args["version"] = version
    try:
        res = arcreel_mcp.call("inspect_video_units", args)
    except Exception as exc:  # noqa: BLE001
        raise ReviewError("调用 inspect_video_units 失败：%s" % exc)
    if res.get("_rpc_error"):
        raise ReviewError("inspect_video_units RPC 错误：%s"
                          % json.dumps(res["_rpc_error"], ensure_ascii=False))
    if res.get("_isError"):
        raise ReviewError("inspect_video_units 拒绝：%s"
                          % (res.get("_text") or "").strip()[:800])
    images = res.pop("_images", []) or []
    res.pop("_text", None)
    return unwrap_payload(res), images


def load_input(path):
    try:
        with open(path, encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ReviewError("--input 读不了：%s" % exc)
    if isinstance(data, dict) and "_text" in data and "units" not in data:
        try:
            data = json.loads(data["_text"])
        except ValueError:
            raise ReviewError("--input 里的 _text 不是 JSON")
    images = data.pop("_images", []) if isinstance(data, dict) else []
    return unwrap_payload(data), images or []


def spans_seconds(spans):
    return sum(max(0.0, float(s.get("end", 0)) - float(s.get("start", 0)))
               for s in (spans or []))


def fmt_spans(spans, limit=3):
    bits = []
    for s in (spans or [])[:limit]:
        bits.append("%.2f–%.2fs" % (float(s.get("start", 0)), float(s.get("end", 0))))
    if len(spans or []) > limit:
        bits.append("…")
    return ", ".join(bits) or "-"


def review_units(units, strict=False):
    findings = []
    rows = []
    for unit in units:
        uid = str(unit.get("unit_id") or "-")
        status = unit.get("status") or "-"
        signals = unit.get("signals") or {}
        duration = float(signals.get("duration_seconds") or 0)
        cuts = signals.get("cuts") or []
        shots = signals.get("shots")
        black = signals.get("black") or []
        freeze = signals.get("freeze") or []
        black_s = spans_seconds(black)
        freeze_s = spans_seconds(freeze)
        row = {"unit_id": uid, "version": unit.get("version"), "status": status,
               "duration_seconds": round(duration, 3), "shots": shots,
               "cuts": len(cuts), "black_seconds": round(black_s, 2),
               "freeze_seconds": round(freeze_s, 2),
               "black": black, "freeze": freeze,
               "available_versions": unit.get("available_versions") or [],
               "frame_count": unit.get("frame_count"),
               "detail": unit.get("detail"),
               "sheets": unit.get("sheets") or []}
        rows.append(row)
        if status != "ok":
            findings.append({"unit_id": uid, "level": "fail", "code": "status",
                             "message": "状态 %s%s" % (
                                 status,
                                 "：%s" % unit.get("detail") if unit.get("detail") else "")})
            continue
        if duration <= 0:
            findings.append({"unit_id": uid, "level": "fail", "code": "duration",
                             "message": "读不到时长"})
        if black and (black_s >= BLACK_WARN_SECONDS
                      or (duration and black_s / duration >= BLACK_WARN_RATIO)):
            findings.append({"unit_id": uid,
                             "level": "fail" if strict else "warn", "code": "black",
                             "message": "黑屏 %.2fs（%.0f%%）：%s；先看联系表确认是否有意黑场"
                                        % (black_s, (black_s / duration * 100) if duration else 0,
                                           fmt_spans(black))})
        if freeze and (freeze_s >= FREEZE_WARN_SECONDS
                       or (duration and freeze_s / duration >= FREEZE_WARN_RATIO)):
            findings.append({"unit_id": uid,
                             "level": "fail" if strict else "warn", "code": "freeze",
                             "message": "卡帧 %.2fs（%.0f%%）：%s；确认是定格还是生成失败"
                                        % (freeze_s, (freeze_s / duration * 100) if duration else 0,
                                           fmt_spans(freeze))})
    return rows, findings


def print_report(project, rows, findings, images, out_path):
    print("=" * 76)
    print("素材审片（inspect_video_units，只读）")
    print("=" * 76)
    print("项目：%s ｜ 单元 %d" % (project or "-", len(rows)))
    print("")
    print("  %-10s %-4s %-14s %-8s %-4s %-4s %-10s %-10s %s"
          % ("单元", "版本", "状态", "时长", "镜头", "CUT", "BLACK", "FREEZE", "版本候选"))
    for r in rows:
        print("  %-10s %-4s %-14s %-8s %-4s %-4s %-10s %-10s %s"
              % (r["unit_id"], r["version"], r["status"],
                 "%.2fs" % r["duration_seconds"] if r["duration_seconds"] else "-",
                 r["shots"] if r["shots"] is not None else "-",
                 r["cuts"],
                 "%.2fs" % r["black_seconds"] if r["black_seconds"] else "-",
                 "%.2fs" % r["freeze_seconds"] if r["freeze_seconds"] else "-",
                 ",".join("v%s" % v for v in r["available_versions"]) or "-"))
    print("")
    for f in findings:
        mark = "❌" if f["level"] == "fail" else "⚠️"
        print("  %s %s：%s" % (mark, f["unit_id"], f["message"]))
    if not findings:
        print("  无黑屏/卡帧/状态问题（信号只作提示，错人/烧字仍要自己看图）")
    for path in images:
        print("  联系表：%s" % path)
    fails = [f for f in findings if f["level"] == "fail"]
    print("-" * 76)
    print("结果：%d 项 FAIL，%d 项 WARN ｜ 报告：%s"
          % (len(fails), len(findings) - len(fails), out_path))
    return not fails


def main():
    ap = argparse.ArgumentParser(description="素材审片（inspect_video_units 薄封装，只读）")
    ap.add_argument("--project", help="ArcReel 项目名")
    ap.add_argument("--unit-ids", help="E1S01,E1S02 或 E1S01-E1S08")
    ap.add_argument("--version", type=int, default=None,
                    help="指定版本；省略取各单元 current")
    ap.add_argument("--frames", type=int, default=8,
                    help="每单元抽帧数（1–24，默认 8）")
    ap.add_argument("--input", default=None,
                    help="离线：读取已保存的 inspect_video_units 返回 JSON")
    ap.add_argument("--work-dir", default=None,
                    help="本地工作目录（默认当前目录）；报告写到它的 build/")
    ap.add_argument("--out", default=None,
                    help="报告路径（默认 <work-dir>/build/footage_review.json）")
    ap.add_argument("--strict", action="store_true",
                    help="黑屏/卡帧也算 FAIL（默认只 WARN，先看图确认）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    work_dir = os.path.abspath(args.work_dir or os.getcwd())
    out_path = args.out or os.path.join(work_dir, "build", "footage_review.json")

    try:
        if args.input:
            data, images = load_input(args.input)
            project = args.project or (data.get("project") if isinstance(data, dict) else None)
        else:
            if not args.project or not args.unit_ids:
                ap.error("--input 模式之外必须给 --project 与 --unit-ids")
            if not 1 <= args.frames <= 24:
                ap.error("--frames 必须在 1–24")
            unit_ids = parse_units(args.unit_ids)
            if not unit_ids:
                ap.error("--unit-ids 解析后为空")
            data, images = call_units(args.project, unit_ids,
                                      args.version, args.frames)
            project = args.project
        if not isinstance(data, dict):
            raise ReviewError("返回不是 JSON 对象")
        units = data.get("units")
        if not isinstance(units, list) or not units:
            raise ReviewError("返回里没有 units；工具返回：%s"
                              % json.dumps(data, ensure_ascii=False)[:600])
    except ReviewError as exc:
        print("❌ %s" % exc)
        return 2

    rows, findings = review_units(units, strict=args.strict)
    payload = {
        "fetched_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "project": project,
        "frame_budget_per_unit": (data.get("frame_budget_per_unit")
                                  if isinstance(data, dict) else None),
        "total_frames": data.get("total_frames") if isinstance(data, dict) else None,
        "strict": bool(args.strict),
        "units": rows,
        "images": images,
        "findings": findings,
    }
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)

    ok = print_report(project, rows, findings, images, out_path)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
