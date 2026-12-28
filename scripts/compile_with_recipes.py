# -*- coding: utf-8 -*-
"""一键：展开生产稿里的 recipe → 编译 script_plan → 编译 prompts（v3.6.55）。

用法：
  python compile_with_recipes.py ep1-导演生产稿.md --episode 1 \
      --out-plan build/script_plan.json --out-prompts build/prompts.json

等价于：
  python audit_recipe_usage.py ep1-导演生产稿.md   # 不过就停
  python recipe_expand.py ep1-导演生产稿.md --out build/ep1-expanded.md
  python compile_script_plan.py build/ep1-expanded.md --episode 1 --out build/script_plan.json
  python compile_prompts.py build/ep1-expanded.md --episode 1 --out build/prompts.json
"""
from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import recipe_expand  # noqa: E402


def _run(cmd):
    print("\n$ " + " ".join(str(x) for x in cmd), flush=True)
    p = subprocess.run(cmd, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise SystemExit("命令失败（exit %s）：%s" % (p.returncode, " ".join(str(x) for x in cmd)))


def main():
    ap = argparse.ArgumentParser(description="展开 recipe 并一键编译")
    ap.add_argument("source", help="导演生产稿 .md")
    ap.add_argument("--episode", type=int, default=1)
    ap.add_argument("--expanded", default="build/ep1-expanded.md")
    ap.add_argument("--out-plan", default="build/script_plan.json")
    ap.add_argument("--out-prompts", default="build/prompts.json")
    ap.add_argument("--shot-ledger", help="镜头账本；把生成时长传给 script_plan 编译器")
    ap.add_argument("--allow-missing-recipes", action="store_true",
                    help="旧稿兜底：未声明 recipe 的镜头只 WARN（新稿别用）")
    ap.add_argument("--usage", default="build/recipe_usage.json",
                    help="镜头→配方对照表；run_videos 出片后据此标验证")
    ap.add_argument("--no-usage", action="store_true", help="不写对照表")
    args = ap.parse_args()

    py = sys.executable
    audit_cmd = [py, str(HERE / "audit_recipe_usage.py"), args.source]
    if args.allow_missing_recipes:
        audit_cmd.append("--allow-missing")
    _run(audit_cmd)

    text = io.open(args.source, encoding="utf-8").read()
    result, expanded = recipe_expand.expand(text)
    Path(args.expanded).parent.mkdir(parents=True, exist_ok=True)
    io.open(args.expanded, "w", encoding="utf-8").write(result)
    print("recipe 已展开 %d 个：%s" % (len(expanded), "、".join(expanded) or "（无）"))
    print("展开稿：%s" % args.expanded)

    if not args.no_usage:
        usage = recipe_expand.usage(text)
        Path(args.usage).parent.mkdir(parents=True, exist_ok=True)
        Path(args.usage).write_text(
            json.dumps(usage, ensure_ascii=False, indent=1), encoding="utf-8")
        print("配方对照：%s（%d 镜）" % (args.usage, len(usage)))

    compile_plan = [py, str(HERE / "compile_script_plan.py"), args.expanded,
                    "--episode", str(args.episode), "--out", args.out_plan]
    if args.shot_ledger:
        compile_plan += ["--shot-ledger", args.shot_ledger]
    _run(compile_plan)
    compile_prompts = [py, str(HERE / "compile_prompts.py"), args.expanded,
                       "--episode", str(args.episode), "--out", args.out_prompts]
    if args.shot_ledger:
        compile_prompts += ["--shot-ledger", args.shot_ledger]
    _run(compile_prompts)
    print("\n✅ 编译完成：%s / %s" % (args.out_plan, args.out_prompts))


if __name__ == "__main__":
    main()
