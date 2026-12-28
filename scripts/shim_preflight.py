# -*- coding: utf-8 -*-
"""shim 提交前自检：健康 / 端口归属 / 本进程队列是否还有在途任务。

为什么需要（2026-10-18 实测踩坑 #40）：
  WanGP shim 的任务队列**只在内存里**。shim 一旦重启（watchdog 拉起 / 手动重启 / 双实例抢端口），
  已经提交给 ArcReel 的 provider job id 全部变成幽灵：后端轮询收到 404，重试 10 次（约 7–10 分钟）
  后这些成员才失败，而且 problem 字段是空的 —— 看起来像「莫名失败」。

用法：
  python shim_preflight.py                # 提交生成批次前跑
  python shim_preflight.py --require-idle # 要求当前无在途任务（要重启 shim 前跑）

退出码：0 = 可提交 / 1 = 不要提交（不健康、或有在途任务、或 --require-idle 不满足）
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

SHIM_DIR = Path(os.environ.get("SHIM_DIR", os.path.join(os.path.expanduser("~"), "arcreel-h3-shim")))
PORT = int(os.environ.get("SHIM_PORT", "8210"))
LOG_DIR = SHIM_DIR / "logs"


def log(msg):
    print(msg, flush=True)


def health():
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/health" % PORT, timeout=3) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"_error": "%s: %s" % (type(exc).__name__, exc)}


def listener_pid():
    try:
        out = subprocess.run(
            ["netstat", "-ano"], capture_output=True, text=True, timeout=15
        ).stdout
    except Exception:  # noqa: BLE001
        return None
    for line in out.splitlines():
        if re.search(r":%d\s+.*LISTENING\s+(\d+)$" % PORT, line):
            return int(line.rsplit(None, 1)[-1])
    return None


def process_info(pid):
    """返回 (命令行, 父进程命令行)。Windows 上 venv 的 python.exe 会再拉起一个
    基础解释器子进程（子进程仍继承 venv 的 sys.prefix），所以要看父进程是否来自 env_venv。"""
    if not pid:
        return "", ""
    try:
        ps = (
            "$p=Get-CimInstance Win32_Process -Filter 'ProcessId=%d';"
            "if($p){$q=Get-CimInstance Win32_Process -Filter ('ProcessId=%d' -f $p.ParentProcessId);"
            "Write-Output $p.CommandLine; Write-Output '---PARENT---'; Write-Output $q.CommandLine}" % (pid, pid)
        )
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=20,
        ).stdout
        parts = out.split("---PARENT---")
        return parts[0].strip(), (parts[1].strip() if len(parts) > 1 else "")
    except Exception:  # noqa: BLE001
        return "", ""


def log_stats():
    """从当天 shim 日志的最后一次启动算起，统计入队 / 完成 / 失败。"""
    import datetime
    path = LOG_DIR / ("shim-%s.log" % datetime.date.today().strftime("%Y%m%d"))
    if not path.is_file():
        return {"log": str(path), "queued": 0, "done": 0, "failed": 0, "inflight": 0}
    text = path.read_text(encoding="utf-8", errors="replace")
    start = text.rfind("监听 0.0.0.0")
    tail = text[start:] if start >= 0 else text
    queued = len(re.findall(r"任务 \w+ \(", tail))
    done = len(re.findall(r"任务 \w+ 完成", tail))
    failed = len(re.findall(r"任务 \w+ 失败", tail))
    return {"log": path.name, "queued": queued, "done": done,
            "failed": failed, "inflight": max(0, queued - done - failed)}


def state_stats():
    """从 state/jobs/*.json 统计任务状态（比日志可靠：与 shim 启动方式无关）。"""
    state_dir = Path(os.environ.get("SHIM_STATE_DIR", str(SHIM_DIR / "state"))) / "jobs"
    if not state_dir.is_dir():
        return None
    counts = {"queued": 0, "running": 0, "succeeded": 0, "failed": 0}
    for path in state_dir.glob("*.json"):
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        status = job.get("status") or "unknown"
        if status in ("loading", "running"):
            counts["running"] += 1
        elif status in counts:
            counts[status] += 1
    counts["inflight"] = counts["queued"] + counts["running"]
    counts["dir"] = str(state_dir)
    return counts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--require-idle", action="store_true",
                    help="当前有在途任务时返回失败（准备重启 shim 前用）")
    args = ap.parse_args()

    ok = True
    h = health()
    if h.get("_error"):
        log("❌ shim 健康检查失败：%s" % h["_error"])
        ok = False
    else:
        log("✅ shim 健康：%s  模型=%s" % (h.get("status"), h.get("model_type")))

    wan_py = Path(os.environ.get("WANGP_PYTHON", os.path.join(os.environ.get("WANGP_ROOT", os.path.join(os.path.expanduser("~"), "WanGP")), "env_venv", "Scripts", "python.exe")))
    if wan_py.is_file():
        probe = subprocess.run(
            [str(wan_py), "-c", "import diffusers; print('ok')"],
            capture_output=True, text=True, timeout=60,
        )
        if probe.returncode == 0:
            log("✅ WanGP 解释器能力校验通过（diffusers 可导入）")
        else:
            log("❌ WanGP 解释器能力校验失败：%s" % (probe.stderr.strip().splitlines() or [""])[-1])
            ok = False
    else:
        log("⚠️  找不到 WanGP 解释器：%s" % wan_py)

    pid = listener_pid()
    log("   端口 %d 监听 PID=%s" % (PORT, pid or "（无）"))
    if pid:
        cmd, parent_cmd = process_info(pid)
        if cmd:
            log("   命令：%s" % cmd)
        if parent_cmd:
            log("   父进程：%s" % parent_cmd)
        # 注意：Windows venv launcher 会把基础解释器的命令行暴露给 WMI，
        # 光看命令行分不清 venv/野实例，因此这里只展示、不做判定。
        # 真正的能力校验是下面那条「WanGP 解释器能否 import diffusers」。

    ss = state_stats()
    if ss:
        inflight = ss["inflight"]
        log("   任务状态（state/jobs）：排队 %d / 运行 %d / 成功 %d / 失败 %d → 在途 %d"
            % (ss["queued"], ss["running"], ss["succeeded"], ss["failed"], inflight))
    else:
        st = log_stats()
        inflight = st["inflight"]
        log("   今日日志 %s：入队 %d / 完成 %d / 失败 %d → 在途 %d"
            % (st["log"], st["queued"], st["done"], st["failed"], inflight))
    if inflight > 0:
        log("⚠️  当前有 %d 个在途任务。新版 shim 重启后会把 queued 重新入队、"
            "把 running 标记为失败，但正在进行的那一条仍会白跑；能等就等它跑完。" % inflight)
        if args.require_idle:
            ok = False

    if not ok:
        log("结果：❌ 不要提交 / 不要重启")
        return 1
    log("结果：✅ 可以提交")
    return 0


if __name__ == "__main__":
    sys.exit(main())
