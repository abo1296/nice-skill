# -*- coding: utf-8 -*-
"""读取 ArcReel 的唯一状态机：get_workflow_plan（只读）。

为什么要有这个脚本：
  ArcReel 自带 `get_workflow_plan`，它的 `status.operations` / `steps[].state` /
  `next_action` / `blockers` 才是唯一权威。项目里只要再维护一套固定 SOP，
  就会出现「配方 30 镜、下游 14 镜」这种两套账，以及抢跑、漏步、状态靠猜。
  本脚本只读：拉计划 → 落盘 → 打印下一步；不提交任何生成、不改服务器状态。

用法：
  python scripts/workflow_status.py --project <项目名>
  python scripts/workflow_status.py --project <项目名> --episode-id 1
  python scripts/workflow_status.py --project <项目名> --episode-id 1 \
      --confirmed-request-durations '{"E1S01": 4}'

产物：
  <work-dir>/build/workflow_plan.json   原始计划（每次覆盖）
  <work-dir>/build/workflow_skips.json  【可选，人工维护】故意跳过的步骤与原因

workflow_skips.json 示例（step 对应计划 steps[].id，action 对应动作名）：
  {
    "skipped": [
      {"step": "script_plan_content", "action": "generate_script_plan",
       "reason": "云端文本红线：本地 compile_script_plan.py 编译"},
      {"step": "final_script", "action": "generate_episode_script",
       "reason": "云端文本红线：本地 compile_prompts.py 编译"},
      {"step": "audio", "action": "generate_narration_audio",
       "reason": "云端 TTS 付费：本地 IndexTTS"}
    ]
  }
  只标注、不伪装完成：命中且未完成的步骤显示「<state>/本地替代」并打印原因；
  命中且服务器显示 completed 的注明「本地替代已完成」（文件存在，步进不靠猜）。

退出码：0 正常；1 计划里有 blockers；2 RPC / 输入 / 返回结构错误。
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mcp as arcreel_mcp  # noqa: E402


class PlanError(RuntimeError):
    pass


def load_json_arg(value, label):
    """--confirmed-request-durations 支持 JSON 字符串或 @file.json。"""
    if value is None:
        return None
    text = value
    if value.startswith("@"):
        with open(value[1:], encoding="utf-8-sig") as fh:
            text = fh.read()
    try:
        return json.loads(text)
    except ValueError as exc:
        raise PlanError("%s 不是合法 JSON：%s" % (label, exc))


def fetch(project, episode_id=None, durations=None):
    args = {"project": project}
    if episode_id is not None:
        args["episode_id"] = episode_id
    if durations is not None:
        args["confirmed_request_durations"] = durations
    try:
        res = arcreel_mcp.call("get_workflow_plan", args)
    except Exception as exc:  # noqa: BLE001
        raise PlanError("调用 get_workflow_plan 失败：%s" % exc)
    if res.get("_rpc_error"):
        raise PlanError("get_workflow_plan RPC 错误：%s"
                        % json.dumps(res["_rpc_error"], ensure_ascii=False))
    if res.get("_isError"):
        raise PlanError("get_workflow_plan 返回 isError：%s"
                        % (res.get("_text") or "").strip()[:800])
    plan = res.get("workflow_plan")
    if not isinstance(plan, dict):
        text = res.get("_text")
        if text:
            try:
                parsed = json.loads(text)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                plan = parsed.get("workflow_plan", parsed)
    if not isinstance(plan, dict) or "status" not in plan:
        raise PlanError("返回里找不到 workflow_plan.status；工具返回：%s"
                        % json.dumps(res, ensure_ascii=False)[:800])
    return plan


def load_skips(path):
    if not path or not os.path.isfile(path):
        return []
    try:
        with open(path, encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise PlanError("workflow_skips.json 读不了：%s" % exc)
    items = data.get("skipped") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise PlanError("workflow_skips.json 需要 {\"skipped\": [...]} 或列表")
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        action = (item.get("action") or "").strip()
        step = (item.get("step") or "").strip()
        if not action and not step:
            continue
        out.append({"action": action, "step": step,
                    "reason": (item.get("reason") or "").strip()})
    return out


def step_keys(step, action):
    keys = set()
    if step.get("id"):
        keys.add(step["id"])
    if isinstance(step.get("action"), dict) and step["action"].get("type"):
        keys.add(step["action"]["type"])
    if isinstance(action, dict) and action.get("type"):
        keys.add(action["type"])
    return keys


def match_skips(keys, skips):
    hits = []
    for skip in skips:
        if skip["action"] and skip["action"] in keys:
            hits.append(skip)
        elif skip["step"] and skip["step"] in keys:
            hits.append(skip)
    return hits


def fmt_ids(ids, limit=8):
    ids = [str(x) for x in (ids or [])]
    if not ids:
        return "-"
    if len(ids) <= limit:
        return ", ".join(ids)
    return ", ".join(ids[:limit]) + " …（共 %d 个）" % len(ids)


def artifact_flags(node, path=""):
    """收集 artifacts 里缺失/过期/阻塞的条目。"""
    flags = []

    def walk(cur, here):
        if isinstance(cur, dict):
            for key in ("missing_ids", "stale_ids", "blocked_ids"):
                values = cur.get(key)
                if isinstance(values, list) and values:
                    flags.append((here or "artifacts", key, values))
            for k, v in cur.items():
                if isinstance(v, (dict, list)):
                    walk(v, "%s.%s" % (here, k) if here else k)
        elif isinstance(cur, list):
            for idx, item in enumerate(cur):
                if isinstance(item, (dict, list)):
                    walk(item, "%s[%d]" % (here, idx))

    walk(node, path)
    return flags


def content_brief(content):
    """把 status.content 里真正影响判断的字段压成一行。"""
    if not isinstance(content, dict):
        return []
    picks = [
        ("episode_source", "源集"),
        ("episode_plan_stale", "分集计划过期"),
        ("formal_script", "正式脚本"),
        ("script_item_count", "镜头/单元数"),
        ("pending_authoring_ids", "待作者"),
        ("needs_replan_ids", "需重规划"),
        ("unregistered_references", "未登记引用"),
        ("referenced_assets_without_sheet", "缺资产图"),
        ("referenced_asset_sheets_stale", "资产图过期"),
        ("referenced_assets_without_description", "资产缺描述"),
        ("episode_complete", "本集完成"),
        ("project_complete", "项目完成"),
    ]
    parts = []
    for key, label in picks:
        if key not in content:
            continue
        value = content[key]
        if isinstance(value, list):
            if value:
                parts.append("%s=%s" % (label, fmt_ids(value, 5)))
        else:
            parts.append("%s=%s" % (label, value))
    return parts


def print_plan(plan, project, episode_id, skips, out_path, skips_path):
    status = plan.get("status") or {}
    target = status.get("target") or {}
    project_info = status.get("project") or {}
    content = status.get("content") or {}
    operations = status.get("operations") or {}
    steps = plan.get("steps") or []
    next_action = plan.get("next_action")
    alternatives = plan.get("next_alternatives") or []
    blockers = plan.get("blockers") or status.get("blockers") or []
    problems = plan.get("problems") or status.get("issues") or []

    print("=" * 68)
    print("ArcReel 工作流计划（唯一状态机，只读）")
    print("=" * 68)
    print("项目：%s ｜ 集：%s ｜ revision：%s"
          % (project, target.get("episode", episode_id if episode_id is not None else "-"),
             (status.get("project_revision") or "-")[:28]))
    print("模式：%s / %s ｜ 宫格：%s"
          % (project_info.get("content_mode", "-"),
             project_info.get("generation_mode", "-"),
             "on" if project_info.get("grid_storyboard") else "off"))
    brief = content_brief(content)
    if brief:
        print("内容：" + " ｜ ".join(brief))

    skip_hits = []
    print("")
    print("-" * 68)
    print("步骤账本（state 由服务器判定；本脚本不重算）")
    print("-" * 68)
    print("  %-24s %-12s %-4s %-24s %-6s %s"
          % ("步骤", "状态", "必做", "动作", "待办", "问题"))
    for step in steps:
        step_id = step.get("id", "-")
        state = step.get("state", "-")
        action = step.get("action") or {}
        keys = step_keys(step, action)
        hits = match_skips(keys, skips)
        label = state
        notes = []
        if hits:
            reasons = "；".join(h["reason"] or "未写原因" for h in hits)
            if state == "completed":
                # 服务器已按产物判完成：典型的本地编译文件被当成云端产物。
                # 不报「过期」，只注明这一步由本地替代完成。
                notes.append("本地替代已完成（%s）" % reasons)
            else:
                label = "%s/本地替代" % state
                notes.append(reasons)
                skip_hits.append((step_id, hits))
        req = "✓" if step.get("required") else ""
        requested = step.get("requested_ids") or []
        flags = artifact_flags(step.get("artifacts"))
        flag_bits = []
        for path, key, vals in flags:
            name = {"missing_ids": "缺", "stale_ids": "过期", "blocked_ids": "阻塞"}[key]
            flag_bits.append("%s %s%d" % (path, name, len(vals)))
        probs = step.get("problems") or []
        problem_text = "；".join(str(p) for p in probs[:2]) if probs else ""
        print("  %-24s %-12s %-4s %-24s %-6s %s"
              % (step_id, label, req, action.get("type") or "-",
                 len(requested) if requested else "-",
                 "；".join(flag_bits + ([problem_text] if problem_text else [])
                          + notes) or "-"))
    print("")
    print("运行域（status.operations）：")
    for name, info in operations.items():
        if not isinstance(info, dict):
            print("  %-24s %s" % (name, info))
            continue
        reason = info.get("reason")
        print("  %-24s %-12s %s"
              % (name, info.get("state", "-"), "（%s）" % reason if reason else ""))
    print("")
    print("-" * 68)
    if blockers:
        print("❌ BLOCKERS（非空就停，别绕过）：")
        for item in blockers:
            print("  - %s" % json.dumps(item, ensure_ascii=False))
    else:
        print("阻塞：无")
    if problems:
        print("⚠️ 问题：")
        for item in problems:
            print("  - %s" % json.dumps(item, ensure_ascii=False))
    if skip_hits:
        print("")
        print("⏭ 故意跳过的步骤（本地红线/付费规避，来自 %s）：" % skips_path)
        for step_id, hits in skip_hits:
            for hit in hits:
                key = hit["action"] or hit["step"]
                print("  - %s（%s）：%s" % (step_id, key, hit["reason"] or "未写原因"))
    print("")
    if isinstance(next_action, dict) and next_action.get("type"):
        ntype = next_action["type"]
        hits = match_skips({ntype}, skips)
        print("下一步：%s" % ntype)
        args = next_action.get("args") or {}
        if args:
            print("  参数：%s" % json.dumps(args, ensure_ascii=False))
        if next_action.get("reason"):
            print("  原因：%s" % next_action["reason"])
        requested = next_action.get("requested_ids") or []
        if requested:
            print("  要动的单元：%s" % fmt_ids(requested, 10))
        print("  需要确认：%s" % ("是" if next_action.get("requires_confirmation") else "否"))
        if alternatives:
            print("  备选：%s" % "；".join(
                str(a.get("type", a)) if isinstance(a, dict) else str(a)
                for a in alternatives))
        if hits:
            print("  ⚠️ 该动作在 skips 里：%s。不要执行，按本地路径走。"
                  % "；".join(h["reason"] or "未写原因" for h in hits))
    else:
        print("下一步：无（计划没有给出 next_action）")
        if alternatives:
            print("  备选：%s" % "；".join(
                str(a.get("type", a)) if isinstance(a, dict) else str(a)
                for a in alternatives))
    print("")
    print("计划已存：%s" % out_path)
    print("跳表（可选）：%s%s" % (skips_path,
                                "" if os.path.isfile(skips_path) else "（不存在，未记录任何跳过项）"))
    return bool(blockers)


def main():
    ap = argparse.ArgumentParser(description="读取 ArcReel get_workflow_plan（只读）")
    ap.add_argument("--project", required=True, help="ArcReel 项目名")
    ap.add_argument("--episode-id", type=int, default=None)
    ap.add_argument("--confirmed-request-durations", default=None,
                    help="JSON 字符串或 @file.json；透传给 get_workflow_plan")
    ap.add_argument("--work-dir", default=None,
                    help="本地工作目录（默认当前目录）；产物写到它的 build/")
    ap.add_argument("--out", default=None,
                    help="计划落盘路径（默认 <work-dir>/build/workflow_plan.json）")
    ap.add_argument("--skips", default=None,
                    help="跳表路径（默认 <work-dir>/build/workflow_skips.json）")
    ap.add_argument("--no-write", action="store_true", help="只打印，不落盘")
    ap.add_argument("--json", action="store_true", help="额外打印 payload JSON")
    args = ap.parse_args()

    work_dir = os.path.abspath(args.work_dir or os.getcwd())
    build = os.path.join(work_dir, "build")
    out_path = args.out or os.path.join(build, "workflow_plan.json")
    skips_path = args.skips or os.path.join(build, "workflow_skips.json")

    try:
        durations = load_json_arg(args.confirmed_request_durations,
                                  "--confirmed-request-durations")
        skips = load_skips(skips_path)
        plan = fetch(args.project, args.episode_id, durations)
    except (PlanError, OSError) as exc:
        print("❌ %s" % exc)
        return 2

    if not args.no_write:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        payload = {
            "fetched_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "project": args.project,
            "episode_id": args.episode_id,
            "workflow_plan": plan,
        }
        with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)

    has_blockers = print_plan(plan, args.project, args.episode_id, skips,
                              out_path, skips_path)
    if args.json:
        print(json.dumps({"project": args.project, "episode_id": args.episode_id,
                          "workflow_plan": plan, "skips": skips},
                         ensure_ascii=False, indent=2))
    return 1 if has_blockers else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
