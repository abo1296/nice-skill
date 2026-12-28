#!/usr/bin/env python
"""按镜头顺序批量设置分镜尾帧。

策略（--source-mode）：
  next-first（默认）：第 i 镜的尾帧 = 第 i+1 镜的分镜图 storyboards/scene_<下一镜ID>.png
  self              ：第 i 镜的尾帧 = 自己的分镜图     storyboards/scene_<本镜ID>.png
最后一镜默认不设（next-first 无下一镜；self 模式下仍按策略设置）。

尾帧写入走 ArcReel REST 专用端点（不是 MCP 工具）：
  POST {base}/projects/{project}/shots/{shot_id}/end-frame/select
  注意 base 默认含 REST 前缀 /api/v1（漏掉会 404）
  body {"script_file": "episode_1.json", "source_path": "storyboards/scene_E1S02.png"}

用法：
  python scripts/set_end_frames.py --project pickup-lady --script episode_1.json --only E1S01,E1S02 --dry-run
  python scripts/set_end_frames.py --project pickup-lady --script episode_1.json --only E1S01,E1S02

项目根默认按 ArcReel 本地部署目录查找，可用 --projects-root 覆盖；
token 默认取 scripts/mcp.py 里的 KEY，可用环境变量 ARCREEL_TOKEN 覆盖。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

# REST 路由统一挂在 /api/v1 下（MCP 才是裸 /mcp）；漏了前缀会得到 {"detail":"Not Found"}
DEFAULT_BASE_URL = "http://localhost:1241/api/v1"
DEFAULT_PROJECTS_ROOT = os.environ.get(
    "ARCREEL_PROJECTS_ROOT", os.path.join(os.path.expanduser("~"), "ArcReel", "deploy", "projects", "projects"))


def resolve_token(explicit: str = "") -> str:
    """token 只从参数 / 环境变量 / mcp.py 读，不写死在脚本里。"""
    for token in (explicit, os.environ.get("ARCREEL_TOKEN")):
        if token:
            return token
    try:  # 与 mcp.py 共用同一个 token，避免两处漂移
        from mcp import KEY  # type: ignore

        return KEY
    except Exception:
        return ""


def load_shot_order(project_root: str, script_file: str) -> list[str]:
    script_path = os.path.join(project_root, "scripts", script_file)
    with open(script_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    scenes = data.get("scenes")
    if not isinstance(scenes, list):
        raise SystemExit(f"脚本里没有 scenes[]：{script_path}")
    ids = []
    for idx, scene in enumerate(scenes):
        sid = scene.get("scene_id")
        if not sid:
            raise SystemExit(f"第 {idx + 1} 个 scene 缺少 scene_id：{script_path}")
        ids.append(sid)
    return ids


def post_json(url: str, token: str, body: dict, timeout: float) -> tuple[int, str]:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except urllib.error.URLError as e:
        return 0, f"连接失败: {e.reason}"
    except Exception as e:  # 超时等
        return 0, f"请求异常: {type(e).__name__}: {e}"


def main() -> int:
    ap = argparse.ArgumentParser(description="按镜头顺序批量设置分镜尾帧")
    ap.add_argument("--project", required=True, help="ArcReel 项目名")
    ap.add_argument("--script", default="episode_1.json", help="集脚本文件名（项目 scripts/ 下）")
    ap.add_argument("--only", default="", help="只处理这些镜号，逗号分隔；默认全部")
    ap.add_argument(
        "--source-mode",
        choices=["next-first", "self"],
        default="next-first",
        help="尾帧来源策略（默认 next-first：用下一镜分镜图）",
    )
    ap.add_argument("--dry-run", action="store_true", help="只打印计划，不发 HTTP 请求")
    ap.add_argument("--projects-root", default=os.environ.get("ARCREEL_PROJECTS_ROOT", DEFAULT_PROJECTS_ROOT))
    ap.add_argument("--base-url", default=os.environ.get("ARCREEL_BASE_URL", DEFAULT_BASE_URL))
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--token", default="",
                    help="ArcReel token；也可用 ARCREEL_TOKEN 或 mcp.py 的 KEY")
    args = ap.parse_args()

    project_root = os.path.join(args.projects_root, args.project)
    if not os.path.isdir(project_root):
        print(f"[错误] 项目目录不存在: {project_root}", file=sys.stderr)
        print("       可用 --projects-root 指定项目根目录", file=sys.stderr)
        return 2

    try:
        order = load_shot_order(project_root, args.script)
    except FileNotFoundError:
        print(f"[错误] 脚本不存在: {os.path.join(project_root, 'scripts', args.script)}", file=sys.stderr)
        return 2

    wanted = [s.strip() for s in args.only.split(",") if s.strip()]
    if wanted:
        unknown = [s for s in wanted if s not in order]
        if unknown:
            print(f"[错误] --only 里有脚本中不存在的镜号: {','.join(unknown)}", file=sys.stderr)
            print(f"       脚本镜序: {', '.join(order)}", file=sys.stderr)
            return 2
        targets = wanted
    else:
        targets = list(order)

    token = resolve_token(args.token)
    if not token:
        print("[错误] 缺少 ArcReel token：给 --token、设 ARCREEL_TOKEN，"
              "或把 mcp.py 放在同目录提供 KEY", file=sys.stderr)
        return 2
    print(f"项目: {args.project}  脚本: {args.script}  策略: {args.source_mode}  模式: "
          f"{'DRY-RUN' if args.dry_run else 'LIVE'}")
    print(f"镜序({len(order)}): {', '.join(order)}")
    print("-" * 78)

    failures = 0
    for sid in targets:
        idx = order.index(sid)
        if args.source_mode == "next-first":
            if idx + 1 >= len(order):
                print(f"{sid}: 跳过（最后一镜，没有下一镜可分镜图作尾帧）")
                continue
            source_id = order[idx + 1]
        else:
            source_id = sid

        source_rel = f"storyboards/scene_{source_id}.png"
        source_abs = os.path.join(project_root, *source_rel.split("/"))
        if not os.path.isfile(source_abs):
            print(f"{sid}: 失败 — 源图不存在: {source_rel}（{source_abs}）")
            failures += 1
            continue

        body = {"script_file": args.script, "source_path": source_rel}
        if args.dry_run:
            print(f"{sid}: [dry-run] 将设为 尾帧 <- {source_rel}  (POST {args.base_url}"
                  f"/projects/{args.project}/shots/{sid}/end-frame/select)")
            continue

        url = f"{args.base_url}/projects/{args.project}/shots/{sid}/end-frame/select"
        status, text = post_json(url, token, body, args.timeout)
        ok = 200 <= status < 300
        if ok:
            end_frame = ""
            try:
                end_frame = json.loads(text).get("end_frame_image", "")
            except Exception:
                pass
            print(f"{sid}: 成功 HTTP {status}  尾帧 <- {source_rel}  落盘: {end_frame}")
        else:
            failures += 1
            hint = ""
            if status == 401 or status == 403:
                hint = "（token 无效/权限不足）"
            elif status == 404:
                hint = "（项目/镜头/源图在服务端找不到）"
            elif status == 422:
                hint = "（请求体字段不被接受）"
            print(f"{sid}: 失败 HTTP {status}{hint}  尾帧 <- {source_rel}")
            print(f"       响应: {text[:500]}")

    print("-" * 78)
    if failures:
        print(f"完成，但有 {failures} 个失败。")
        return 1
    print("完成，全部成功。" if not args.dry_run else "dry-run 完成，未发任何请求。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
