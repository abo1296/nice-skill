# -*- coding: utf-8 -*-
"""逐条生成整集视频：自动找缺片、逐条提交、断点续跑、失败读真实原因。

为什么需要（2026-10-18 实测）：
  * 本地单卡串行，一条 8–14 秒镜头要 25–65 分钟；
  * ArcReel 每条任务硬超时默认 3600 秒，**排队等待也算在内** → 整批提交时后排全部超时；
  * MCP 的 `get_generation_batch` 失败时 `problem` 常是 null，真实原因在
    容器数据库 `tasks.error_message` 里。

本脚本做的事：
  1. 把 `video_poll_timeout_seconds` 调到够用（默认 10800 秒）；
  2. 从 `versions.json` 找出已经有成片的镜头，跳过；
  3. 剩余镜头**一次只提交 1 条**，等 `done=true` 再下一条；
  4. 失败时读数据库里的真实错误，按 `--retries` 重试；
  5. 遇到 `generation_active_task_conflict`（该镜已有在途任务）就等待后重试；
  6. 结束时输出 JSON 报告，退出码 0 = 全部有片。

用法：
  python run_videos.py --project reborn-revenge-v2 --script episode_1.json
  python run_videos.py --project xxx --units E1S01,E1S03 --retries 2
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mcp  # noqa: E402
import mark_recipe_verified  # noqa: E402

DEFAULT_PROJECT_ROOT = os.environ.get(
    "ARCREEL_PROJECTS_ROOT", os.path.join(os.path.expanduser("~"), "ArcReel", "deploy", "projects", "projects"))
BASE_URL = os.environ.get("ARCREEL_BASE", mcp.URL.rsplit("/mcp", 1)[0])


def log(msg: str) -> None:
    print(time.strftime("[%H:%M:%S] ") + msg, flush=True)


HERE = Path(__file__).resolve().parent


def check_reference_budget(prompts_path: str, max_refs: int, units=None) -> bool:
    """生成前查每镜参考图数；只查本次要生成的镜头。"""
    if not prompts_path or not os.path.isfile(prompts_path):
        log("⚠️  没有 prompts.json，跳过参考图预算检查")
        return True
    cmd = [sys.executable, str(HERE / "audit_reference_budget.py"),
           "--prompts", prompts_path, "--max-refs", str(max_refs)]
    intents_path = os.path.join(os.path.dirname(os.path.abspath(prompts_path)),
                                "shot_intents.json")
    if os.path.isfile(intents_path):
        cmd += ["--intents", intents_path]
    if units:
        cmd += ["--units", ",".join(units)]
    log("参考图预算：每镜 ≤ %d 张" % max_refs)
    p = subprocess.run(cmd, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        log("❌ 参考图超限，拒绝生成。先删次要参考或改 --max-refs。")
        return False
    return True


# --------------------------------------------------------------------------- #
# 配置 / 已有成片
# --------------------------------------------------------------------------- #

def ensure_poll_timeout(seconds: int) -> None:
    """把视频轮询超时调到至少 seconds（只升不降）。"""
    if seconds <= 0:
        return
    try:
        req = urllib.request.Request(
            BASE_URL + "/api/v1/system/config",
            headers={"Authorization": "Bearer " + mcp.KEY})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8-sig"))
        current = int((data.get("settings") or {}).get(
            "video_poll_timeout_seconds") or 0)
        if current >= seconds:
            log("视频轮询超时已为 %s 秒（≥ %s），不改" % (current, seconds))
            return
        body = json.dumps({"video_poll_timeout_seconds": seconds}).encode()
        req = urllib.request.Request(
            BASE_URL + "/api/v1/system/config", data=body, method="PATCH",
            headers={"Authorization": "Bearer " + mcp.KEY,
                     "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=30).read()
        log("视频轮询超时 %s → %s 秒" % (current, seconds))
    except Exception as exc:  # noqa: BLE001
        log("⚠️  设置轮询超时失败（继续跑）：%s" % exc)


def versions_by_unit(project: str, project_root: str) -> dict[str, dict]:
    """unit → {count, file, duration_seconds}；file 相对项目目录。

    reference_video 的 ArcReel 版本不写 ``versions.json`` 的 ``videos``（实测为空），
    只落 ``versions/reference_videos/<unit>_vN_*.mp4`` 与 ``reference_videos/<unit>.mp4``。
    只读 versions.json 会永远认为“0 个版本”，于是跳过判定失效、只能靠 --force。
    这里两种来源合并计数，versions.json 仍是首选文件来源。
    """
    base = Path(project_root) / project
    path = base / "versions" / "versions.json"
    data = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception as exc:  # noqa: BLE001
            log("⚠️  读取 versions.json 失败：%s" % exc)

    out = {}
    # reference_video 的版本在 reference_videos 表；storyboard 在 videos 表。
    table = (data.get("reference_videos") or data.get("videos") or {})
    for unit, item in table.items():
        vers = item.get("versions") or []
        latest = vers[-1] if vers else {}
        out[unit] = {
            "count": len(vers),
            "file": latest.get("file"),
            "duration_seconds": float(latest.get("duration_seconds") or 0),
        }

    # 只有 versions.json 没给出有效版本时才回退到文件扫描；否则会重复计数，
    # 而且 sorted() 的第一项是 v1，会把 file 指到旧版（实测 v3 出片后仍探 v1）。
    versioned = base / "versions" / "reference_videos"
    if versioned.is_dir():
        for f in sorted(versioned.glob("*.mp4")):
            unit = f.name.split("_v", 1)[0]
            if not re.match(r"^E\d+U\d+$", unit):
                continue
            rec = out.setdefault(unit, {"count": 0, "file": None, "duration_seconds": 0})
            if rec["count"]:
                continue
            rec["count"] = 1
            rec["file"] = str(f.relative_to(base))

    current = base / "reference_videos"
    if current.is_dir():
        for f in sorted(current.glob("E*U*.mp4")):
            unit = f.stem
            rec = out.setdefault(unit, {"count": 0, "file": None, "duration_seconds": 0})
            if rec["count"] == 0:
                rec["count"] = 1
                rec["file"] = str(f.relative_to(base))

    if not path.is_file():
        log("⚠️  找不到 %s；按 reference_videos 目录计版本" % path)
    return out


def video_has_audio(project: str, project_root: str, rel_file: str | None) -> bool | None:
    if not rel_file:
        return None
    path = Path(project_root) / project / rel_file
    if not path.is_file():
        return None
    cmd = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
           "-of", "json", str(path)]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
        data = json.loads(p.stdout or "{}")
        return any(s.get("codec_type") == "audio" for s in data.get("streams") or [])
    except Exception:  # noqa: BLE001
        return None


def all_scene_ids(project: str, script: str) -> list[str]:
    r = mcp.call("get_episode_script", {"project": project, "script": script})
    body = r.get("episode_script") or {}
    payload = body.get("script") or {}
    # reference_video 剧本是 video_units，没有 scenes；不兼容会让“整集生成”静默跑 0 条。
    units = payload.get("video_units") or []
    if units:
        return [u.get("unit_id") for u in units if u.get("unit_id")]
    scenes = payload.get("scenes") or []
    return [s.get("scene_id") for s in scenes if s.get("scene_id")]


def load_json(path: str | None) -> dict:
    if not path or not Path(path).is_file():
        return {}
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        log("⚠️  读取 %s 失败：%s" % (path, exc))
        return {}


def script_durations(script_plan: dict) -> dict[str, float]:
    out = {}
    # reference_video 用 video_units；只读 scenes 会让 ETA 永远按 10 秒/条估。
    items = ((script_plan or {}).get("scenes")
             or (script_plan or {}).get("video_units")
             or (script_plan or {}).get("units") or [])
    for sc in items:
        sid = sc.get("scene_id") or sc.get("shot_id") or sc.get("unit_id")
        if sid:
            out[str(sid)] = float(sc.get("duration_seconds") or 0)
    return out


def prompt_contract_preflight(project_dir: str, script: str, todo: list[str]) -> bool:
    """H3 提示词契约（v3.6.90）：逐句说话人绑定等，FAIL 直接拒跑。

    ⚠️ v3.6.102：检查失败不再“跳过放行”。之前的实现在 cwd 不是项目目录时
    找不到 project.json，异常被吞掉后 return True，等于整套契约检查形同虚设
    （2026-10-24 three-case-reversal 13 条全部带病生成）。
    """
    try:
        import audit_h3_prompt as ahp
    except Exception as exc:  # noqa: BLE001
        log("❌ 无法加载 audit_h3_prompt：%s —— 拒绝提交（确认绕过加 --skip-prompt-contract）" % exc)
        return False
    design = os.path.join(project_dir, "build", "shot_design_v2.json")
    try:
        items, fails = ahp.check_project(project_dir, script, todo,
                                         design=design if os.path.isfile(design) else None)
    except Exception as exc:  # noqa: BLE001
        log("❌ 提示词契约检查失败（%s）—— 拒绝提交（确认绕过加 --skip-prompt-contract）" % exc)
        return False
    for uid, r in items.items():
        for w in r.get("warns") or []:
            log("   ⚠️ %s：%s" % (uid, w))
    if fails:
        log("❌ 提示词契约未过：")
        for f in fails:
            log("   - " + f)
        log("   先改提示词；确认要绕过时加 --skip-prompt-contract")
        return False
    log("✅ 提示词契约通过（%d 个 unit）" % len(items))
    return True


def risk_preflight(prompts: dict, script_plan: dict, report_path: str | None) -> dict:
    """调用 check_video_risks，返回 {unit: {...}}；可选落盘。"""
    if not prompts:
        return {}
    try:
        import check_video_risks as cvr
    except Exception as exc:  # noqa: BLE001
        log("⚠️  无法加载 check_video_risks：%s" % exc)
        return {}
    units = cvr.analyze(prompts, script_plan)
    summary = cvr.summarize(units)
    if report_path:
        Path(report_path).parent.mkdir(parents=True, exist_ok=True)
        Path(report_path).write_text(json.dumps(
            {"prompts": "(run_videos)", "units": units, "summary": summary},
            ensure_ascii=False, indent=1), encoding="utf-8")
    return units


def target_variants(explicit: str | None, lanes: dict, wanted: list[str]) -> dict[str, int]:
    out = {}
    if explicit:
        for part in explicit.split(","):
            unit, _, n = part.partition("=")
            unit = unit.strip()
            if not unit:
                continue
            try:
                out[unit] = max(1, int(n or 1))
            except ValueError:
                log("⚠️  --variants 忽略 %s" % part)
    elif lanes:
        for unit, v in (lanes.get("lanes") or {}).items():
            out[str(unit)] = max(1, int(v.get("variants") or 1))
    return {u: out.get(u, 1) for u in wanted}


def timing_rate() -> tuple[float, str]:
    """返回 (分钟/视频秒, 来源)。没有校准就用旧估值 1.25。"""
    cal = load_json(str(Path("build") / "timing_calibration.json"))
    rate = cal.get("minutes_per_video_second")
    if rate:
        return float(rate), "calibrated(n=%s)" % cal.get("sample_count")
    return 1.25, "legacy-estimate"


# --------------------------------------------------------------------------- #
# 真实失败原因（MCP 的 problem 常是 null）
# --------------------------------------------------------------------------- #

def db_errors(batch_id: str) -> str:
    code = (
        "import sqlite3,json,sys;"
        "c=sqlite3.connect('/app/projects/arcreel.db');c.row_factory=sqlite3.Row;"
        "rows=[dict(r) for r in c.execute("
        "\"select bt.unit_id,t.status,t.error_message from batch_tasks bt "
        "left join tasks t on t.task_id=bt.task_id where bt.batch_id=?\",(sys.argv[1],))];"
        "print(json.dumps(rows,ensure_ascii=False))"
    )
    try:
        p = subprocess.run(
            ["docker", "exec", "deploy-arcreel-1", "/app/.venv/bin/python",
             "-c", code, batch_id],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=60)
        if p.returncode != 0:
            return p.stderr.strip()[-400:]
        rows = json.loads(p.stdout.strip().splitlines()[-1])
        parts = ["%s: %s" % (r.get("unit_id"), r.get("error_message") or r.get("status"))
                 for r in rows if r.get("error_message")]
        return " ; ".join(parts) or json.dumps(rows, ensure_ascii=False)[:400]
    except Exception as exc:  # noqa: BLE001
        return "（读数据库失败：%s）" % exc


# --------------------------------------------------------------------------- #
# 提交 + 轮询
# --------------------------------------------------------------------------- #

def submit_one(project: str, script: str, unit: str, force: bool = False) -> dict:
    payload = {
        "project": project, "script": script,
        "target": {"scope": "scene", "ids": [unit]},
    }
    if force:
        payload["force"] = True
    return mcp.call("generate_videos", payload)


def wait_batch(project: str, batch_id: str, timeout: int) -> dict | None:
    deadline = time.time() + timeout + 600
    last = ""
    while time.time() < deadline:
        try:
            gb = mcp.call("get_generation_batch",
                          {"project": project, "batch_id": batch_id}).get("generation_batch") or {}
        except Exception as exc:  # noqa: BLE001
            log("      ⚠️ 轮询异常：%s，30s 后重试" % exc)
            time.sleep(30)
            continue
        c = gb.get("counts") or {}
        msg = "q=%s r=%s s=%s f=%s" % (c.get("queued"), c.get("running"),
                                       c.get("succeeded"), c.get("failed"))
        if msg != last:
            log("      " + msg)
            last = msg
        if gb.get("done"):
            return gb
        try:
            interval = max(3, int(gb.get("poll_after_seconds") or 5))
        except (TypeError, ValueError):
            interval = 5
        time.sleep(interval)
    return None


def run_unit(project: str, script: str, unit: str, retries: int,
             poll_timeout: int, force: bool = False) -> dict:
    for attempt in range(1, retries + 2):
        log("%s 第 %d 次提交%s" % (unit, attempt, "（force 新版本）" if force else ""))
        try:
            r = submit_one(project, script, unit, force=force)
        except Exception as exc:  # noqa: BLE001
            log("   ✗ 提交异常：%s" % exc)
            time.sleep(30)
            continue

        gb = r.get("generation_batch") or {}
        if gb.get("batch_id"):
            batch_id = gb["batch_id"]
            log("   batch=%s" % batch_id)
            result = wait_batch(project, batch_id, poll_timeout)
            if result and (result.get("counts") or {}).get("succeeded", 0) >= 1:
                log("   ✅ %s 完成" % unit)
                return {"unit": unit, "ok": True, "batch_id": batch_id,
                        "attempts": attempt}
            if result:
                skipped = ((result.get("generation_result") or {}).get("skipped")
                           or result.get("skipped") or [])
                if skipped:
                    log("   ⚠️ %s 已有产物被跳过（%s）；要重生成请加 --force"
                        % (unit, ", ".join(str(s.get("artifact_status") or "existing")
                                          for s in skipped)))
                    return {"unit": unit, "ok": False, "batch_id": batch_id,
                            "skipped": skipped, "attempts": attempt}
            err = db_errors(batch_id)
            log("   ❌ %s 失败：%s" % (unit, err))
            if attempt <= retries:
                log("   %d 秒后重试" % 20)
                time.sleep(20)
            continue

        # 没有 batch：可能是已有成片被跳过，或被在途任务挡住
        gr = r.get("generation_result") or {}
        items = gr.get("items") or []
        item = items[0] if items else {}
        problem = item.get("problem") or {}
        if item.get("state") in ("succeeded", "skipped"):
            log("   ✅ %s 已有成片（%s）" % (unit, item.get("state")))
            return {"unit": unit, "ok": True, "attempts": attempt}
        if problem.get("code") == "generation_active_task_conflict":
            log("   该镜已有在途任务（%s），等待 60 秒后重试"
                % (problem.get("params") or {}).get("task_id"))
            time.sleep(60)
            continue
        log("   ❌ 提交被拒：%s" % json.dumps(problem or r, ensure_ascii=False)[:400])
        if attempt <= retries:
            time.sleep(20)
    return {"unit": unit, "ok": False, "attempts": retries + 1}


def main() -> int:
    ap = argparse.ArgumentParser(description="逐条生成整集视频（断点续跑 + 风险预检 + 车道）")
    ap.add_argument("--project", required=True)
    ap.add_argument("--script", default="episode_1.json")
    ap.add_argument("--units", default=None, help="逗号分隔；省略=全部镜头")
    ap.add_argument("--retries", type=int, default=1, help="每条失败后的重试次数")
    ap.add_argument("--poll-timeout", type=int, default=10800,
                    help="单条轮询超时秒数；同时会把项目设置调到这个值（0=不改）")
    ap.add_argument("--project-root", default=DEFAULT_PROJECT_ROOT)
    ap.add_argument("--report", default=None)
    ap.add_argument("--prompts", default=str(Path("build") / "prompts.json"),
                    help="文字烧录风险预检输入；不存在则跳过")
    ap.add_argument("--script-plan", default=str(Path("build") / "script_plan.json"))
    ap.add_argument("--risk-policy", choices=("block", "test", "allow"), default="block",
                    help="block=有 high 就拒跑；test=只跑第一条 high 试片；allow=照跑")
    ap.add_argument("--risk-report", default=str(Path("build") / "video_risk_report.json"))
    ap.add_argument("--lanes", default=str(Path("build") / "video_lanes.json"),
                    help="plan_video_lanes.py 输出；存在则读 variants")
    ap.add_argument("--variants", default=None,
                    help="覆盖车道：unit=count（如 E1S18=2）；省略=读 lanes")
    ap.add_argument("--force", action="store_true",
                    help="强制重生成指定镜头（已有成片/stale 也重跑）")
    ap.add_argument("--max-refs", type=int, default=5,
                    help="每镜参考图上限；超限拒跑")
    ap.add_argument("--skip-reference-budget", action="store_true",
                    help="跳过参考图预算检查（不建议）")
    ap.add_argument("--recipe-usage", default=str(Path("build") / "recipe_usage.json"),
                    help="compile_with_recipes.py 写出的镜头→配方对照表")
    ap.add_argument("--no-auto-verify", action="store_true",
                    help="出片后不自动把配方标为已验证")
    ap.add_argument("--skip-prompt-contract", action="store_true",
                    help="跳过 H3 提示词契约检查（默认 FAIL 拒跑，不建议）")
    args = ap.parse_args()

    started_at = time.strftime("%Y-%m-%dT%H:%M:%S")
    ensure_poll_timeout(args.poll_timeout)

    versions = versions_by_unit(args.project, args.project_root)
    if args.units:
        wanted = [u.strip() for u in args.units.split(",") if u.strip()]
    else:
        wanted = all_scene_ids(args.project, args.script)

    lanes = load_json(args.lanes)
    variants = target_variants(args.variants, lanes, wanted)
    recipe_usage = {} if args.no_auto_verify else load_json(args.recipe_usage)
    if recipe_usage:
        log("配方对照：%d 镜；出片成功后自动标已验证" % len(recipe_usage))
    todo, forced = [], set()
    for unit in wanted:
        have = int((versions.get(unit) or {}).get("count") or 0)
        if args.force:
            todo.append(unit)
            forced.add(unit)
        elif have < variants.get(unit, 1):
            todo.append(unit)
            if have:
                forced.add(unit)

    log("镜头 %d 个；已有多版 %d 个；待生成 %d 个：%s"
        % (len(wanted), len([u for u in wanted if u in versions]), len(todo), ", ".join(todo)))
    if forced:
        log("其中 %s 已有成片，按车道/--variants 追加新版本" % ", ".join(sorted(forced)))

    # H3 提示词契约：逐句说话人绑定等；FAIL 直接拒跑，不烧一小时
    project_dir = str(Path(args.project_root) / args.project)
    if not args.skip_prompt_contract and not prompt_contract_preflight(project_dir, args.script, todo):
        return 1

    # 参考图预算：只查本次要生成的镜头，避免被无关超限镜挡住
    if not args.skip_reference_budget:
        if not check_reference_budget(args.prompts, args.max_refs, todo):
            return 1

    # 文字烧录风险预检（有 prompts 才做）
    script_plan = load_json(args.script_plan)
    prompts = load_json(args.prompts)
    risk_units = risk_preflight(prompts, script_plan, args.risk_report)
    high = [u for u, v in risk_units.items() if (v or {}).get("risk") == "high"]
    counts = {"high": len(high),
              "medium": sum(1 for v in risk_units.values() if (v or {}).get("risk") == "medium"),
              "low": sum(1 for v in risk_units.values() if (v or {}).get("risk") == "low")}
    if risk_units:
        log("文字风险：high %d / medium %d / low %d" %
            (counts["high"], counts["medium"], counts["low"]))
        if high:
            log("  高风险：%s" % ", ".join(high))

    if not todo:
        log("✅ 全部镜头已达目标版本数，无需生成")
        return 0

    todo_high = [u for u in todo if u in high]
    if args.risk_policy == "block" and todo_high:
        log("❌ --risk-policy block：%s 高风险，先试片或改提示词。"
            % ", ".join(todo_high))
        log("   试片：--risk-policy test；审核后：--risk-policy allow")
        return 1
    test_restricted = args.risk_policy == "test" and bool(todo_high)
    if test_restricted:
        todo = todo_high[:1]
        log("试片模式：只跑高风险第一条 %s；审完用 --risk-policy allow 再跑整批" % todo[0])

    durations = script_durations(script_plan)
    rate, rate_src = timing_rate()
    planned = sum(durations.get(u) or 10.0 for u in todo)
    estimate = planned * rate
    log("预计 %.0f 分钟（视频 %.0f 秒 × %.2f 分钟/秒，%s）"
        % (estimate, planned, rate, rate_src))
    if rate_src == "legacy-estimate":
        log("   旧估值 1.25 分钟/秒不可靠；跑完用 calibrate_timing.py 校准")

    results = []
    for unit in todo:
        t0 = time.time()
        res = run_unit(args.project, args.script, unit, args.retries,
                       args.poll_timeout, force=unit in forced)
        res["elapsed_seconds"] = round(time.time() - t0, 1)
        info = versions_by_unit(args.project, args.project_root).get(unit) or {}
        res["duration_seconds"] = info.get("duration_seconds") or durations.get(unit) or 0
        res["file"] = info.get("file")
        res["native_audio"] = video_has_audio(args.project, args.project_root,
                                              info.get("file"))
        if res.get("ok"):
            log("   %s 用时 %.1f 分钟；原生音轨：%s"
                % (unit, res["elapsed_seconds"] / 60.0,
                   {True: "有", False: "无", None: "未探到"}[res["native_audio"]]))
            recipe_ids = recipe_usage.get(unit) or []
            if recipe_ids:
                total = mark_recipe_verified.mark_verified(
                    recipe_ids, "run_videos %s/%s 真实出片" % (args.project, unit))
                log("   配方已验证：%s（累计 %d）" % ("、".join(recipe_ids), total))
        results.append(res)

    missing = [r["unit"] for r in results if not r["ok"]]
    finished_at = time.strftime("%Y-%m-%dT%H:%M:%S")
    report = {"project": args.project, "script": args.script,
              "started_at": started_at, "finished_at": finished_at,
              "timing": {"minutes_per_video_second": rate, "source": rate_src,
                         "planned_video_seconds": round(planned, 1),
                         "estimated_minutes": round(estimate, 1)},
              "risk": {"policy": args.risk_policy, "counts": counts, "high": high},
              "variants": {u: variants.get(u, 1) for u in todo},
              "results": results, "missing": missing}
    report_path = args.report or str(Path("build") / "video_run_report.json")
    Path(report_path).parent.mkdir(parents=True, exist_ok=True)
    Path(report_path).write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    log("报告：%s" % report_path)
    if missing:
        log("❌ 仍缺 %d 条：%s" % (len(missing), ", ".join(missing)))
        return 1
    if test_restricted:
        log("⚠️ 试片完成（只跑了 %s）；审过后用 --risk-policy allow 跑剩余镜头" % ", ".join(todo))
        return 0
    log("✅ 全部完成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
