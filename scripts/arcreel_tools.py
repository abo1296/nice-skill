# -*- coding: utf-8 -*-
"""ArcReel 官方 MCP 工具的薄封装（只转发，不加工、不另记账）。

为什么要有：
  很多步骤本可以调 ArcReel 现成的工具，却一直在手写文件/猜状态（读剧本、读时间线、
  看资产缺口、报价、渲染、导出剪映）。本脚本把这些工具收成一个入口：
  只读命令随时可跑；写命令必须显式 `--yes`；`merge-asset` 默认 dry-run。

命令（默认只读）：
  projects                     列项目
  caps                         视频模型能力与时长约束（get_video_capabilities）
  files                        列可读业务文件
  read-file --path             读业务文件
  source --path                读 source/ 源文
  script --episode-id N        读正式剧本 JSON
  script-plan --episode-id N   读 script_plan 草稿
  pending-assets [--type ...]  列缺资产图的条目
  prompt-preview --unit-id S   读送模型的最终提示词（需 --script 或 --episode-id）
  timelines                    列剪辑时间线
  timeline --timeline ID       读时间线最新修订（可 --revision）
  revisions --timeline ID      列修订历史
  bgm                          列项目 BGM
  preview-videos               视频生成预检 + 报价（generate_videos preview=true，不入队）

写命令（需 --yes）：
  create-timeline --episode-id N --name 名 [--source script|timeline] [--source-timeline ID]
  edit-timeline --timeline ID --ops-file ops.json [--base-revision N] [--summary 说明]
  render --timeline ID [--revision N] [--narration ...] [--burn-subtitles]
  jianying --timeline ID [--revision N] [--narration ...]
  restore --timeline ID --revision N
  rename-timeline --timeline ID --name 新名
  rename-asset --table characters --old-name A --new-name B
  merge-asset --table characters --source A --target B [--as-derivative] [--apply]
  patch-project --patch-file patch.json

约定：
  - `--project` 给 ArcReel 项目名；
  - `--out` 保存原始返回；`--json` 打印完整 JSON；
  - 写命令不加 `--yes` 直接拒绝（exit 2），不会碰服务器；
  - 错误（RPC / 工具拒绝）exit 2，成功 exit 0。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mcp as arcreel_mcp  # noqa: E402

READ_COMMANDS = {
    "projects", "caps", "files", "read-file", "source", "source-files",
    "script", "script-plan", "project", "batch", "pending-assets",
    "prompt-preview", "timelines", "timeline", "revisions", "bgm",
    "preview-videos",
}
WRITE_COMMANDS = {
    "create-timeline", "edit-timeline", "render", "jianying", "restore",
    "rename-timeline", "rename-asset", "merge-asset", "patch-project",
    "patch-script", "patch-meta", "edit-source", "cancel-batch",
    # 付费生成类：封装不等于自动跑，必须 --yes；generate-grid 默认只预览。
    "generate-assets", "generate-storyboards", "generate-videos",
    "generate-grid", "split-grids", "edit-images",
    # 规划 / 草稿 / 修复（本地状态写入；plan_episodes 调云端文本，按红线不接）。
    "open-draft", "patch-draft", "promote-draft", "discard-draft",
    "confirm-review", "complete-rebuild", "reset-planning", "retry-migration",
}
COMMANDS = sorted(READ_COMMANDS | WRITE_COMMANDS)


class ToolError(RuntimeError):
    pass


def _script_name(args):
    if args.script:
        return args.script
    if args.episode_id is None:
        raise ToolError("需要 --script episode_N.json 或 --episode-id N")
    return "episode_%d.json" % args.episode_id


def _unit_ids(args):
    if not args.unit_ids:
        return []
    out = []
    for raw in args.unit_ids.split(","):
        item = raw.strip()
        if item:
            out.append(item)
    return out


def _read_json_file(path, label):
    try:
        with open(path, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        raise ToolError("%s 读不了：%s" % (label, exc))


def _read_text_file(path):
    try:
        with open(path, encoding="utf-8-sig") as fh:
            return fh.read()
    except OSError as exc:
        raise ToolError("--text-file 读不了：%s" % exc)


def build_request(cmd, args):
    """命令 + 参数 → (tool_name, payload)。只做字段映射，不调网络。"""
    if cmd == "projects":
        return "list_projects", {}
    if cmd == "caps":
        return "get_video_capabilities", {}
    if cmd == "files":
        return "list_project_files", {}
    if cmd == "read-file":
        if not args.path:
            raise ToolError("read-file 需要 --path")
        return "read_project_file", {"path": args.path}
    if cmd == "source":
        if not args.path:
            raise ToolError("source 需要 --path，如 source/episode_1.txt")
        return "get_source_text", {"path": args.path}
    if cmd == "source-files":
        return "list_source_files", {}
    if cmd == "script":
        return "get_episode_script", {"script": _script_name(args)}
    if cmd == "project":
        return "get_project_content", {}
    if cmd == "batch":
        if not args.batch_id:
            raise ToolError("batch 需要 --batch-id")
        return "get_generation_batch", {"batch_id": args.batch_id}
    if cmd == "script-plan":
        if args.episode_id is None:
            raise ToolError("script-plan 需要 --episode-id")
        return "get_script_plan_content", {"episode_id": args.episode_id}
    if cmd == "pending-assets":
        payload = {}
        if args.type:
            payload["type"] = args.type
        if args.episode_id is not None:
            payload["episode_id"] = args.episode_id
        return "list_pending_assets", payload
    if cmd == "prompt-preview":
        if not args.unit_id:
            raise ToolError("prompt-preview 需要 --unit-id")
        return "get_prompt_preview", {"script": _script_name(args),
                                      "item_id": args.unit_id}
    if cmd == "timelines":
        return "list_timelines", {}
    if cmd == "timeline":
        if not args.timeline:
            raise ToolError("timeline 需要 --timeline")
        payload = {"timeline": args.timeline}
        if args.revision is not None:
            payload["revision"] = args.revision
        return "read_timeline", payload
    if cmd == "revisions":
        if not args.timeline:
            raise ToolError("revisions 需要 --timeline")
        return "list_revisions", {"timeline": args.timeline}
    if cmd == "bgm":
        return "list_bgm", {}
    if cmd == "preview-videos":
        ids = _unit_ids(args)
        payload = {"script": _script_name(args), "preview": True}
        if ids:
            payload["target"] = {"scope": "selected", "ids": ids}
        elif args.target_scope == "all":
            payload["target"] = {"scope": "all"}
        elif args.episode_id is not None:
            payload["target"] = {"scope": "episode", "episode_id": args.episode_id}
        else:
            raise ToolError("preview-videos 需要 --unit-ids 或 --episode-id 或 --target-scope all")
        if args.confirmed_durations:
            payload["confirmed_request_durations"] = _read_json_file(
                args.confirmed_durations, "--confirmed-durations")
        return "generate_videos", payload

    if cmd == "create-timeline":
        if args.episode_id is None or not args.name:
            raise ToolError("create-timeline 需要 --episode-id 与 --name")
        payload = {"episode": args.episode_id, "name": args.name,
                   "source": args.source or "script"}
        if payload["source"] not in ("script", "timeline"):
            raise ToolError("create-timeline 的 --source 只能是 script 或 timeline")
        if payload["source"] == "timeline":
            if not args.source_timeline:
                raise ToolError("source=timeline 需要 --source-timeline")
            payload["timeline"] = args.source_timeline
            if args.revision is not None:
                payload["revision"] = args.revision
        return "create_timeline", payload
    if cmd == "edit-timeline":
        if not args.timeline or not args.ops_file:
            raise ToolError("edit-timeline 需要 --timeline 与 --ops-file")
        operations = _read_json_file(args.ops_file, "--ops-file")
        if isinstance(operations, dict) and "operations" in operations:
            operations = operations["operations"]
        if not isinstance(operations, list):
            raise ToolError("--ops-file 必须是操作数组，或带 operations 的对象")
        payload = {"timeline": args.timeline, "operations": operations}
        if args.base_revision is not None:
            payload["base_revision"] = args.base_revision
        if args.summary:
            payload["summary"] = args.summary
        return "edit_timeline", payload
    if cmd == "render":
        if not args.timeline:
            raise ToolError("render 需要 --timeline")
        payload = {"timeline": args.timeline,
                   "burn_subtitles": bool(args.burn_subtitles)}
        if args.revision is not None:
            payload["revision"] = args.revision
        if args.narration:
            payload["narration"] = args.narration
        return "render_final_cut", payload
    if cmd == "jianying":
        if not args.timeline:
            raise ToolError("jianying 需要 --timeline")
        payload = {"timeline": args.timeline}
        if args.revision is not None:
            payload["revision"] = args.revision
        if args.narration:
            payload["narration"] = args.narration
        return "export_jianying_draft", payload
    if cmd == "restore":
        if not args.timeline or args.revision is None:
            raise ToolError("restore 需要 --timeline 与 --revision")
        return "restore_revision", {"timeline": args.timeline,
                                    "revision": args.revision}
    if cmd == "rename-timeline":
        if not args.timeline or not args.name:
            raise ToolError("rename-timeline 需要 --timeline 与 --name")
        return "rename_timeline", {"timeline": args.timeline, "name": args.name}
    if cmd == "rename-asset":
        if not (args.table and args.old_name and args.new_name):
            raise ToolError("rename-asset 需要 --table / --old-name / --new-name")
        return "rename_asset", {"table": args.table, "old_name": args.old_name,
                                "new_name": args.new_name}
    if cmd == "merge-asset":
        if not (args.table and args.source and args.target):
            raise ToolError("merge-asset 需要 --table / --source / --target")
        payload = {"table": args.table, "source": args.source,
                   "target": args.target,
                   "as_derivative": bool(args.as_derivative),
                   "dry_run": not args.apply}
        return "merge_asset", payload
    if cmd == "patch-project":
        if not args.patch_file:
            raise ToolError("patch-project 需要 --patch-file")
        payload = _read_json_file(args.patch_file, "--patch-file")
        if not isinstance(payload, dict):
            raise ToolError("--patch-file 必须是 JSON 对象")
        return "patch_project", payload
    if cmd == "patch-script":
        if not args.ops_file or not args.script_revision:
            raise ToolError("patch-script 需要 --ops-file 与 --script-revision"
                            "（先用 script 命令读当前 revision）")
        operations = _read_json_file(args.ops_file, "--ops-file")
        if isinstance(operations, dict) and "operations" in operations:
            operations = operations["operations"]
        if not isinstance(operations, list) or not operations:
            raise ToolError("--ops-file 必须是非空操作数组")
        return "patch_episode_script", {"script": _script_name(args),
                                        "base_revision": args.script_revision,
                                        "operations": operations}
    if cmd == "patch-meta":
        if not args.field or not args.value:
            raise ToolError("patch-meta 需要 --field 与 --value")
        return "patch_episode_meta", {"script": _script_name(args),
                                      "field": args.field, "value": args.value}
    if cmd == "edit-source":
        payload = {}
        if args.path:
            payload["filename"] = os.path.basename(args.path.replace("\\", "/"))
        elif args.episode_id is not None:
            payload["episode_id"] = args.episode_id
        else:
            raise ToolError("edit-source 需要 --path source/xx.txt 或 --episode-id")
        if args.text_file:
            payload["text"] = _read_text_file(args.text_file)
        elif args.replacements_file:
            payload["replacements"] = _read_json_file(args.replacements_file,
                                                      "--replacements-file")
        else:
            raise ToolError("edit-source 需要 --text-file 或 --replacements-file")
        if args.script_revision:
            payload["revision"] = args.script_revision
        return "edit_source_text", payload
    if cmd == "cancel-batch":
        if not args.batch_id:
            raise ToolError("cancel-batch 需要 --batch-id")
        return "cancel_generation_batch", {"batch_id": args.batch_id}
    if cmd == "generate-assets":
        payload = {}
        if args.type:
            payload["type"] = args.type
        if args.names:
            payload["names"] = [x.strip() for x in args.names.split(",") if x.strip()]
        if args.all:
            payload["all"] = True
        if args.episode_id is not None:
            payload["episode_id"] = args.episode_id
        return "generate_assets", payload
    if cmd == "generate-storyboards":
        payload = {"script": _script_name(args)}
        ids = _unit_ids(args)
        if ids:
            payload["segment_ids"] = ids
        return "generate_storyboards", payload
    if cmd == "generate-videos":
        payload = {"script": _script_name(args)}
        ids = _unit_ids(args)
        if ids:
            payload["target"] = {"scope": "selected", "ids": ids}
        elif args.target_scope == "all":
            payload["target"] = {"scope": "all"}
        elif args.episode_id is not None:
            payload["target"] = {"scope": "episode", "episode_id": args.episode_id}
        else:
            raise ToolError("generate-videos 需要 --unit-ids 或 --episode-id 或 "
                            "--target-scope all")
        if args.force:
            payload["force"] = True
        if args.confirmed_durations:
            payload["confirmed_request_durations"] = _read_json_file(
                args.confirmed_durations, "--confirmed-durations")
        return "generate_videos", payload
    if cmd == "generate-grid":
        payload = {"script": _script_name(args), "list_only": not args.apply}
        ids = _unit_ids(args)
        if ids:
            payload["scene_ids"] = ids
        return "generate_grid", payload
    if cmd == "split-grids":
        if not args.grid_ids:
            raise ToolError("split-grids 需要 --grid-ids")
        return "split_grids", {"grid_ids": [
            x.strip() for x in args.grid_ids.split(",") if x.strip()]}
    if cmd in ("open-draft", "patch-draft", "promote-draft", "discard-draft"):
        if args.episode_id is None or not args.doc_type:
            raise ToolError("%s 需要 --episode-id 与 --doc-type" % cmd)
        tool = {"open-draft": "open_draft", "patch-draft": "patch_draft",
                "promote-draft": "promote_draft",
                "discard-draft": "discard_draft"}[cmd]
        payload = {"episode_id": args.episode_id, "doc_type": args.doc_type}
        if cmd == "open-draft":
            if args.source:
                payload["source"] = (None if args.source.lower() == "null"
                                     else args.source)
            return tool, payload
        if not args.draft_revision:
            raise ToolError("%s 需要 --draft-revision（open_draft 返回的 revision）" % cmd)
        payload["base_revision"] = args.draft_revision
        if cmd == "patch-draft":
            if not args.content_file:
                raise ToolError("patch-draft 需要 --content-file")
            content = _read_json_file(args.content_file, "--content-file")
            if not isinstance(content, dict):
                raise ToolError("--content-file 必须是 JSON 对象（完整草稿正文）")
            payload["content"] = content
            if args.accept_formal_revision:
                payload["accept_formal_revision"] = args.accept_formal_revision
            if args.source:
                payload["source"] = (None if args.source.lower() == "null"
                                     else args.source)
        return tool, payload
    if cmd == "confirm-review":
        if args.episode_id is None:
            raise ToolError("confirm-review 需要 --episode-id")
        payload = {"episode_id": args.episode_id}
        if args.overwrite_revision:
            payload["overwrite_revision"] = args.overwrite_revision
        return "confirm_script_review", payload
    if cmd == "complete-rebuild":
        if args.episode_id is None or args.expected_revision is None:
            raise ToolError("complete-rebuild 需要 --episode-id 与 --expected-revision"
                            "（没有基线时写 --expected-revision null）")
        expected = None if args.expected_revision.strip().lower() == "null" \
            else args.expected_revision
        return "complete_script_plan_rebuild", {
            "episode_id": args.episode_id,
            "expected_stale_script_plan_revision": expected}
    if cmd == "reset-planning":
        payload = {"confirm_consumed": bool(args.confirm_consumed)}
        if args.episode_id is not None:
            payload["episode_id"] = args.episode_id
        return "reset_episode_planning", payload
    if cmd == "retry-migration":
        return "retry_project_migration", {}
    if cmd == "edit-images":
        if not args.resource_type or not args.edits_file:
            raise ToolError("edit-images 需要 --resource-type 与 --edits-file")
        edits = _read_json_file(args.edits_file, "--edits-file")
        if isinstance(edits, dict) and "edits" in edits:
            edits = edits["edits"]
        if not isinstance(edits, list) or not edits:
            raise ToolError("--edits-file 必须是非空数组，或带 edits 的对象")
        payload = {"resource_type": args.resource_type, "edits": edits}
        if args.resource_type == "storyboard":
            payload["script_file"] = _script_name(args)
        return "edit_images", payload
    raise ToolError("未知命令：%s" % cmd)


def unwrap(res):
    """structuredContent 可能包一层工具名；返回 (payload, images, text)。"""
    images = res.get("_images") or []
    text = res.get("_text") or ""
    data = {k: v for k, v in res.items()
            if k not in ("_images", "_text", "_rpc_error", "_isError")}
    if isinstance(data, dict) and len(data) == 1:
        only = next(iter(data.values()))
        if isinstance(only, dict):
            data = only
        elif isinstance(only, str) and not text:
            text = only
            data = {}
    return data, images, text


def call_tool(tool, payload):
    try:
        res = arcreel_mcp.call(tool, payload)
    except Exception as exc:  # noqa: BLE001
        raise ToolError("调用 %s 失败：%s" % (tool, exc))
    if res.get("_rpc_error"):
        raise ToolError("%s RPC 错误：%s"
                        % (tool, json.dumps(res["_rpc_error"], ensure_ascii=False)))
    if res.get("_isError"):
        raise ToolError("%s 拒绝：%s" % (tool, (res.get("_text") or "").strip()[:1200]))
    return unwrap(res)


def print_result(cmd, payload, images, text, want_json):
    if want_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        if text:
            print(text)
        else:
            dumped = json.dumps(payload, ensure_ascii=False, indent=2)
            print(dumped if len(dumped) <= 6000 else dumped[:6000] + "\n…（截断，用 --json 看全量）")
    for path in images:
        print("附件：%s" % path)
    if cmd == "preview-videos" and not payload:
        print("（预检没有返回内容）")


def main():
    ap = argparse.ArgumentParser(description="ArcReel MCP 工具薄封装")
    ap.add_argument("command", choices=COMMANDS)
    ap.add_argument("--project", help="ArcReel 项目名")
    ap.add_argument("--episode-id", type=int)
    ap.add_argument("--script", help="剧本文件名，如 episode_1.json")
    ap.add_argument("--path", help="read-file / source 的项目相对路径")
    ap.add_argument("--type", choices=["character", "scene", "prop", "product"])
    ap.add_argument("--unit-id")
    ap.add_argument("--unit-ids", help="逗号分隔；preview-videos 用")
    ap.add_argument("--target-scope", choices=["episode", "all", "scene", "selected"])
    ap.add_argument("--timeline")
    ap.add_argument("--revision", type=int)
    ap.add_argument("--name")
    ap.add_argument("--source",
                    help="create-timeline: script|timeline；open/patch-draft: 源文范围或 null")
    ap.add_argument("--source-timeline")
    ap.add_argument("--ops-file")
    ap.add_argument("--base-revision", type=int)
    ap.add_argument("--summary")
    ap.add_argument("--narration", choices=["without_narration", "with_narration"])
    ap.add_argument("--burn-subtitles", action="store_true",
                    help="render 时烧字幕（默认不烧）")
    ap.add_argument("--table", choices=["characters", "scenes", "props"])
    ap.add_argument("--old-name")
    ap.add_argument("--new-name")
    ap.add_argument("--target", help="merge-asset 的保留方资产名")
    ap.add_argument("--batch-id", help="batch / cancel-batch 用")
    ap.add_argument("--field", help="patch-meta 的字段（目前只有 title）")
    ap.add_argument("--value", help="patch-meta 的新值")
    ap.add_argument("--text-file", help="edit-source 整段改写后的原文文件")
    ap.add_argument("--replacements-file",
                    help="edit-source 的片段替换数组 JSON 文件")
    ap.add_argument("--script-revision",
                    help="patch-script / edit-source 的 base revision（script 命令返回）")
    ap.add_argument("--names", help="generate-assets 的资产名，逗号分隔（需配合 --type）")
    ap.add_argument("--all", action="store_true",
                    help="generate-assets 扫描所选类型的全部缺图资产")
    ap.add_argument("--grid-ids", help="split-grids 的宫格 ID，逗号分隔")
    ap.add_argument("--force", action="store_true",
                    help="generate-videos 强制重生（只允许 --unit-ids）")
    ap.add_argument("--resource-type",
                    choices=["character", "scene", "prop", "product",
                             "storyboard", "character_derivative"],
                    help="edit-images 的编辑目标类型")
    ap.add_argument("--edits-file",
                    help="edit-images 的编辑数组 JSON：[{id, instruction}, ...]")
    ap.add_argument("--doc-type",
                    choices=["drama_script_plan", "narration_script_plan",
                             "reference_script_plan", "reference_prompt_authoring"],
                    help="草稿文档类型（open/patch/promote/discard-draft）")
    ap.add_argument("--draft-revision",
                    help="open_draft / 上次 patch_draft 返回的草稿 revision")
    ap.add_argument("--content-file",
                    help="patch-draft 的完整草稿正文 JSON")
    ap.add_argument("--accept-formal-revision",
                    help="patch-draft：显式接受正式文档并发修改")
    ap.add_argument("--overwrite-revision",
                    help="confirm-review：用户已同意覆盖正式脚本时的令牌")
    ap.add_argument("--expected-revision",
                    help="complete-rebuild 的重建基线；没有基线写 null")
    ap.add_argument("--confirm-consumed", action="store_true",
                    help="reset-planning：已向用户说明波及的已消费集并确认")
    ap.add_argument("--as-derivative", action="store_true")
    ap.add_argument("--apply", action="store_true",
                    help="merge-asset 真正执行（默认 dry-run）")
    ap.add_argument("--patch-file")
    ap.add_argument("--confirmed-durations",
                    help="JSON 文件：{unit_id: 秒}，原样透传")
    ap.add_argument("--yes", action="store_true", help="写命令确认")
    ap.add_argument("--out", help="保存原始返回")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    cmd = args.command
    if cmd != "projects" and not args.project:
        ap.error("%s 需要 --project" % cmd)
    if cmd in WRITE_COMMANDS and not args.yes:
        print("❌ %s 是写操作；确认后加 --yes 再跑。merge-asset 默认 dry-run，"
              "确认影响后再加 --apply。" % cmd, file=sys.stderr)
        return 2

    try:
        tool, payload = build_request(cmd, args)
        if args.project:
            payload = {"project": args.project, **payload}
        data, images, text = call_tool(tool, payload)
    except ToolError as exc:
        print("❌ %s" % exc, file=sys.stderr)
        return 2

    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"tool": tool, "request": payload, "response": data,
                       "images": images}, fh, ensure_ascii=False, indent=1)
        print("原始返回：%s" % os.path.abspath(args.out))

    print_result(cmd, data, images, text, args.json)
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
