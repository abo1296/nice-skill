# -*- coding: utf-8 -*-
"""配方使用审计（v3.6.59）。

硬规矩：写逐镜 exec 时，每个镜头必须二选一——
  - 声明 `recipe：<id>` + `recipe_vars：k=v；…`（配方接管的镜头）
  - 声明 `recipe：none` + `recipe_none_reason：<为什么不用>`（手写镜头）

检查：
  - 缺声明 / none 没写理由 / 同一镜多行 recipe → FAIL
  - recipe id 不在 shot_recipes.json → FAIL
  - 组合/项目配方写进 exec（没有 template.action）→ FAIL
  - 用了配方但没有 action：行 → FAIL
  - 配方模板需要的变量没给 → FAIL
  - **同一 recipe_none_reason 重复 ≥3 次 → FAIL**（v3.6.122：防整片复制同一条理由绕开配方库）
  - **recipe:none 占镜头数 >50% → WARN**（v3.6.122：提示配方可能不匹配本片形态）
  - `--allow-missing`：缺声明降为 WARN（只给旧稿兜底）

用法：
  python audit_recipe_usage.py ep1-导演生产稿.md
  python audit_recipe_usage.py ep1-导演生产稿.md --allow-missing
  python audit_recipe_usage.py ep1-导演生产稿.md --json
退出码：有 FAIL → 1。
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import recipe_apply  # noqa: E402

LIB = HERE.parent / "references" / "recipe-library"
# 只有 shot_recipes.json 里的配方能被 exec 的 `recipe：` 展开；
# 组合/项目配方是规划文档，写进 exec 会在展开阶段失败。
FILES = ["shot_recipes.json"]
BLOCK_SPLIT = re.compile(r"(?m)^(?=### )")
RECIPE_LINE = re.compile(r"^recipe：\s*(\S+)\s*$", re.M)
VARS_LINE = re.compile(r"^recipe_vars：\s*(.+)$", re.M)
NONE_REASON = re.compile(r"^recipe_none_reason[：:]\s*(.+)$", re.M)
HEADING = re.compile(r"^###\s+(.+)$", re.M)
ACTION_LINE = re.compile(r"^action：", re.M)


def _load_library():
    items = {}
    for name in FILES:
        path = LIB / name
        if not path.is_file():
            continue
        with io.open(path, encoding="utf-8") as f:
            for item in json.load(f):
                rid = str(item.get("id") or "")
                if rid:
                    items[rid] = item
    return items


def _parse_vars(raw: str) -> dict:
    """`a=1｜b=2` 优先用全角竖线；旧稿仍兼容 `；`/`;`。

    变量值里含中文分号（动作描述很常见）时必须用 `｜`，否则会被切开。
    """
    parts = raw.split("｜") if "｜" in raw else re.split(r"[；;]", raw)
    out = {}
    for part in parts:
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        key = key.strip()
        if key:
            out[key] = value.strip()
    return out


def _sid(block: str) -> str:
    m = HEADING.search(block)
    if not m:
        return "?"
    return m.group(1).strip().split("｜")[0].strip()


def _load_project(path):
    p = Path(path)
    if p.is_dir():
        p = p / "project.json"
    with io.open(p, encoding="utf-8") as f:
        data = json.load(f)

    def keys(name):
        value = data.get(name)
        return set(value.keys()) if isinstance(value, dict) else set()

    characters = data.get("characters")
    aliases = set()
    if isinstance(characters, dict):
        for item in characters.values():
            if isinstance(item, dict):
                aliases.update(item.get("aliases") or [])
    return {
        "characters": keys("characters"),
        "character_aliases": aliases,
        "scenes": keys("scenes"),
        "props": keys("props") | keys("products"),
    }


def _clean_name(value: str) -> str:
    return re.sub(r"^[A-Z]\d+\s*", "", value.strip())


def _check_assets(sid, vars_map, project, fails, warns):
    char_prefix = ("character", "interviewee", "interviewer", "performer",
                   "athlete", "crowd", "pet", "subject", "target")
    prop_prefix = ("prop", "product", "weapon", "package", "device",
                   "hand_object", "writing_tool", "paper", "ingredient",
                   "food", "vessel", "object")
    for key, raw in vars_map.items():
        value = _clean_name(str(raw))
        if key.startswith(char_prefix):
            if value in project["characters"] or value in project["character_aliases"]:
                continue
            fails.append("%s 变量 %s=%s 不在项目角色表（先登记资产）"
                         % (sid, key, value))
        elif key.startswith(prop_prefix):
            if value in project["props"]:
                continue
            fails.append("%s 变量 %s=%s 不在项目道具/产品表（先登记资产）"
                         % (sid, key, value))
        elif key.startswith("scene"):
            if not project["scenes"]:
                continue
            if not any(name in str(raw) for name in project["scenes"]):
                warns.append("%s 的 %s 没匹配到任何已登记场景名（确认锚点是否写清）"
                             % (sid, key))


def audit(text: str, library: dict, allow_missing: bool = False, project=None):
    fails, warns = [], []
    total = declared = none_count = 0
    none_reasons = []

    for block in BLOCK_SPLIT.split(text):
        if "**exec**" not in block:
            continue
        total += 1
        sid = _sid(block)
        ids = RECIPE_LINE.findall(block)
        if len(ids) > 1:
            fails.append("%s 写了 %d 行 recipe：，只能留一行" % (sid, len(ids)))
            continue
        rid = ids[0] if ids else ""
        is_none = rid.lower() == "none"
        m_reason = NONE_REASON.search(block)
        reason = m_reason.group(1).strip() if m_reason else ""

        if not rid:
            msg = "%s 未声明 recipe，也没有 recipe：none + 理由" % sid
            if allow_missing:
                warns.append(msg)
            else:
                fails.append(msg)
            continue

        if is_none:
            none_count += 1
            if not reason:
                fails.append("%s 声明了 recipe：none，但缺 recipe_none_reason" % sid)
            elif len(reason) < 6 or reason.strip() in ("无", "不用", "不想用", "没必要"):
                fails.append("%s 的 recipe_none_reason 太笼统：%s（写清为什么这类镜头不适合套配方）"
                             % (sid, reason))
            else:
                none_reasons.append(re.sub(r"\s+", "", reason))
            continue

        declared += 1
        if rid not in library:
            fails.append("%s 引用了不存在的配方 %s" % (sid, rid))
            continue

        m_vars = VARS_LINE.search(block)
        vars_map = _parse_vars(m_vars.group(1)) if m_vars else {}
        if project:
            _check_assets(sid, vars_map, project, fails, warns)
        template = library[rid].get("template") or {}
        if not template:
            fails.append("%s 的配方 %s 没有 template，无法展开" % (sid, rid))
            continue
        if not template.get("action"):
            fails.append("%s 的配方 %s 不是镜头配方（没有 template.action）；"
                         "组合/项目配方只能当规划，不能写进 exec" % (sid, rid))
            continue
        if not ACTION_LINE.search(block):
            fails.append("%s 用了配方 %s，但 exec 里没有 action：行；"
                         "recipe_expand 只会替换已有 action 行" % (sid, rid))
            continue
        missing = set()
        filled = recipe_apply.fill(template, vars_map, missing)
        if missing:
            fails.append("%s 的配方 %s 缺变量：%s"
                         % (sid, rid, "、".join(sorted(missing))))
            continue

        # 配方动作的时间码不能超过本镜时长（防止 4s 镜头套 12s 配方）
        m_sec = re.search(r"(\d+)\s*秒", block)
        action = filled.get("action") or ""
        ends = [int(x) for x in re.findall(r"\d+\s*[–-]\s*(\d+)\s*s", action)]
        if m_sec and ends and max(ends) > int(m_sec.group(1)):
            fails.append("%s 配方动作到 %ds，但本镜只有 %ss"
                         % (sid, max(ends), m_sec.group(1)))

    counts = Counter(none_reasons)
    duplicates = [{"reason": reason, "count": count}
                  for reason, count in counts.items() if count >= 3]
    for item in duplicates:
        fails.append("recipe_none_reason 重复 %d 次：%s（每镜要单独判断，不能复制同一条理由）"
                     % (item["count"], item["reason"]))
    if total >= 4 and none_count / total > 0.5:
        warns.append("recipe:none 占 %d/%d（>50%%）：确认不是整片绕开配方库；"
                     "如果项目形态确实不适合配方，在交付说明里写清原因"
                     % (none_count, total))

    return {
        "shots": total,
        "declared": declared,
        "none": none_count,
        "none_ratio": round(none_count / total, 3) if total else 0.0,
        "duplicate_reasons": duplicates,
        "fails": fails,
        "warns": warns,
    }


def main():
    ap = argparse.ArgumentParser(description="配方使用审计")
    ap.add_argument("source", help="导演生产稿 .md")
    ap.add_argument("--allow-missing", action="store_true",
                    help="缺声明只 WARN（旧稿兜底；新稿别用）")
    ap.add_argument("--project", default=None,
                    help="项目目录或 project.json；给了就查角色/道具/场景是否登记")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    text = io.open(args.source, encoding="utf-8").read()
    project = _load_project(args.project) if args.project else None
    report = audit(text, _load_library(), args.allow_missing, project)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print("=" * 60)
        print("配方使用审计")
        print("=" * 60)
        print("镜头数：%d ｜ recipe：%d ｜ none：%d"
              % (report["shots"], report["declared"], report["none"]))
        for f in report["fails"]:
            print("  ❌ " + f)
        for w in report["warns"]:
            print("  ⚠️  " + w)
        print("结果：%d FAIL / %d WARN" % (len(report["fails"]), len(report["warns"])))
    raise SystemExit(1 if report["fails"] else 0)


if __name__ == "__main__":
    main()
