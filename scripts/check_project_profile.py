# -*- coding: utf-8 -*-
"""项目原型校验（硬闸门）：开项目先定原型，再决定走哪条 SOP。

用法：
  python check_project_profile.py --project <项目目录> --stage plan
  python check_project_profile.py --project <项目目录> --stage pre-generate
  python check_project_profile.py --profile build/project_profile.json --stage plan

退出码：有 FAIL → 1；只有 WARN → 0。
"""
import argparse
import json
import os

ARCHETYPES = {
    "script_driven": {
        "label": "剧本驱动",
        "required": ["story_package", "shot_ledger", "production_script"],
    },
    "asset_driven": {
        "label": "资产参考图驱动",
        "required": ["shot_ledger", "visual_refs"],
    },
    "reference_video": {
        "label": "参考视频驱动",
        "required": ["reference_video"],
    },
    "audio_driven": {
        "label": "音乐/对口型驱动",
        "required": ["audio_track", "audio_segments"],
    },
    "grid_3d": {
        "label": "3D/宫格流",
        "required": ["grid_images"],
    },
}

ASPECTS = {"9:16", "16:9", "21:9", "1:1", "4:3"}
NARRATION = {"use_tts", "post_production", "none"}

# v3.6.46：第二维「生产画像」。可选，缺失只 WARN，保持旧项目兼容。
PRODUCTION_PROFILES = {
    "short_drama": "短剧",
    "commercial_tvc": "广告 TVC",
    "animation": "动画",
    "period_style": "古风/风格片",
}
WORKFLOW_SHAPES = {
    "image_to_video",
    "image_chain",
    "draft_final",
    "audio_driven",
    "grid",
    "reference_video",
    "script_table",
    "text_to_video",
}
# archetype 与 workflow_shape 的最小一致性要求。
SHAPE_REQUIRED = {
    "reference_video": "reference_video",
    "audio_driven": "audio_driven",
    "grid_3d": "grid",
}


