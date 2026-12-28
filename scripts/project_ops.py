# -*- coding: utf-8 -*-
"""ArcReel 项目暂停 / 恢复 / 状态检查（运维 runbook 的可执行版）。

背景：
  - `cancel_generation_batch` 只取消排队中的任务，**执行中的任务会跳过**；
  - 停掉本地 shim 后，ArcReel 仍会把任务显示为「进行中」，直到轮询超时；
  - 重启 shim / ArcReel 都不会把这些僵尸任务收口。
  所以「暂停」需要：取消排队 → 停 shim → 把 running 任务落 failed。

用法：
  python project_ops.py status --project reborn-revenge-v3 \
      --db "<WORK_ROOT>/ArcReel/deploy/projects/arcreel.db"
  python project_ops.py pause  --project reborn-revenge-v3 \
      --db "<WORK_ROOT>/ArcReel/deploy/projects/arcreel.db" --stop-shim
  python project_ops.py resume --project reborn-revenge-v3 \
      --db "<WORK_ROOT>/ArcReel/deploy/projects/arcreel.db"

⚠️ pause 会停本地 shim（--stop-shim）并把手上的 running 任务落 failed；
   这是「用户要求暂停」时的预期行为，不会自动重新提交。
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcp  # noqa: E402

SHIM_PORT = 8210
INFLIGHT = ("queued", "running", "loading")


def now():
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S.%f")


def connect(db):
    con = sqlite3.connect(db, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("pragma busy_timeout=30000")
    return con


#: task_type → versions.json 里的资源表。
_VERSION_TABLE = {
    "reference_video": "reference_videos",
    "video": "videos",
    "storyboard": "storyboards",
    "grid": "grids",
    "character": "characters",
    "scene": "scenes",
    "prop": "props",
    "product": "products",
    "tts": "audio",
    "character_derivative": "character_derivatives",
}


def project_dir(db, project):
    """`<projects_root>/<project>`；db 位于 `<projects_root>/arcreel.db`。"""
    return os.path.join(os.path.dirname(os.path.abspath(db)), "projects", project)


def _parse_started(value):
    text = str(value or "")
    for pattern, size in (("%Y-%m-%d %H:%M:%S.%f", 26), ("%Y-%m-%d %H:%M:%S", 19)):
        try:
            return datetime.strptime(text[:size], pattern).replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
    return None


def landed_version(project_root, task, tolerance_seconds=120):
    """running 任务的产物是否已经落盘：版本记录存在、文件存在、mtime 不早于任务开始。

    返回产物的绝对路径；判断不了（无版本记录 / 文件缺失 / 时间不可比）返回 None，
    调用方应继续按「未完成」处理，不能凭猜测把任务标成功。
    """
    table = _VERSION_TABLE.get(str(task.get("task_type") or ""))
    resource_id = str(task.get("resource_id") or "")
    if not table or not resource_id:
        return None
    path = os.path.join(project_root, "versions", "versions.json")
    try:
        with open(path, encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    entry = (data.get(table) or {}).get(resource_id)
    if not isinstance(entry, dict):
        return None
    started = _parse_started(task.get("started_at"))
    for version in reversed(entry.get("versions") or []):
        if not isinstance(version, dict):
            continue
        rel = version.get("file")
        if not isinstance(rel, str) or not rel:
            continue
        full = os.path.join(project_root, rel)
        if not os.path.isfile(full):
            continue
        if started is None or os.path.getmtime(full) >= started - tolerance_seconds:
            return full
    return None


def inflight_tasks(con, project):
    q = ",".join("?" for _ in INFLIGHT)
    rows = con.execute(
        "select task_id, batch_id, task_type, resource_id, status, queued_at, started_at "
        "from tasks where project_name=? and status in (%s) order by queued_at" % q,
        (project, *INFLIGHT)).fetchall()
    return [dict(r) for r in rows]


def shim_pid():
    try:
        out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace").stdout
    except Exception:  # noqa: BLE001
        return None
    for line in out.splitlines():
        if ":%d" % SHIM_PORT in line and "LISTEN" in line.upper():
            parts = line.split()
            if parts:
                try:
                    return int(parts[-1])
                except ValueError:
                    pass
    return None


def health():
    import urllib.request
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/health" % SHIM_PORT, timeout=5) as r:
            return r.status, r.read().decode("utf-8", "replace")[:300]
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)


def print_tasks(tasks):
    if not tasks:
        print("  在途任务：0")
        return
    for t in tasks:
        print("  %-34s %-10s %-10s %-8s %s"
              % (t["task_id"], t["task_type"], t["resource_id"], t["status"],
                 t.get("started_at") or t.get("queued_at") or ""))


def cmd_status(args):
    con = connect(args.db)
    tasks = inflight_tasks(con, args.project)
    cur = con.execute(
        "select status, count(*) n from tasks where project_name=? group by status",
        (args.project,)).fetchall()
    print("项目：%s" % args.project)
    print("任务统计：", " ｜ ".join("%s=%d" % (r["status"], r["n"]) for r in cur))
    print_tasks(tasks)
    pid = shim_pid()
    print("shim：%s" % ("端口 %d 监听 PID=%d" % (SHIM_PORT, pid) if pid else "未运行"))
    code, body = health()
    print("health：%s %s" % (code if code else "不可用", body[:100]))
    con.close()


def arc_running():
    try:
        out = subprocess.run(
            ["docker", "ps", "--filter", "name=deploy-arcreel-1", "--format", "{{.Names}}"],
            capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        return "deploy-arcreel-1" in out
    except Exception:  # noqa: BLE001
        return False


def stop_arc():
    print("停止 ArcReel 容器（释放数据库锁）…")
    subprocess.run(["docker", "stop", "deploy-arcreel-1"], capture_output=True, text=True)
    time.sleep(3)


def start_arc():
    print("重启 ArcReel 容器…")
    subprocess.run(["docker", "start", "deploy-arcreel-1"], capture_output=True, text=True)
    for _ in range(20):
        time.sleep(2)
        try:
            import urllib.request
            with urllib.request.urlopen("http://127.0.0.1:1241/health", timeout=3) as r:
                if r.status == 200:
                    print("ArcReel health ok")
                    return
        except Exception:  # noqa: BLE001
            pass
    print("ArcReel 启动较慢，稍后手动检查 http://localhost:1241/health")


def cmd_pause(args):
    con = connect(args.db)
    tasks = inflight_tasks(con, args.project)
    print("项目：%s ｜ 在途 %d 条" % (args.project, len(tasks)))
    print_tasks(tasks)
    if not tasks and not args.stop_shim:
        print("没有需要处理的任务；shim 未停（如需全停加 --stop-shim）")
        con.close()
        return

    batches = sorted({t["batch_id"] for t in tasks if t.get("batch_id")})
    if args.dry_run:
        print("[dry-run] 将取消批次：%s" % (", ".join(batches) or "无"))
        print("[dry-run] 将把 %d 条 running 任务落 failed" % sum(1 for t in tasks if t["status"] == "running"))
        print("[dry-run] stop-shim=%s" % args.stop_shim)
        con.close()
        return

    # 1) 取消排队中的任务（按批次走正式 API）
    for bid in batches:
        try:
            r = mcp.call("cancel_generation_batch", {"project": args.project, "batch_id": bid})
            print("cancel batch %s -> %s" % (bid, json.dumps(r, ensure_ascii=False)[:300]))
        except Exception as exc:  # noqa: BLE001
            print("cancel batch %s 失败：%s" % (bid, exc))

    # ⛔ 直接写 DB 前必须让 ArcReel 停手，否则 Windows bind mount + WAL 会写坏库
    running = [t["task_id"] for t in tasks if t["status"] == "running"]
    if running and arc_running():
        if not args.stop_arcreel:
            print("❌ ArcReel 正在运行。直接改库会写坏 arcreel.db。")
            print("   先 `docker stop deploy-arcreel-1`，或加 `--stop-arcreel`（可再 `--restart-arcreel` 拉起）。")
            con.close()
            return
        stop_arc()

    # 2) 没有 batch_id 的 queued 任务直接落 cancelled
    con.execute(
        "update tasks set status='cancelled', finished_at=?, updated_at=? "
        "where project_name=? and status='queued'",
        (now(), now(), args.project))
    con.commit()

    # 3) running 任务：产物已落盘的按完成收口，其余才落 failed。
    #    直接全落 failed 会把「已经跑完、还没回写状态」的片丢掉：恢复时要重新提交、重新付费。
    root = project_dir(args.db, args.project)
    finished, interrupted = [], []
    for task in tasks:
        if task["status"] != "running":
            continue
        if landed_version(root, task):
            finished.append(task["task_id"])
        else:
            interrupted.append(task["task_id"])
    if finished:
        marks = ",".join("?" for _ in finished)
        con.execute(
            "update tasks set status='succeeded', finished_at=?, updated_at=? "
            "where task_id in (%s)" % marks,
            (now(), now(), *finished))
    if interrupted:
        marks = ",".join("?" for _ in interrupted)
        con.execute(
            "update tasks set status='failed', error_message=?, finished_at=?, updated_at=? "
            "where task_id in (%s)" % marks,
            ("%s：本地 shim 已停止，任务中断" % args.reason, now(), now(), *interrupted))
    con.commit()
    print("running → 已落盘按完成收口：%d 条%s"
          % (len(finished), "（" + ", ".join(finished) + "）" if finished else ""))
    print("running → failed：%d 条%s"
          % (len(interrupted), "（" + ", ".join(interrupted) + "）" if interrupted else ""))

    # 4) 可选停 shim
    pid = shim_pid()
    if args.stop_shim and pid:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"],
                       capture_output=True, text=True)
        time.sleep(2)
        print("shim PID %d 已停止；端口 %d %s"
              % (pid, SHIM_PORT, "仍监听" if shim_pid() else "已关闭"))
    elif pid:
        print("shim 仍在运行（PID %d）；如需全停加 --stop-shim" % pid)
    else:
        print("shim 未运行")

    # 5) 复查
    left = inflight_tasks(con, args.project)
    print("复查：在途 %d 条" % len(left))
    print_tasks(left)
    con.close()

    if args.restart_arcreel:
        start_arc()


def cmd_resume(args):
    pid = shim_pid()
    print("shim：%s" % ("PID=%d" % pid if pid else "未运行"))
    code, body = health()
    print("health：%s %s" % (code if code else "不可用", body[:120]))
    if not code:
        print("\n恢复步骤：")
        print("  1. 双击 <WORK_ROOT>\\arcreel-h3-shim\\start-shim.bat（不要用 Start-Process cmd /c）")
        print("  2. python <skill>/scripts/shim_preflight.py")
        print("  3. 再跑一次本命令确认 health ok")
        return
    try:
        w = mcp.call("get_workflow_plan", {"project": args.project, "episode_id": args.episode})["workflow_plan"]
        st = w["status"]
        print("script_item_count：", st["content"]["script_item_count"])
        print("next_action：", w["next_action"]["type"], w["next_action"].get("args"))
        print("storyboards missing：", st["artifacts"]["storyboards"]["missing_ids"])
        print("videos missing：", st["artifacts"]["videos"]["missing_ids"])
        print("\n注意：暂停时落 failed 的任务不会自动重试；按 next_action 重新提交。")
    except Exception as exc:  # noqa: BLE001
        print("读取 workflow_plan 失败：%s" % exc)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("status", "pause", "resume"):
        p = sub.add_parser(name)
        p.add_argument("--project", required=True)
        p.add_argument("--db", required=True, help="ArcReel 的 arcreel.db 路径")
        p.add_argument("--episode", type=int, default=1)
        if name == "pause":
            p.add_argument("--stop-shim", action="store_true")
            p.add_argument("--stop-arcreel", action="store_true",
                           help="停 ArcReel 容器以安全写库；不写 running 任务时不需要")
            p.add_argument("--restart-arcreel", action="store_true",
                           help="写完库后把 ArcReel 容器重新拉起")
            p.add_argument("--dry-run", action="store_true")
            p.add_argument("--reason", default="用户暂停")
    args = ap.parse_args()
    {"status": cmd_status, "pause": cmd_pause, "resume": cmd_resume}[args.cmd](args)


if __name__ == "__main__":
    main()
