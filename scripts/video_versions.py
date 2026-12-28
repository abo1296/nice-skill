# -*- coding: utf-8 -*-
"""视频版本清单 / 选版（v3.6.45）。

数据源：<项目>/versions/versions.json（ArcReel 的真实版本账本）。
默认只读；`--select` 才调用 MCP `select_video_version` 切换 current。

用法：
  # 列全部
  python video_versions.py --project reborn-revenge-v2

  # 只看关键镜：开场 / 中间 / 结尾
  python video_versions.py --project reborn-revenge-v2 --key-shots

  # 只看某几镜，并显示每版 prompt 首行
  python video_versions.py --project reborn-revenge-v2 --units E1S01,E1S05 --prompt

  # 写 Markdown 审片表
  python video_versions.py --project reborn-revenge-v2 --key-shots --report build/versions.md

  # 选定版本（显式操作，会调 MCP）
  python video_versions.py --project reborn-revenge-v2 --select E1S01=2
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcp  # noqa: E402

DEFAULT_ROOT = os.environ.get(
    "ARCREEL_PROJECTS_ROOT", os.path.join(os.path.expanduser("~"), "ArcReel", "deploy", "projects", "projects"))


def _natural_key(s):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", s)]


def _project_dir(args):
    if args.project_dir:
        return os.path.abspath(args.project_dir)
    if not args.project:
        raise SystemExit("❌ 必须给 --project 或 --project-dir")
    return os.path.join(args.root, args.project)


def _load_units(pdir):
    path = os.path.join(pdir, "versions", "versions.json")
    if not os.path.isfile(path):
        raise SystemExit("❌ 找不到版本账本：%s" % path)
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    units = {}
    for table in ("videos", "reference_videos"):
        for uid, item in (data.get(table) or {}).items():
            if isinstance(item, dict):
                units[uid] = item
    return units


def _pick_units(units, args):
    if args.units:
        wanted = [x.strip() for x in args.units.split(",") if x.strip()]
        missing = [x for x in wanted if x not in units]
        if missing:
            raise SystemExit("❌ 这些单元没有版本记录：%s" % "、".join(missing))
        return wanted
    ids = sorted(units.keys(), key=_natural_key)
    if args.key_shots and ids:
        picks = [ids[0], ids[len(ids) // 2], ids[-1]]
        out = []
        for x in picks:
            if x not in out:
                out.append(x)
        return out
    return ids


def _first_line(text, width=80):
    line = (text or "").replace("\r", "").split("\n")[0].strip()
    return line[:width]


def _rows(units, ids, min_versions):
    rows = []
    for uid in ids:
        item = units[uid]
        versions = item.get("versions") or []
        if len(versions) < min_versions:
            continue
        rows.append({
            "unit_id": uid,
            "current_version": item.get("current_version"),
            "count": len(versions),
            "versions": versions,
        })
    return rows


def _print_table(rows, show_prompt):
    print("%-10s %-8s %-8s %-10s %s" % ("单元", "当前", "版本数", "时长", "文件"))
    print("-" * 96)
    for r in rows:
        for v in r["versions"]:
            mark = "*" if v.get("version") == r["current_version"] else " "
            print("%s%-9s %-8s %-8s %-10s %s" % (
                mark, r["unit_id"], v.get("version"), r["count"],
                v.get("duration_seconds"), v.get("file")))
            if show_prompt:
                print("           prompt: %s" % _first_line(v.get("prompt")))
    print("-" * 96)
    print("共 %d 个单元；* = current" % len(rows))


def _write_report(path, rows, show_prompt):
    lines = ["# 视频版本清单\n",
             "| 单元 | 当前 | 版本 | 时长(s) | 文件 | 备注 |",
             "|---|---|---|---|---|---|"]
    for r in rows:
        for v in r["versions"]:
            lines.append("| %s | %s | %s | %s | %s | %s |" % (
                r["unit_id"], r["current_version"], v.get("version"),
                v.get("duration_seconds"), v.get("file"),
                (v.get("prompt") or "").split("\n")[0][:60] if show_prompt else ""))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def _select(project, pairs):
    if not project:
        raise SystemExit("❌ --select 必须配合 --project（MCP 要项目名）")
    for pair in pairs:
        if "=" not in pair:
            raise SystemExit("❌ --select 格式是 unit=version，例如 E1S01=2")
        uid, ver = pair.rsplit("=", 1)
        try:
            ver = int(ver)
        except ValueError:
            raise SystemExit("❌ 版本号必须是整数：%s" % pair)
        res = mcp.call("select_video_version",
                       {"project": project, "unit_id": uid.strip(), "version": ver})
        print("select %s -> v%s：%s" % (uid.strip(), ver, json.dumps(res, ensure_ascii=False)))


def main():
    ap = argparse.ArgumentParser(description="视频版本清单 / 选版")
    ap.add_argument("--project", help="ArcReel 项目名（MCP 用）")
    ap.add_argument("--project-dir", help="直接指定项目目录")
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--units", help="逗号分隔的单元 ID，如 E1S01,E1S05")
    ap.add_argument("--key-shots", action="store_true", help="只看开场/中间/结尾")
    ap.add_argument("--min-versions", type=int, default=0, help="只列版本数 >= N 的单元")
    ap.add_argument("--prompt", action="store_true", help="显示每版 prompt 首行")
    ap.add_argument("--report", help="写 Markdown 审片表")
    ap.add_argument("--select", action="append", default=[], metavar="UNIT=VERSION")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    pdir = _project_dir(args)
    units = _load_units(pdir)
    ids = _pick_units(units, args)
    rows = _rows(units, ids, args.min_versions)

    if args.select:
        _select(args.project, args.select)
        return

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    else:
        _print_table(rows, args.prompt)
    if args.report:
        _write_report(args.report, rows, args.prompt)
        print("已写：%s" % args.report)


if __name__ == "__main__":
    main()