def _load(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def _exists(base, value):
    if isinstance(value, list):
        return all(_exists(base, v) for v in value)
    if not isinstance(value, str) or not value:
        return False
    path = value if os.path.isabs(value) else os.path.join(base, value)
    return os.path.exists(path)


def _check_production(profile, fails, warns):
    """校验第二维 production_profile / workflow_shape，可选但写了必须自洽。"""
    arche = profile.get("archetype")
    prod = profile.get("production_profile")
    if prod in (None, ""):
        warns.append("未声明 production_profile（短剧/广告/动画/古风）—— 旧项目可忽略；"
                     "新项目建议按 references/production-profiles.md 补上")
    elif prod not in PRODUCTION_PROFILES:
        fails.append("production_profile 必须是 %s 之一，当前=%r"
                     % (" / ".join(PRODUCTION_PROFILES), prod))

    shapes = profile.get("workflow_shape")
    if shapes in (None, []):
        warns.append("未声明 workflow_shape（image_to_video / image_chain / draft_final / "
                     "audio_driven / grid / reference_video / script_table / text_to_video）")
        return

    if not isinstance(shapes, list):
        fails.append("workflow_shape 必须是数组，当前=%r" % (shapes,))
        return
    bad_types = [x for x in shapes if not isinstance(x, str)]
    if bad_types:
        fails.append("workflow_shape 只能包含字符串，非法项=%r" % bad_types)
        return
    unknown = [x for x in shapes if x not in WORKFLOW_SHAPES]
    if unknown:
        fails.append("workflow_shape 含未知值 %r；允许：%s"
                     % (unknown, " / ".join(sorted(WORKFLOW_SHAPES))))
    dupes = sorted({x for x in shapes if shapes.count(x) > 1})
    if dupes:
        fails.append("workflow_shape 含重复值 %r" % dupes)

    need = SHAPE_REQUIRED.get(arche)
    if need and need not in shapes:
        fails.append("archetype=%s 必须声明 workflow_shape 含 %r" % (arche, need))


def _find_project_json(base_dir):
    """优先读 ArcReel 项目根里的 project.json；build/project.json 可能只是本地资产计划。"""
    name = os.path.basename(os.path.abspath(base_dir).rstrip("\\/"))
    arcreel_root = os.environ.get(
        "ARCREEL_PROJECTS_ROOT", os.path.join(os.path.expanduser("~"), "ArcReel", "deploy", "projects", "projects"))
    for p in (os.path.join(arcreel_root, name, "project.json"),
              os.path.join(base_dir, "project.json"),
              os.path.join(base_dir, "build", "project.json")):
        if os.path.isfile(p):
            return p
    return None


def check_project_json(base_dir, profile, fails, warns):
    """项目画像与 project.json 的一致性：只查 ArcReel 不管的两项。

    查：style 为空、grid_storyboard 未豁免。
    不查：content_mode / generation_mode / aspect_ratio / episodes —— 这些由
    ArcReel 的 project.json schema 与 get_workflow_plan 负责，本地不再抄一本账。

    这条专治「create_project 没写 style，一路跑到资产图才发现风格是空的」。
    """
    path = _find_project_json(base_dir)
    if not path:
        warns.append("找不到 project.json，跳过项目元数据一致性检查")
        return
    try:
        pj = _load(path)
    except Exception as exc:  # noqa: BLE001
        fails.append("project.json 读取失败：%s" % exc)
        return
    style = str(pj.get("style") or "").strip()
    if not style:
        fails.append("project.json.style 为空 —— create_project 不写 style，"
                     "必须事后 REST PATCH 补 style/style_template_id")
    pstyle = str(profile.get("style") or "").strip()
    if style and pstyle and style != pstyle:
        warns.append("project.json.style 与 profile.style 不一致；确认资产图用的是哪一版")
    if pj.get("grid_storyboard"):
        if not profile.get("grid_storyboard_allowed"):
            fails.append("project.json.grid_storyboard=true，但画像没写 "
                         "grid_storyboard_allowed: true（默认不开宫格）")
        if profile.get("grid_storyboard") is False:
            fails.append("project.json.grid_storyboard=true 与 profile.grid_storyboard=false 冲突")
    empty = [k for k in ("characters", "scenes", "props")
             if not (pj.get(k) or {})]
    if empty:
        warns.append("project.json 资产表为空：%s" % "、".join(empty))


def check(profile, stage, base_dir):
    fails, warns = [], []
    arche = profile.get("archetype")
    if arche not in ARCHETYPES:
        fails.append("archetype 必须是 %s 之一，当前=%r"
                     % (" / ".join(ARCHETYPES), arche))
        return fails, warns

    _check_production(profile, fails, warns)

    aspect = profile.get("aspect_ratio")
    if aspect not in ASPECTS:
        fails.append("aspect_ratio 必须是 %s 之一，当前=%r"
                     % (" / ".join(sorted(ASPECTS)), aspect))

    dur = profile.get("target_duration_seconds")
    if not isinstance(dur, int) or dur <= 0:
        fails.append("target_duration_seconds 必须是正整数（先问硬限制还是目标）")

    narr = profile.get("narration_delivery")
    if narr is not None and narr not in NARRATION:
        fails.append("narration_delivery 必须是 %s 之一，当前=%r"
                     % (" / ".join(sorted(NARRATION)), narr))
    if narr == "use_tts" and not profile.get("audio_backend"):
        warns.append("narration_delivery=use_tts 但没写 audio_backend —— "
                     "ArcReel 会报 422，项目级字段必须指定 TTS 模型")

    artifacts = profile.get("artifacts") or {}
    required = ARCHETYPES[arche]["required"]
    for key in required:
        if key not in artifacts:
            fails.append("原型 %s 缺少 artifacts.%s（不用的字段写 null，但必须出现）"
                         % (arche, key))
        elif artifacts[key] in (None, "", []):
            fails.append("原型 %s 的 artifacts.%s 为空 —— 该原型的必产不能空" % (arche, key))

    if stage == "pre-generate":
        for key in required:
            value = artifacts.get(key)
            if value in (None, "", []):
                continue
            if not _exists(base_dir, value):
                fails.append("artifacts.%s 指向的文件不存在：%s" % (key, value))

    return fails, warns


def main():
    ap = argparse.ArgumentParser(description="项目原型校验")
    ap.add_argument("--project", help="项目目录（默认读 build/project_profile.json）")
    ap.add_argument("--profile", help="直接指定 profile JSON")
    ap.add_argument("--stage", choices=("plan", "pre-generate"), default="plan")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.profile:
        profile_path = args.profile
        base_dir = os.path.dirname(os.path.abspath(profile_path))
        if os.path.basename(base_dir) == "build":
            base_dir = os.path.dirname(base_dir)
    elif args.project:
        base_dir = os.path.abspath(args.project)
        profile_path = os.path.join(base_dir, "build", "project_profile.json")
    else:
        raise SystemExit("❌ 必须给 --project 或 --profile")

    if not os.path.isfile(profile_path):
        raise SystemExit("❌ 找不到项目原型文件：%s\n"
                         "先按 references/project-archetypes.md 写 build/project_profile.json" % profile_path)

    profile = _load(profile_path)
    fails, warns = check(profile, args.stage, base_dir)
    check_project_json(base_dir, profile, fails, warns)

    if args.json:
        print(json.dumps({"profile": profile_path, "stage": args.stage,
                          "fails": fails, "warns": warns},
                         ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("项目原型校验｜%s｜stage=%s" % (profile_path, args.stage))
        print("=" * 64)
        print("原型:", profile.get("archetype"),
              "｜画像:", profile.get("production_profile") or "（未声明）",
              "｜shape:", ", ".join(profile.get("workflow_shape") or []) or "（未声明）",
              "｜画幅:", profile.get("aspect_ratio"),
              "｜目标时长:", profile.get("target_duration_seconds"))
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 64)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))

    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
