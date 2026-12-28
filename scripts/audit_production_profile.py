# -*- coding: utf-8 -*-
"""生产画像证据审计（v3.6.46）。

检查「画像声明」与「实际产物」是否自洽：
  - 单镜时长 vs 画像典型带
  - image_prompt.scene + video_prompt.action 长度 vs 画像带宽
  - 每镜参考图数量 vs 画像范围
  - 音频/宫格/脚本表使用 vs 画像策略
  - workflow_shape 是否有对应证据

观察性数据只报 WARN；矛盾/不可能配置才 FAIL。
用法：
  python audit_production_profile.py --project <项目目录> \
      --shot-ledger build/shot_ledger.json --prompts build/prompts.json \
      --script-plan build/script_plan.json --versions build/versions.json
退出码：有 FAIL → 1；只有 WARN → 0。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics

PROFILES = {
    # median/shot 是秒；prompt 是 scene+action 字符数（完整渲染 prompt 的近似缩放带）
    "short_drama": {
        "label": "短剧", "median": (9.0, 15.0), "shot": (5.0, 15.0),
        "prompt": (350, 1200), "refs": (1, 8), "audio": "common",
    },
    "commercial_tvc": {
        "label": "广告 TVC", "median": (6.0, 12.0), "shot": (3.0, 12.0),
        "prompt": (250, 900), "refs": (1, 4), "audio": "common",
    },
    "animation": {
        "label": "动画", "median": (10.0, 15.0), "shot": (5.0, 15.0),
        "prompt": (350, 1200), "refs": (2, 8), "audio": "common",
    },
    "period_style": {
        "label": "古风/风格片", "median": (3.0, 8.0), "shot": (3.0, 8.0),
        "prompt": (250, 900), "refs": (0, 2), "audio": "none",
    },
}
WORKFLOW_SHAPES = {
    "image_to_video", "image_chain", "draft_final", "audio_driven",
    "grid", "reference_video", "script_table", "text_to_video",
}
SHAPE_REQUIRED = {
    "reference_video": "reference_video",
    "audio_driven": "audio_driven",
    "grid_3d": "grid",
}
HARD_MAX = 15.0
REF_RE = re.compile(r"@\[([^\]]+)\]")


def _load(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _median(values):
    return round(statistics.median(values), 2) if values else None


def _fmt(value, suffix=""):
    return "N/A" if value is None else "%s%s" % (value, suffix)


def _prompt_pair(item):
    """返回 (scene 文本, action 文本)，兼容旧版字符串与新版 dict。"""
    if not isinstance(item, dict):
        return str(item or ""), ""
    image = item.get("image_prompt")
    video = item.get("video_prompt")
    if isinstance(image, str):
        scene = image
    elif isinstance(image, dict):
        scene = image.get("scene") or ""
    else:
        scene = ""
    if isinstance(video, str):
        action = video
    elif isinstance(video, dict):
        action = video.get("action") or ""
    else:
        action = ""
    return scene, action


def _iter_prompts(data):
    """返回 {shot_id: {len, refs: set}}，兼容 dict / list。"""
    out = {}
    if isinstance(data, dict):
        items = data.items()
    elif isinstance(data, list):
        items = []
        for i, item in enumerate(data):
            sid = item.get("scene_id") or item.get("shot_id") or item.get("id") or str(i)
            items.append((sid, item))
    else:
        return out
    for sid, item in items:
        scene, action = _prompt_pair(item)
        text = scene + "\n" + action
        out[str(sid)] = {
            "len": len(scene) + len(action),
            "refs": set(REF_RE.findall(text)),
        }
    return out


def _script_refs(script_plan):
    """从 script_plan 的场景字段统计每镜参考主体数。"""
    out = {}
    scenes = (script_plan or {}).get("scenes") or []
    for sc in scenes:
        sid = str(sc.get("scene_id") or sc.get("shot_id") or "")
        if not sid:
            continue
        names = []
        for key in ("characters_in_scene", "characters_in_segment", "scenes", "props"):
            value = sc.get(key)
            if isinstance(value, list):
                names.extend(str(x) for x in value)
        out[sid] = len({x for x in names if x})
    return out


def _audio_count(script_plan, versions):
    """优先用 utterances 计数；没有 utterances 时才回落到 versions.audio，避免双计。"""
    utterances = 0
    for sc in (script_plan or {}).get("scenes") or []:
        for utt in sc.get("utterances") or []:
            if isinstance(utt, dict) and utt.get("kind") in ("voiceover", "dialogue"):
                if (utt.get("text") or "").strip():
                    utterances += 1
    audio = (versions or {}).get("audio") or {}
    audio_versions = len(audio) if isinstance(audio, dict) else 0
    return utterances if utterances else audio_versions


def _grid_count(versions, profile):
    count = 0
    grids = (versions or {}).get("grids") or {}
    if isinstance(grids, dict):
        count += len(grids)
    elif isinstance(grids, list):
        count += len(grids)
    artifacts = (profile or {}).get("artifacts") or {}
    grid_images = artifacts.get("grid_images")
    if isinstance(grid_images, list):
        count += len(grid_images)
    return count


def _validate_declaration(profile, fails, warns):
    arche = profile.get("archetype")
    prod = profile.get("production_profile")
    if prod in (None, ""):
        warns.append("未声明 production_profile —— 跳过画像带宽检查；"
                     "新项目建议按 references/production-profiles.md 补上")
    elif prod not in PROFILES:
        fails.append("production_profile 必须是 %s 之一，当前=%r"
                     % (" / ".join(PROFILES), prod))

    shapes = profile.get("workflow_shape")
    if shapes in (None, []):
        warns.append("未声明 workflow_shape —— 无法核对生产链路证据")
        return None, prod
    if not isinstance(shapes, list):
        fails.append("workflow_shape 必须是数组，当前=%r" % (shapes,))
        return None, prod
    if any(not isinstance(x, str) for x in shapes):
        fails.append("workflow_shape 只能包含字符串")
        return None, prod
    unknown = sorted(set(shapes) - WORKFLOW_SHAPES)
    if unknown:
        fails.append("workflow_shape 含未知值 %r" % unknown)
    dupes = sorted({x for x in shapes if shapes.count(x) > 1})
    if dupes:
        fails.append("workflow_shape 含重复值 %r" % dupes)
    need = SHAPE_REQUIRED.get(arche)
    if need and need not in shapes:
        fails.append("archetype=%s 必须声明 workflow_shape 含 %r" % (arche, need))
    return shapes, prod


def _resolve_paths(args):
    base = None
    profile_path = args.profile
    if profile_path:
        base = os.path.dirname(os.path.abspath(profile_path))
        if os.path.basename(base) == "build":
            base = os.path.dirname(base)
    elif args.project:
        base = os.path.abspath(args.project)
        profile_path = os.path.join(base, "build", "project_profile.json")
    else:
        raise SystemExit("❌ 必须给 --project 或 --profile")

    def pick(explicit, *candidates):
        if explicit:
            return explicit, True
        for name in candidates:
            path = os.path.join(base, name)
            if os.path.exists(path):
                return path, False
        return os.path.join(base, candidates[0]), False

    shot, shot_explicit = pick(args.shot_ledger, "build/shot_ledger.json",
                               "build/shot_ledger_story.json")
    prompts, _ = pick(args.prompts, "build/prompts.json")
    script_plan, _ = pick(args.script_plan, "build/script_plan.json")
    versions, _ = pick(args.versions, "versions/versions.json", "build/versions.json")
    return base, profile_path, shot, shot_explicit, prompts, script_plan, versions


def check(args):
    fails, warns = [], []
    base, profile_path, shot_path, shot_explicit, prompts_path, plan_path, versions_path = _resolve_paths(args)

    if not os.path.isfile(profile_path):
        fails.append("找不到 project_profile.json：%s" % profile_path)
        return fails, warns, {}
    profile = _load(profile_path)
    shapes, prod = _validate_declaration(profile, fails, warns)
    band = PROFILES.get(prod) if prod in PROFILES else None

    # 1) 时长
    if not os.path.isfile(shot_path):
        (fails if shot_explicit else warns).append("找不到镜头账本：%s" % shot_path)
        shots = []
    else:
        try:
            shots = (_load(shot_path).get("shots") or [])
        except Exception as exc:
            fails.append("读取镜头账本失败：%s" % exc)
            shots = []
    durations = []
    for s in shots:
        sid = str(s.get("shot_id") or s.get("scene_id") or "")
        d = _num(s.get("duration_seconds"))
        if d <= 0:
            fails.append("%s 时长非正：%s" % (sid, s.get("duration_seconds")))
        elif d > HARD_MAX:
            fails.append("%s 时长 %.1fs 超过本地硬顶 %.0fs" % (sid, d, HARD_MAX))
        else:
            durations.append(d)
    median_d = _median(durations)
    if band and durations:
        lo, hi = band["median"]
        if not (lo <= median_d <= hi):
            warns.append("单镜时长中位 %.1fs 不在 %s 典型带 %.0f–%.0fs"
                         % (median_d, band["label"], lo, hi))
        slo, shi = band["shot"]
        out = sum(1 for d in durations if d < slo or d > shi)
        if out / len(durations) > 0.20:
            warns.append("%d/%d 镜（%.0f%%）超出 %s 单镜范围 %.0f–%.0fs"
                         % (out, len(durations), 100 * out / len(durations),
                            band["label"], slo, shi))

    # 2) 提示词
    prompt_stats = {}
    if os.path.isfile(prompts_path):
        try:
            prompt_stats = _iter_prompts(_load(prompts_path))
        except Exception as exc:
            fails.append("读取 prompts 失败，无法核对画像：%s" % exc)
    else:
        warns.append("找不到 prompts.json：%s" % prompts_path)
    lengths = [v["len"] for v in prompt_stats.values()]
    median_len = _median(lengths)
    if band and lengths:
        lo, hi = band["prompt"]
        if not (lo <= median_len <= hi):
            warns.append("提示词 scene+action 中位 %d 字不在 %s 带宽 %d–%d"
                         % (median_len, band["label"], lo, hi))
    if shots and prompt_stats:
        ledger_ids = {str(s.get("shot_id") or s.get("scene_id")) for s in shots}
        missing = ledger_ids - set(prompt_stats)
        if len(missing) / len(ledger_ids) > 0.20:
            warns.append("%d/%d 个镜头没有对应提示词（>20%%）"
                         % (len(missing), len(ledger_ids)))

    # 3) 参考图
    script_refs = {}
    if os.path.isfile(plan_path):
        try:
            script_refs = _script_refs(_load(plan_path))
        except Exception as exc:
            fails.append("读取 script_plan 失败，无法核对画像：%s" % exc)
    else:
        warns.append("找不到 script_plan.json：%s" % plan_path)
    ref_counts = []
    for sid, stats in prompt_stats.items():
        n = len(stats["refs"])
        if script_refs.get(sid):
            n = max(n, script_refs[sid])
        ref_counts.append(n)
    if not ref_counts and script_refs:
        ref_counts = list(script_refs.values())
    median_ref = _median(ref_counts)
    if band and ref_counts:
        lo, hi = band["refs"]
        if not (lo <= median_ref <= hi):
            warns.append("参考图中位 %s 不在 %s 范围 %d–%d"
                         % (median_ref, band["label"], lo, hi))
        zero = sum(1 for n in ref_counts if n == 0)
        if prod in ("short_drama", "animation") and zero == len(ref_counts):
            warns.append("%s 全项目 0 参考图 —— 镜头一致性风险高" % band["label"])
        elif zero / len(ref_counts) > 0.30:
            warns.append("%d/%d 镜（%.0f%%）没有参考图"
                         % (zero, len(ref_counts), 100 * zero / len(ref_counts)))

    # 4) 音频 / 宫格 / 脚本表 / 必产
    versions = _load(versions_path) if os.path.isfile(versions_path) else {}
    if not os.path.isfile(versions_path):
        warns.append("找不到 versions.json：%s" % versions_path)
    audio_count = _audio_count(_load(plan_path) if os.path.isfile(plan_path) else {}, versions)
    grid_count = _grid_count(versions, profile)
    if band:
        if band["audio"] == "none" and audio_count > 0:
            warns.append("%s 通常不做音频节点，当前发现 %d 条旁白/对白"
                         % (band["label"], audio_count))
        elif band["audio"] == "common" and prod in ("short_drama", "animation") and audio_count == 0:
            warns.append("%s 通常有旁白/对白，当前 0 条 —— 确认是否纯画面" % band["label"])
        if prod == "period_style" and grid_count > 0:
            warns.append("古风/风格片通常不用宫格，当前发现 %d 条宫格记录" % grid_count)

    arche = profile.get("archetype")
    if arche == "grid_3d" and grid_count == 0:
        fails.append("archetype=grid_3d 但没有任何宫格证据")

    if shapes:
        if "script_table" in shapes:
            warns.append("workflow_shape 含 script_table：ArcReel 没有 script 节点，只作外部备注")
        if "audio_driven" in shapes and audio_count == 0:
            warns.append("workflow_shape=audio_driven 但没发现旁白/对白或 audio 版本")
        if "grid" in shapes and grid_count == 0:
            warns.append("workflow_shape=grid 但没发现宫格证据")
        if "reference_video" in shapes:
            artifact = ((profile.get("artifacts") or {}).get("reference_video"))
            if not artifact:
                fails.append("workflow_shape=reference_video 但 artifacts.reference_video 为空")

    metrics = {
        "production_profile": prod,
        "workflow_shape": shapes,
        "shots": len(shots),
        "median_duration": median_d,
        "median_prompt_len": median_len,
        "median_refs": median_ref,
        "audio_count": audio_count,
        "grid_count": grid_count,
        "prompts": len(prompt_stats),
        "profile_path": profile_path,
        "shot_ledger": shot_path,
        "prompts_path": prompts_path,
        "script_plan": plan_path,
        "versions": versions_path,
    }
    return fails, warns, metrics


def main():
    ap = argparse.ArgumentParser(description="生产画像证据审计")
    ap.add_argument("--project", help="项目目录（默认读 build/project_profile.json 等）")
    ap.add_argument("--profile", help="直接指定 project_profile.json")
    ap.add_argument("--shot-ledger", help="镜头账本 JSON")
    ap.add_argument("--prompts", help="prompts.json")
    ap.add_argument("--script-plan", help="script_plan.json")
    ap.add_argument("--versions", help="versions.json")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    fails, warns, metrics = check(args)
    if args.json:
        print(json.dumps({"fails": fails, "warns": warns, "metrics": metrics},
                         ensure_ascii=False, indent=1))
    else:
        print("=" * 68)
        print("生产画像证据审计")
        print("=" * 68)
        print("画像:", metrics.get("production_profile") or "（未声明）",
              "｜shape:", ", ".join(metrics.get("workflow_shape") or []) or "（未声明）")
        print("镜头 %s ｜ 中位时长 %s ｜ 提示词中位 %s ｜ 参考图中位 %s"
              % (metrics.get("shots"),
                 _fmt(metrics.get("median_duration"), "s"),
                 _fmt(metrics.get("median_prompt_len"), " 字"),
                 _fmt(metrics.get("median_refs"))))
        print("旁白/对白 %s ｜ 宫格 %s"
              % (metrics.get("audio_count"), metrics.get("grid_count")))
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 68)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
