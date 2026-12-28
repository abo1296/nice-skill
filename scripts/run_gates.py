#!/usr/bin/env python
"""按阶段串行跑 nice-skill 硬闸门，遇 FAIL 停，并输出「闸门 × 状态」体检表。

定位（v3.6.109 起）：
  - 本工具只做「体检」，**不代表流程顺序**。项目做到哪一步、下一步做什么，
    以 ArcReel `get_workflow_plan` 为唯一权威（用 scripts/workflow_status.py 只读查看）。
  - stage（plan/compile/generate/deliver）只是把检查分组，方便分批跑，
    不是让你照着它推进度。
  - 音色绑定/音频版本以 ArcReel speech composition / audio versions 为准，本工具不另记一本账。

设计目标（v3.6.69）：
  1. 不用再手记二十多道命令；
  2. 缺输入不再靠人记——B 模式直接 FAIL，A 模式明确列为「跳过」；
  3. 一次运行直接产出 build/gate_report.md 体检表。

用法：
  # 默认 B 全闸门：缺任何输入都算 FAIL
  python scripts/run_gates.py --project <WORK_ROOT>\\reborn-revenge-v4 --stage all

  # 按阶段跑
  python scripts/run_gates.py --project <工作目录> --stage plan
  python scripts/run_gates.py --project <工作目录> --stage compile
  python scripts/run_gates.py --project <工作目录> --stage generate
  python scripts/run_gates.py --project <工作目录> --stage deliver

  # 明确降级 A：缺输入只记「跳过」，不 FAIL（报告里会列清楚跳了哪些）
  python scripts/run_gates.py --project <工作目录> --stage all --mode A

  # 看清单 / 出报告
  python scripts/run_gates.py --list
  python scripts/run_gates.py --project <工作目录> --emit-md build/gate_report.md

约定：
  - --project 指「工作目录」（含 build/ 的那个），不是 ArcReel 的 deploy 目录；
  - project.json / versions.json 若工作目录没有，会去
    ARCREEL_PROJECTS_ROOT（默认 <WORK_ROOT>\\ArcReel\\deploy\\projects\\projects）/<同名项目>/ 找；
  - 所有路径都可用同名参数覆盖（--story / --prompts / --script-plan ...）。
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ARCREEL_ROOT = os.environ.get(
    "ARCREEL_PROJECTS_ROOT", os.path.join(os.path.expanduser("~"), "ArcReel", "deploy", "projects", "projects"))
MAX_TAIL = 1600


def log(msg: str) -> None:
    print(msg, flush=True)


def first_file(*paths):
    for p in paths:
        if p and os.path.isfile(p) and os.path.getsize(p) > 2:
            return p
    return None


def first_name(folder, names):
    for n in names:
        p = os.path.join(folder, n)
        if os.path.isfile(p) and os.path.getsize(p) > 2:
            return p
    return None


def find_production(root: str):
    """找工作目录里的导演生产稿：优先 *生产稿*.md，其次 *production*.md。"""
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return None
    for key in ("生产稿", "production"):
        for n in names:
            if n.lower().endswith(".md") and key.lower() in n.lower():
                return os.path.join(root, n)
    return None


def find_source(root: str):
    """找原始剧本：原文*/source*/剧本*，排除生产稿。"""
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return None
    for key in ("原文", "source", "剧本"):
        for n in names:
            low = n.lower()
            if not low.endswith((".md", ".txt")):
                continue
            if "生产稿" in n or "production" in low:
                continue
            if key in low:
                return os.path.join(root, n)
    return None


def find_video(root: str):
    """找最新成片：output/ 或 renders/ 下的 mp4。"""
    cands = []
    for d in ("output", "renders"):
        base = os.path.join(root, d)
        if not os.path.isdir(base):
            continue
        for dirpath, _dirs, files in os.walk(base):
            for f in files:
                if f.lower().endswith(".mp4"):
                    cands.append(os.path.join(dirpath, f))
    return max(cands, key=os.path.getmtime) if cands else None


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:  # noqa: BLE001
        return None


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def file_sig(path):
    """小文件算内容 hash，大文件只算 size+mtime，避免每次读整条视频。"""
    st = os.stat(path)
    h = hashlib.sha256(("%d|%d" % (st.st_size, st.st_mtime_ns)).encode())
    if st.st_size <= 10 * 1024 * 1024:
        h.update(file_sha256(path).encode())
    return h.hexdigest()


def gate_fingerprint(gate, cmd, ctx=None):
    h = hashlib.sha256()
    h.update(("%s|%s" % (gate["key"], gate.get("script", ""))).encode())
    script = os.path.join(HERE, gate.get("script", ""))
    if os.path.isfile(script):
        h.update(file_sig(script).encode())
    for arg in cmd:
        if os.path.isdir(arg):
            # 目录参数（项目根 / build / TTS 目录）：把里面的文件签名也算进来
            try:
                names = sorted(os.listdir(arg))[:500]
            except OSError:
                names = []
            for name in names:
                p = os.path.join(arg, name)
                if os.path.isfile(p):
                    h.update(("D|%s|%s" % (p, file_sig(p))).encode())
        elif os.path.isfile(arg):
            h.update(("F|%s|%s" % (arg, file_sig(arg))).encode())
        else:
            h.update(("A|%s" % arg).encode())
    if ctx is not None and gate.get("implicit"):
        for p in gate["implicit"](ctx):
            if p and os.path.isfile(p):
                h.update(("I|%s|%s" % (p, file_sig(p))).encode())
    return h.hexdigest()[:32]


def cost_text(ctx):
    if not ctx.script_plan:
        return ""
    cmd = [sys.executable, os.path.join(HERE, "estimate_cost.py"),
           "--script-plan", ctx.script_plan]
    p = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return ((p.stdout or "") + (p.stderr or ""))[-3000:]


class Ctx:
    def __init__(self, args):
        self.args = args
        self.root = os.path.abspath(args.project)
        build = os.path.join(self.root, "build")
        self.build = build if os.path.isdir(build) else self.root
        self.name = os.path.basename(self.root.rstrip("\\/"))
        self.arcreel_root = (args.project_root or args.arcreel_root
                             or os.environ.get("ARCREEL_PROJECTS_ROOT",
                                               DEFAULT_ARCREEL_ROOT))
        self.assets_root = args.assets_root
        self.arcreel_dir = os.path.join(self.arcreel_root, self.name)
        if not os.path.isdir(self.arcreel_dir):
            self.arcreel_dir = None

        def pick(explicit, *defaults):
            return explicit or first_file(*defaults)

        self.profile = pick(
            args.profile, os.path.join(self.build, "project_profile.json")
        )
        self.story = pick(args.story, os.path.join(self.build, "story_package.json"))
        self.director = pick(
            args.director, os.path.join(self.build, "director_plan.json")
        )
        self.scene_ledger = pick(
            args.scene_ledger,
            os.path.join(self.build, "scene_ledger.json"),
            os.path.join(self.build, "scene_ledger_story.json"),
        )
        self.ledger = pick(
            args.ledger,
            os.path.join(self.build, "shot_ledger.json"),
            os.path.join(self.build, "shot_ledger_story.json"),
        )
        self.intents = pick(args.intents, os.path.join(self.build, "shot_intents.json"))
        self.prompts = pick(args.prompts, os.path.join(self.build, "prompts.json"))
        self.script_plan = pick(
            args.script_plan, os.path.join(self.build, "script_plan.json")
        )
        self.production = pick(args.production, find_production(self.root))
        self.source = pick(args.source, find_source(self.root))
        self.video = pick(args.video, find_video(self.root))
        self.cut_map = pick(args.cut_map, os.path.join(self.build, "cut_map.json"))

        self.project_json = pick(
            args.project_json,
            os.path.join(self.root, "project.json"),
            os.path.join(self.build, "project.json"),
            os.path.join(self.arcreel_dir, "project.json") if self.arcreel_dir else None,
        )
        self.project_json_dir = (
            os.path.dirname(self.project_json) if self.project_json else self.root
        )
        self.versions = pick(
            args.versions,
            os.path.join(self.root, "versions", "versions.json"),
            os.path.join(self.arcreel_dir, "versions", "versions.json")
            if self.arcreel_dir
            else None,
            os.path.join(self.build, "versions.json"),
        )
        self.tts_dir = args.tts_dir

    def need(self, **pairs):
        """返回 {label: path}，只保留 None 的项。"""
        return {k: v for k, v in pairs.items() if not v}


# --------------------------------------------------------------------------- #
# 闸门清单：每条 = 一个可执行脚本 + 它需要的输入
# --------------------------------------------------------------------------- #

# 失败归因：只说「大概率该改哪一层」，不替代看 FAIL 详情。
# 定位：本工具只是「体检」，不是流程顺序。顺序以 ArcReel get_workflow_plan 为准
# （scripts/workflow_status.py 只读打印）。stage 分组只用于分批跑检查。
# 原则：上游内容错 ≠ 重生成；生成随机问题才先重跑；拿不准留空。
FIX_HINTS = {
    # ---------------- plan：上游内容 ----------------
    "project_profile": "改 `project_profile.json` 的画像字段，或回到建项目时的必设项；重生成解决不了",
    "reference_units": "改 `script_plan` 的 `video_units` / `dialogue` / 参考图清单；先别提交生成",
    "story": "改故事包（故事引擎 §）；上游不改，导演层只会继续错",
    "rhythm_plan": "先写 build/rhythm_plan.json（密度/类型配比/短句），再写台词；不要靠加时长凑",
    "pacing_profile": "补 build/scene_ledger.json 的 pacing_profiles（mode 必填；枚举见 rhythm-plan.md §四-B），或从 project_profile 去掉 pacing_profile_required",
    "director_plan": "改导演规划账本（场次/台词/情绪/过渡）",
    "shot_plan": "改镜头账本（镜数/时长/密度）；镜头数由内容算，不要手改硬凑",
    "shot_intent": "改逐镜意图（戏剧问题/机位理由/变化/感受）",
    "continuity": "改镜头衔接设计（轴线/视线/走位/道具手位）；不是重生成",
    "performance_beats": "改生产稿的「镜头内部时间线」节拍，不是重生成",
    # ---------------- compile：生产稿 / 编译输入 ----------------
    "pipeline_counts": "哪一层少镜就从那一层补；镜头数以 rhythm_plan 为唯一真相源，不要手改数字",
    "production_draft": "先写 `*导演生产稿.md`（总账/锚/走表/逐镜 exec）；不许拿 script_plan 直接生成提示词",
    "prompt_provenance": "提示词必须由 `compile_prompts.py` 从生产稿编译；手写 prompts.json 一律拒收",
    "prompt_subject": "改生产稿的 action/subject，让 speaker 镜先写说话人、reaction 镜先写反应人；同场景相邻提示词不许逐字相同",
    "storyboard_design": "改提示词：scene 改英文 ai_prompt_en、画面出现谁就挂谁、写视线/轴线、删掉文字诱导词；不要靠重生成",
    "fl2va_action": "把 video_prompt.action 改成英文 action_en；中文动作会被本地 H3 念出来",
    "cut_design": "改生产稿每镜的「画面意图 / 剪辑动机」：写这一镜独有的切点依据（动作高点/视线/表情/道具/声音），别用模板句",
    "shot_rhythm": "按成片时长改镜头账本：台词 10 字至少 3 秒；太慢就砍时长或拆句，fast 单镜别超 4.5s；unit 模式先拆镜",
    "templates": "改生产稿模板 A/B/E/G 的缺项，再重编译",
    "recipe_usage": "改生产稿的 `recipe：` / `recipe_vars` / `recipe_none_reason`",
    "constraints": "改生产稿约束块或编译后的 prompts，让声明短语真正进画面",
    "artifacts": "改 `script_plan` / `prompts` 的编译输入并重编译；不要直接手改产物",
    "identity_locks": "改提示词里的参考锚与服装锁面，再重编译",
    "visual_variety": "改提示词的景别/运镜分布，再重编译",
    # ---------------- generate：资产 / 生成输入 ----------------
    "asset_cards": "改 `project.json` 的资产 `description`（写足六/五/四维）；先停容器再写",
    "asset_review": "人工逐张看图签收；证件道具补归属角色 +「不出现可辨认人脸」+ 负向词",
    "asset_layout": "场景/道具资产图换成单视图；角色多视图可保留；误报用 --waive 写理由",
    "reference_budget": "减到每镜 ≤5 张参考图（改提示词/资产绑定），不要绕过闸门",
    "pre_storyboard": "补空 `scene` / 补缺镜 / 减参考图，再生成分镜",
    "video_risks": "改提示词写法：去文字道具、去台词记号、拆长 action、补文字负向约束",
    "production_profile": "让画像与产物自洽（改画像或改提示词/时长/参考图），不要只改一侧",
    "pixel_asset": "重生成不合格的资产图；不要靠事后修图掩盖",
    "pixel_storyboard": "重生成不合格的分镜图",
    # ---------------- deliver：交付 / 成片 ----------------
    "audio_timing": "调 TTS 时长 / 台词长度 / 镜头时长；不是重生成画面",
    "asset_names": "改场景名/台词：场景名别含角色名；reference_video 的 <d> 台词里别放资产名",
    "reference_fidelity": "改 `script_plan` 台词对齐源文；不是重生成",
    "reference_cut": "改台词容量或 unit 时长；盲目重生成不会变",
    "fidelity": "改 `script_plan` 对齐源文（逐字台词/说话人/场次）",
    "episode_cut": "先改计划版（顺序/信息断供/钩子），再考虑重剪；重生成不是首选",
    "episode_cut_media": "对照成片改剪辑或回到计划版；不要只做文档追认",
    "letterbox_storyboard": "重出黑边分镜；先查参考图编号与多图叠加，不靠后期拉伸",
    "letterbox_video": "先修首帧/提示词再重生当前视频；暗部纹理误报需人工 waived",
    "video_subtitles": "先改生成写法（纯散文对白、去 `<d>`/花括号、补负向词）再重生成；禁止擦除代替",
    "reference_opening": "先重生成这一镜；若反复出现，改提示词禁止九宫格/资产 sheet 进画面",
    "reference_dialogue": "先查音轨和生成写法（纯散文对白）；系统性缺声改写法，不要盲目重跑",
    "character_count": "补身份护栏 + 服装锚点后重生成；不要靠后期抠像",
    "pixel_video": "重生成或切到干净版本；逐镜处理",
    "loudness": "用 `loudness.py` 归一化，不是重生成",
}


def _design_args(project_dir):
    """项目内有镜头表就带上，用来核对正文是否与它分叉。"""
    path = os.path.join(project_dir, "build", "shot_design_v2.json")
    return ["--design", path] if os.path.isfile(path) else []


def _profile_field(path, key, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh).get(key, default)
    except Exception:  # noqa: BLE001
        return default


def _speech_rate(ctx, flag="--rate"):
    """项目声明的语速（字/秒）；fast/H3 默认 6.5，未声明则沿用审计默认值。"""
    value = _profile_field(ctx.profile, "speech_rate")
    try:
        return [flag, str(float(value))] if value is not None else []
    except (TypeError, ValueError):
        return []


def _speech_buffer(ctx):
    value = _profile_field(ctx.profile, "speech_buffer")
    try:
        return ["--perf-buffer", str(float(value))] if value is not None else []
    except (TypeError, ValueError):
        return []


def _generation_total(path):
    data = load_json(path) if path else None
    shots = (data or {}).get("shots") or []
    if not shots:
        return None
    return sum(float(s.get("generation_duration_seconds",
                             s.get("duration_seconds")) or 0) for s in shots)


def gates():
    items = [
        # ---------------- plan ----------------
        dict(key="project_profile", stage="plan", script="check_project_profile.py",
             note="项目画像 / 生产画像",
             needs=lambda c: c.need(profile=c.profile),
             implicit=lambda c: [c.profile],
             cmd=lambda c: ["--project", c.root, "--stage", "plan"]),
        dict(key="reference_units", stage="plan", script="audit_reference_units.py",
             note="reference_video 单元预检（混台词/说话人/参考图）",
             only_gen_mode="reference_video",
             cmd=lambda c: ["--project", c.root, "--json"]),
        dict(key="story", stage="plan", script="audit_story.py",
             note="故事引擎",
             needs=lambda c: c.need(story=c.story),
             cmd=lambda c: ["--story", c.story]),
        dict(key="rhythm_plan", stage="plan", script="audit_rhythm_plan.py",
             note="节奏配方（密度 / 类型配比 / 短句）",
             needs=lambda c: c.need(rhythm=os.path.join(c.build, "rhythm_plan.json")),
             cmd=lambda c: ["--rhythm", os.path.join(c.build, "rhythm_plan.json"),
                            "--preset",
                            _profile_field(c.profile, "rhythm_preset", "fast") or "fast"]
             + (["--target", str(_profile_field(c.profile, "target_duration_seconds"))]
                if _profile_field(c.profile, "target_duration_seconds") is not None else [])),
        dict(key="pacing_profile", stage="plan", script="audit_pacing_profile.py",
             note="场次节奏合同（可选；声明了严查，缺声明仅 WARN）",
             needs=lambda c: c.need(scene_ledger=c.scene_ledger),
             cmd=lambda c: ["--ledger", c.scene_ledger, "--json"]
             + (["--require"] if _profile_field(c.profile, "pacing_profile_required", False) else [])),
        dict(key="director_plan", stage="plan", script="audit_director_plan.py",
             note="导演规划",
             needs=lambda c: c.need(director=c.director, scene_ledger=c.scene_ledger),
             cmd=lambda c: ["--plan", c.director, "--scene-ledger", c.scene_ledger]),
        dict(key="shot_plan", stage="plan", script="audit_shot_plan.py",
             note="镜头账本",
             needs=lambda c: c.need(ledger=c.ledger, story=c.story),
             cmd=lambda c: ["--ledger", c.ledger, "--story", c.story]
             + (["--intents", c.intents] if c.intents else [])
             + (["--production", c.production] if c.production else [])),
        dict(key="shot_intent", stage="plan", script="audit_shot_intent.py",
             note="逐镜四问 / 参考强度",
             needs=lambda c: c.need(intents=c.intents, story=c.story),
             cmd=lambda c: ["--intents", c.intents, "--story", c.story,
                            "--strict-reference"]
             + (["--shot-ledger", c.ledger]
                if getattr(c, "ledger", None) else [])
             + (["--prompts", c.prompts] if c.prompts else [])),
        dict(key="continuity", stage="plan", script="audit_continuity.py",
             note="相邻镜衔接",
             needs=lambda c: c.need(intents=c.intents),
             cmd=lambda c: ["--intents", c.intents]),
        dict(key="performance_beats", stage="plan", script="audit_performance_beats.py",
             note="表演节拍",
             needs=lambda c: c.need(production=c.production),
             cmd=lambda c: ["--production", c.production]),

        # ---------------- compile ----------------
        dict(key="pipeline_counts", stage="compile", script="audit_pipeline_counts.py",
             note="跨层数量对账（配方→场次→镜头→意图→脚本→提示词）",
             needs=lambda c: c.need(rhythm=os.path.join(c.build, "rhythm_plan.json")),
             cmd=lambda c: ["--rhythm", os.path.join(c.build, "rhythm_plan.json"),
                            "--scene-ledger", c.scene_ledger or "",
                            "--shot-ledger", c.ledger or "",
                            "--intents", c.intents or "",
                            "--script-plan", c.script_plan or "",
                            "--prompts", c.prompts or ""]
             + (["--allow-missing"] if c.args.mode == "A" else [])),
        dict(key="production_draft", stage="compile", script="check_production_draft.py",
             note="导演生产稿存在性与结构",
             needs=lambda c: c.need(production=c.production),
             cmd=lambda c: ["--production", c.production]
             + (["--shot-ledger", c.ledger] if c.ledger else [])),
        dict(key="prompt_provenance", stage="compile", script="audit_prompt_provenance.py",
             note="提示词来源指纹（必须由生产稿编译，手写拒收）",
             needs=lambda c: c.need(prompts=c.prompts, production=c.production,
                                    ledger=c.ledger),
             cmd=lambda c: ["--prompts", c.prompts, "--production", c.production,
                            "--shot-ledger", c.ledger]),
        dict(key="prompt_subject", stage="compile", script="audit_prompt_subject.py",
             note="提示词主体绑定（说话人/反应人/空镜 + 同场景去重 + 文字抑制）",
             needs=lambda c: c.need(prompts=c.prompts, production=c.production,
                                    ledger=c.ledger),
             cmd=lambda c: ["--prompts", c.prompts, "--production", c.production,
                            "--shot-ledger", c.ledger]),
        dict(key="templates", stage="compile", script="check_templates.py",
             note="模板 A/B/E/G",
             needs=lambda c: c.need(production=c.production),
             cmd=lambda c: [c.production]),
        dict(key="recipe_usage", stage="compile", script="audit_recipe_usage.py",
             note="配方使用",
             needs=lambda c: c.need(production=c.production),
             cmd=lambda c: [c.production, "--project", c.project_json_dir]),
        dict(key="asset_names", stage="compile", script="audit_asset_names.py",
             note="资产名撞名（场景名含角色名 / 台词含资产名）",
             needs=lambda c: c.need(project_json=c.project_json,
                                    script_plan=c.script_plan),
             cmd=lambda c: ["--project-json", c.project_json,
                            "--script-plan", c.script_plan]),
        dict(key="constraints", stage="compile", script="audit_constraints.py",
             note="约束块",
             needs=lambda c: c.need(production=c.production, prompts=c.prompts),
             cmd=lambda c: ["--production", c.production, "--prompts", c.prompts]),
        dict(key="artifacts", stage="compile", script="audit_artifacts.py",
             note="编译产物",
             needs=lambda c: c.need(script_plan=c.script_plan, prompts=c.prompts,
                                    versions=c.versions),
             cmd=lambda c: ["--script-plan", c.script_plan, "--prompts", c.prompts,
                            "--versions", c.versions]
             + (["--shot-ledger", c.ledger] if c.ledger else [])
             + _speech_rate(c, "--speech-rate") + _speech_buffer(c)
             + (["--target", "%g" % (_generation_total(c.ledger)
                                    or _profile_field(c.profile, "target_duration_seconds"))]
                if (_generation_total(c.ledger)
                    or _profile_field(c.profile, "target_duration_seconds")) is not None else [])
             + (["--aspect", str(_profile_field(c.profile, "aspect_ratio"))]
                if _profile_field(c.profile, "aspect_ratio") else [])),
        dict(key="identity_locks", stage="compile", script="audit_identity_locks.py",
             note="角色一致性",
             needs=lambda c: c.need(project_json=c.project_json,
                                    script_plan=c.script_plan, prompts=c.prompts),
             cmd=lambda c: ["--project-json", c.project_json,
                            "--script-plan", c.script_plan, "--prompts", c.prompts]),
        dict(key="h3_prompt", stage="compile", script="audit_h3_prompt.py",
             note="H3 提示词契约（镜头时间码 / CAST speaker / 逐句说话人 / 渲染后文本）",
             only_gen_mode="reference_video",
             needs=lambda c: c.need(project_json=c.project_json),
             cmd=lambda c: ["--project", c.arcreel_dir or c.project_json_dir, "--rendered"]
             + _design_args(c.arcreel_dir or c.project_json_dir)),
        dict(key="storyboard_design", stage="compile",
             script="audit_storyboard_design.py",
             note="分镜设计（参考图绑定 / 视线轴线 / 文字诱导）",
             only_gen_mode="storyboard",
             needs=lambda c: c.need(prompts=c.prompts,
                                    script_plan=c.script_plan,
                                    project_json=c.project_json),
             cmd=lambda c: ["--prompts", c.prompts,
                            "--script-plan", c.script_plan,
                            "--project-json", c.project_json]),
        dict(key="fl2va_action", stage="compile", script="audit_fl2va_action.py",
             note="FL2VA 分镜动作（英文 / 无内嵌 Avoid）",
             only_gen_mode="storyboard",
             needs=lambda c: c.need(prompts=c.prompts),
             cmd=lambda c: ["--prompts", c.prompts]),
        dict(key="cut_design", stage="compile", script="audit_cut_design.py",
             note="切点设计（画面意图/剪辑动机不复读，同场切点有依据）",
             only_gen_mode="storyboard",
             needs=lambda c: c.need(production=c.production),
             cmd=lambda c: [c.production]),
        dict(key="shot_rhythm", stage="compile", script="audit_shot_rhythm.py",
             note="镜头节奏（切镜密度 / 单镜时长 / 台词密度 / 反应插入镜）",
             needs=lambda c: c.need(project_json=c.project_json),
             cmd=lambda c: ["--project", c.project_json_dir]
             + (["--shot-ledger", c.ledger] if c.ledger else [])),
        dict(key="visual_variety", stage="compile", script="audit_visual_variety.py",
             note="视觉多样性",
             needs=lambda c: c.need(prompts=c.prompts, script_plan=c.script_plan),
             cmd=lambda c: ["--prompts", c.prompts, "--script-plan", c.script_plan]),

        # ---------------- generate ----------------
        dict(key="asset_cards", stage="generate", script="audit_asset_cards.py",
             note="资产卡六/五/四维",
             needs=lambda c: c.need(project_json=c.project_json),
             cmd=lambda c: ["--project", c.project_json_dir]),
        dict(key="asset_review", stage="generate", script="audit_asset_review.py",
             note="资产签收 + 证件道具无脸契约", b_only=True, init_signoff=True,
             no_cache=True,  # 签收表/图片变化必须每次重查，不能吃缓存
             needs=lambda c: c.need(project_json=c.project_json),
             cmd=lambda c: ["--project", c.project_json_dir, "--emit-review",
                            os.path.join(c.build, "asset_review.md")]
             + (["--assets-root", c.assets_root] if c.assets_root else [])),
        dict(key="asset_layout", stage="generate", script="audit_asset_layout.py",
             note="资产图布局（场景/道具不能是多格拼图）",
             needs=lambda c: c.need(project_json=c.project_json),
             cmd=lambda c: ["--project", c.project_json_dir]
             + (["--assets-root", c.assets_root] if c.assets_root else [])),
        dict(key="reference_budget", stage="generate", script="audit_reference_budget.py",
             note="每镜参考图 ≤ 5（按 reference_plan）",
             needs=lambda c: c.need(prompts=c.prompts, intents=c.intents),
             cmd=lambda c: ["--prompts", c.prompts, "--intents", c.intents,
                            "--max-refs", "5"]),
        dict(key="pre_storyboard", stage="generate", script="pre_storyboard_gate.py",
             note="空 scene / 缺镜 / 参考图",
             needs=lambda c: c.need(prompts=c.prompts, script_plan=c.script_plan,
                                    intents=c.intents),
             cmd=lambda c: ["--prompts", c.prompts, "--script-plan", c.script_plan,
                            "--intents", c.intents, "--max-refs", "5"]),
        dict(key="letterbox_storyboard", stage="generate", script="check_letterbox.py",
             note="当前分镜图黑边（>8% 拒收）",
             needs=lambda c: c.need(versions=c.versions),
             cmd=lambda c: [arg for path in current_media_files(c, "storyboards")
                            for arg in ("--file", path)]),
        dict(key="video_risks", stage="generate", script="check_video_risks.py",
             note="文字烧录风险预检",
             needs=lambda c: c.need(prompts=c.prompts, script_plan=c.script_plan),
             cmd=lambda c: ["--prompts", c.prompts, "--script-plan", c.script_plan,
                            "--out", os.path.join(c.build, "video_risk_report.json")]),
        dict(key="production_profile", stage="generate",
             script="audit_production_profile.py",
             note="生产画像与产物自洽",
             needs=lambda c: c.need(ledger=c.ledger, prompts=c.prompts,
                                    script_plan=c.script_plan),
             implicit=lambda c: [c.project_json],
             cmd=lambda c: ["--project", c.root, "--shot-ledger", c.ledger,
                            "--prompts", c.prompts,
                            "--script-plan", c.script_plan]
             + (["--versions", c.versions] if c.versions else [])),
        dict(key="pixel_asset", stage="generate", manual=True, pixel_stage="asset",
             note="资产像素验收：audit_pixel_acceptance.py --stage asset（人工逐条 pass/fail/waived）"),
        dict(key="pixel_storyboard", stage="generate", manual=True,
             pixel_stage="storyboard",
             note="分镜像素验收：audit_pixel_acceptance.py --stage storyboard（人工逐条）"),

        # ---------------- deliver ----------------
        dict(key="audio_timing", stage="deliver", script="audit_audio_timing.py",
             note="声音时间轴",
             needs=lambda c: c.need(script_plan=c.script_plan, ledger=c.ledger),
             cmd=lambda c: ["--script-plan", c.script_plan, "--ledger", c.ledger]
             + (["--tts-dir", c.tts_dir] if c.tts_dir else [])),
        dict(key="reference_fidelity", stage="deliver", script="audit_reference_fidelity.py",
             note="reference_video 台词忠实", only_gen_mode="reference_video",
             cmd=lambda c: ["--project", c.root, "--json"]),
        dict(key="reference_cut", stage="deliver", script="audit_reference_cut.py",
             note="reference_video 时长/台词容量", only_gen_mode="reference_video",
             cmd=lambda c: ["--project", c.root, "--json"]),
        dict(key="fidelity", stage="compile", script="audit_fidelity.py",
             note="忠实剧本",
             needs=lambda c: c.need(source=c.source, script_plan=c.script_plan),
             cmd=lambda c: ["--source", c.source, "--script-plan", c.script_plan]),
        dict(key="episode_cut", stage="compile", script="audit_episode_cut.py",
             note="成片结构预检（生成前计划版 + 剪辑计划）",
             needs=lambda c: c.need(script_plan=c.script_plan, story=c.story,
                                    ledger=c.ledger, cut_map=c.cut_map),
             cmd=lambda c: ["--script-plan", c.script_plan, "--story", c.story,
                            "--ledger", c.ledger, "--cut-map", c.cut_map]
             + _speech_rate(c)),
        dict(key="episode_cut_media", stage="deliver", script="audit_episode_cut.py",
             note="成片级审片（剪辑后实拍复核）",
             needs=lambda c: c.need(script_plan=c.script_plan, story=c.story,
                                    ledger=c.ledger, video=c.video, cut_map=c.cut_map),
             cmd=lambda c: ["--script-plan", c.script_plan, "--story", c.story,
                            "--ledger", c.ledger, "--video", c.video,
                            "--cut-map", c.cut_map] + _speech_rate(c)),
        dict(key="letterbox_video", stage="deliver", script="check_letterbox.py",
             note="当前视频黑边（>8% 拒收）",
             needs=lambda c: c.need(versions=c.versions),
             cmd=lambda c: [arg for path in current_media_files(c, "videos")
                            for arg in ("--file", path)]),
        dict(key="video_subtitles", stage="deliver", script="audit_video_subtitles.py",
             note="画面字幕硬闸门",
             cmd=lambda c: ["--project", c.root, "--json"]),
        dict(key="reference_opening", stage="deliver", script="audit_reference_opening.py",
             note="reference_video 开头参考图闪帧", only_gen_mode="reference_video",
             cmd=lambda c: ["--project", c.root, "--json"]),
        dict(key="character_count", stage="deliver", script="audit_character_count.py",
             note="画面人数（复制人；侧脸需人工复核联络表）",
             needs=lambda c: c.need(project_json=c.project_json),
             cmd=lambda c: ["--project", c.project_json_dir]),
        dict(key="reference_dialogue", stage="deliver", script="audit_reference_dialogue.py",
             note="reference_video 原生对白保留（Whisper 转写核对）", only_gen_mode="reference_video",
             cmd=lambda c: ["--project", c.root, "--json"]),
        dict(key="pixel_video", stage="deliver", manual=True, pixel_stage="video",
             note="视频像素验收：audit_pixel_acceptance.py --stage video（高风险镜加 --scan-fps 2）"),
        dict(key="loudness", stage="deliver", manual=True,
             note="成片响度/黑帧目检（render_final_cut 不做响度归一）"),
    ]
    for g in items:
        g.setdefault("fix", FIX_HINTS.get(g["key"], ""))
    return items


STAGES = ("plan", "compile", "generate", "deliver")

# reference_video 分支不适用的 storyboard 专用闸门；run_gates 会标 N/A 而不是缺输入 FAIL。
REF_VIDEO_NA = {
    "rhythm_plan", "pacing_profile", "pipeline_counts", "story", "director_plan", "shot_plan",
    "shot_intent", "continuity", "performance_beats", "templates", "recipe_usage",
    "constraints", "artifacts", "identity_locks", "visual_variety", "pre_storyboard",
    "pixel_storyboard", "audio_timing", "fidelity", "episode_cut", "episode_cut_media",
    "letterbox_storyboard", "production_draft", "prompt_provenance", "prompt_subject",
    # 这三道读的是分镜流水线的 prompts.json / script_plan / shot_ledger；
    # reference_video 没有这些产物，等价检查分别在 reference_units（参考图/说话人）
    # 与 h3_prompt（烧字风险）里。别让 B 模式在这里报“缺输入”。
    "reference_budget", "video_risks", "production_profile",
}


def run_one(gate, ctx, check_reviews=False, cache=None, use_cache=False,
            cache_ttl_days=30.0):
    if gate.get("manual"):
        stage = gate.get("pixel_stage")
        if check_reviews and stage:
            out_dir = os.path.join(ctx.build, "pixel_review")
            review = os.path.join(out_dir, "pixel_review_%s.json" % stage)
            if not os.path.isfile(review):
                return dict(status="missing_review",
                            message="缺 review：%s" % review, tail="")
            cmd = [sys.executable, os.path.join(HERE, "audit_pixel_acceptance.py"),
                   "--project", ctx.name, "--project-root", ctx.arcreel_root,
                   "--stage", stage, "--out-dir", out_dir]
            p = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            out = (p.stdout or "") + (p.stderr or "")
            return dict(status="pass" if p.returncode == 0 else "fail",
                        exit_code=p.returncode,
                        message="review 已校验" if p.returncode == 0 else "review 未通过",
                        tail=out[-MAX_TAIL:])
        return dict(status="manual", message=gate.get("note", ""), tail="")
    needs = gate.get("needs")
    missing = needs(ctx) if needs else []
    if missing:
        return dict(status="missing", missing=missing, message="", tail="")
    if gate.get("init_signoff"):
        candidates = [os.path.join(ctx.build, "asset_signoff.json"),
                      os.path.join(ctx.project_json_dir, "asset_signoff.json")]
        if not any(os.path.isfile(p) for p in candidates):
            subprocess.run(
                [sys.executable, os.path.join(HERE, "audit_asset_review.py"),
                 "--project", ctx.project_json_dir, "--init-signoff"],
                cwd=HERE, capture_output=True, text=True,
                encoding="utf-8", errors="replace")
    cmd = [sys.executable, os.path.join(HERE, gate["script"])] + gate["cmd"](ctx)
    fp = gate_fingerprint(gate, cmd, ctx)
    cacheable = use_cache and cache is not None and not gate.get("no_cache")
    if cacheable:
        hit = cache.get(gate["key"]) or {}
        cached_at = float(hit.get("cached_at") or 0)
        fresh = (cache_ttl_days <= 0
                 or (cached_at and (time.time() - cached_at) <= cache_ttl_days * 86400))
        if hit.get("fp") == fp and hit.get("status") == "pass" and fresh:
            return dict(status="pass", message="缓存命中", tail="", cached=True)
    p = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    out = (p.stdout or "") + (p.stderr or "")
    status = "pass" if p.returncode == 0 else "fail"
    if status == "pass" and cacheable:
        cache[gate["key"]] = {"fp": fp, "status": "pass",
                              "cached_at": time.time()}
    return dict(status=status, exit_code=p.returncode, message="",
                tail=out[-MAX_TAIL:])


def fmt_skip(missing):
    return "缺输入: " + ", ".join(sorted(missing))


def current_media_files(ctx, kind):
    """当前版本的分镜图/视频路径；只检查 actual current，不扫历史废片。"""
    data = load_json(ctx.versions) if ctx.versions else None
    if not isinstance(data, dict):
        return []
    base = os.path.dirname(os.path.dirname(os.path.abspath(ctx.versions)))
    paths = []
    for item in (data.get(kind) or {}).values():
        versions = item.get("versions") or []
        current = item.get("current_version")
        ver = next((v for v in versions if v.get("version") == current),
                   versions[-1] if versions else None)
        rel = (ver or {}).get("file") or ""
        path = os.path.join(base, rel) if rel else ""
        if path and os.path.isfile(path):
            paths.append(path)
    return sorted(paths)


def media_status(ctx):
    """从 versions.json 出「镜头 × 状态」：每镜分镜图/视频有没有成片。"""
    data = load_json(ctx.versions) if ctx.versions else None
    if not isinstance(data, dict):
        return []
    base = os.path.dirname(os.path.dirname(os.path.abspath(ctx.versions)))
    boards = data.get("storyboards") or {}
    videos = data.get("videos") or {}
    rows = []
    for unit in sorted(set(boards) | set(videos)):
        cells = []
        for table in (boards, videos):
            item = table.get(unit) or {}
            versions = item.get("versions") or []
            cur = item.get("current_version")
            ver = next((v for v in versions if v.get("version") == cur),
                       versions[-1] if versions else None)
            if not ver:
                cells.append("—")
                continue
            rel = ver.get("file") or ""
            ok = bool(rel) and os.path.isfile(os.path.join(base, rel))
            cells.append("v%s %s" % (ver.get("version", cur or "?"),
                                     "✅" if ok else "❌"))
        rows.append([unit] + cells)
    return rows


def main():
    ap = argparse.ArgumentParser(description="按阶段串行跑 nice-skill 硬闸门")
    ap.add_argument("--project", help="工作目录（含 build/）")
    ap.add_argument("--stage", choices=STAGES + ("all",), default="all")
    ap.add_argument("--mode", choices=("B", "A"), default="B",
                    help="B=全闸门，缺输入算 FAIL；A=明确降级，缺输入记跳过")
    ap.add_argument("--arcreel-root", default=None,
                    help="ArcReel 项目根，用于找 project.json / versions.json")
    ap.add_argument("--project-root", default=None,
                    help="同 --arcreel-root（--check-reviews 也用它）")
    ap.add_argument("--assets-root", default=None,
                    help="资产图根目录（工作目录名与 ArcReel 项目名不一致时用）")
    ap.add_argument("--max-cost", type=float, default=None,
                    help="成本上限（元）；超过则 budget 闸门 FAIL")
    ap.add_argument("--max-minutes", type=float, default=None,
                    help="耗时上限（分钟）；超过则 budget 闸门 FAIL")
    ap.add_argument("--cache-ttl-days", type=float, default=30.0,
                    help="缓存有效期（天，默认 30；0=永不过期）")
    ap.add_argument("--profile")
    ap.add_argument("--story")
    ap.add_argument("--director")
    ap.add_argument("--scene-ledger")
    ap.add_argument("--ledger")
    ap.add_argument("--intents")
    ap.add_argument("--prompts")
    ap.add_argument("--script-plan")
    ap.add_argument("--production")
    ap.add_argument("--source", help="原始剧本（deliver 的忠实审计需要）")
    ap.add_argument("--project-json")
    ap.add_argument("--versions")
    ap.add_argument("--tts-dir")
    ap.add_argument("--video")
    ap.add_argument("--cut-map")
    ap.add_argument("--keep-going", action="store_true", help="FAIL 后继续跑（默认停）")
    ap.add_argument("--check-reviews", action="store_true",
                    help="把已填好的 pixel_review_*.json 交给 audit_pixel_acceptance 复核；缺 review 记 FAIL（B）")
    ap.add_argument("--only", default=None,
                    help="只跑指定闸门（逗号分隔 key，如 story,continuity）")
    ap.add_argument("--no-cache", action="store_true",
                    help="不读也不写 build/gate_cache.json（默认复用通过的闸门）")
    ap.add_argument("--clear-cache", action="store_true",
                    help="先删掉 build/gate_cache.json，再跑（缓存失效用）")
    ap.add_argument("--list", action="store_true", help="只列闸门清单")
    ap.add_argument("--emit-md", default=None, help="把缺口表写到指定 md")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    all_gates = gates()
    if args.list:
        for g in sorted(all_gates, key=lambda x: STAGES.index(x["stage"])):
            kind = "manual" if g.get("manual") else g.get("script", "")
            log("%-6s %-20s %s  %s" % (g["stage"], g["key"], kind, g.get("note", "")))
        return 0

    if not args.project:
        ap.error("--project 必填（--list 除外）")

    ctx = Ctx(args)
    only = {x.strip() for x in args.only.split(",") if x.strip()} if args.only else None
    selected = sorted(
        [g for g in all_gates
         if (args.stage == "all" or g["stage"] == args.stage)
         and (not only or g["key"] in only)],
        key=lambda g: STAGES.index(g["stage"]))
    gen_mode = None
    try:
        pj = load_json(ctx.project_json) if ctx.project_json else {}
        gen_mode = (pj or {}).get("generation_mode")
    except Exception:  # noqa: BLE001
        gen_mode = None
    if only:
        unknown = only - {g["key"] for g in all_gates}
        if unknown:
            ap.error("未知闸门：%s" % ", ".join(sorted(unknown)))
    cache_path = os.path.join(ctx.build, "gate_cache.json")
    history_path = os.path.join(ctx.build, "gate_history.json")
    prev_history = load_json(history_path) or {}
    prev_runs = prev_history.get("runs") if isinstance(prev_history, dict) else None
    if not isinstance(prev_runs, list):
        prev_runs = []
        if isinstance(prev_history, dict) and prev_history.get("results"):
            prev_runs = [prev_history]  # 兼容旧的单次格式
    prev_results = prev_runs[-1].get("results", {}) if prev_runs else {}
    if not isinstance(prev_results, dict):
        prev_results = {}
    if args.clear_cache and os.path.isfile(cache_path):
        try:
            os.remove(cache_path)
            log("已清空缓存：%s" % cache_path)
        except OSError as exc:
            log("⚠️ 缓存删除失败：%s" % exc)
    cache = {} if (args.no_cache or args.clear_cache) else (load_json(cache_path) or {})
    if not isinstance(cache, dict):
        cache = {}

    log("项目：%s" % ctx.root)
    log("模式：%s ｜ 阶段：%s ｜ 闸门：%d" % (
        "B 全闸门（缺输入=FAIL）" if args.mode == "B" else "A 生产链（缺输入=跳过）",
        args.stage, len(selected)))
    log("说明：本工具只跑检查，不代表流程顺序；做到哪一步、下一步做什么，"
        "以 get_workflow_plan 为准（scripts/workflow_status.py）。")
    log("")

    results = []
    stopped = False
    for g in selected:
        if stopped:
            results.append(dict(gate=g, status="not_run",
                                message="前一道 FAIL，已停止"))
            continue
        if gen_mode == "reference_video" and g["key"] in REF_VIDEO_NA:
            results.append(dict(gate=g, status="na",
                                message="N/A：reference_video 分支不适用（storyboard 专用，不代表通过）"))
            log("%-12s %-20s %s  %s" % ("⏭ N/A", g["key"], g.get("note", ""),
                                        "reference_video 不适用"))
            continue
        if g.get("only_gen_mode") and gen_mode != g["only_gen_mode"]:
            results.append(dict(gate=g, status="na",
                                message="N/A：仅 %s 分支适用" % g["only_gen_mode"]))
            log("%-12s %-20s %s  %s" % ("⏭ N/A", g["key"], g.get("note", ""),
                                        "仅 %s 适用" % g["only_gen_mode"]))
            continue
        if args.mode == "A" and g.get("b_only"):
            results.append(dict(gate=g, status="skip",
                                message="A 模式不要求（B 才跑）"))
            log("%-12s %-20s %s  %s" % ("⏭ SKIP", g["key"],
                                        g.get("note", ""), "A 模式不要求"))
            continue
        r = run_one(g, ctx, check_reviews=args.check_reviews,
                    cache=cache, use_cache=not args.no_cache,
                    cache_ttl_days=args.cache_ttl_days)
        status = r["status"]
        fix_hint = ""
        if status == "missing":
            status = "fail" if args.mode == "B" else "skip"
            r["message"] = fmt_skip(r["missing"])
            fix_hint = "补输入文件；B 模式不许自行降级，要降先说明跳过哪些检查"
        elif status == "missing_review":
            status = "fail" if args.mode == "B" else "skip"
            fix_hint = ("补 build/pixel_review/pixel_review_%s.json 的逐镜 pass/fail/waived"
                        % g.get("pixel_stage", ""))
        elif status == "fail":
            fix_hint = g.get("fix", "")
        results.append(dict(gate=g, status=status, message=r.get("message", ""),
                            tail=r.get("tail", ""), fix=fix_hint))
        mark = {"pass": "✅ PASS", "fail": "❌ FAIL", "skip": "⏭ SKIP",
                "manual": "👁 MANUAL", "not_run": "—"}[status]
        log("%-12s %-20s %s  %s" % (mark, g["key"], g.get("note", ""),
                                    r.get("message", "")))
        if status == "fail" and fix_hint:
            log("             ↳ 修哪层：%s" % fix_hint)
        if status == "fail" and not args.keep_going:
            stopped = True

    if not args.no_cache:
        try:
            with open(cache_path, "w", encoding="utf-8") as fh:
                json.dump(cache, fh, ensure_ascii=False, indent=1)
        except OSError:
            pass

    if args.max_cost is not None or args.max_minutes is not None:
        bg = {"key": "budget", "stage": "deliver", "note": "成本/耗时上限",
              "fix": "缩小范围/预算，或调整上限；不是重生成"}
        if not ctx.script_plan:
            results.append(dict(gate=bg,
                                status="fail" if args.mode == "B" else "skip",
                                message="缺 script_plan", tail=""))
        else:
            cp = subprocess.run(
                [sys.executable, os.path.join(HERE, "estimate_cost.py"),
                 "--script-plan", ctx.script_plan, "--json"],
                cwd=HERE, capture_output=True, text=True,
                encoding="utf-8", errors="replace")
            try:
                rep = json.loads(cp.stdout)
                cost = float((rep.get("cost") or {}).get("total") or 0)
                mins = float((rep.get("timing") or {}).get("total_minutes") or 0)
                over = []
                if args.max_cost is not None and cost > args.max_cost:
                    over.append("成本 %.2f > %.2f" % (cost, args.max_cost))
                if args.max_minutes is not None and mins > args.max_minutes:
                    over.append("耗时 %.1f > %.1f 分钟" % (mins, args.max_minutes))
                results.append(dict(
                    gate=bg, status="fail" if over else "pass",
                    message="；".join(over) if over
                    else "成本 %.2f / 耗时 %.1f 分钟" % (cost, mins), tail=""))
            except Exception as exc:  # noqa: BLE001
                results.append(dict(gate=bg, status="fail",
                                    message="成本估算失败：%s" % exc, tail=""))

    current = {r["gate"]["key"]: r["status"] for r in results}
    prev_runs.append({"run_at": datetime.datetime.now().isoformat(timespec="seconds"),
                      "mode": args.mode, "stage": args.stage,
                      "results": current})
    try:
        with open(history_path, "w", encoding="utf-8") as fh:
            json.dump({"runs": prev_runs[-20:]}, fh, ensure_ascii=False, indent=1)
    except OSError:
        pass

    counts = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    summary = "PASS %d / FAIL %d / N/A %d / SKIP %d / MANUAL %d / NOT_RUN %d" % (
        counts.get("pass", 0), counts.get("fail", 0), counts.get("na", 0),
        counts.get("skip", 0), counts.get("manual", 0), counts.get("not_run", 0))
    log("")
    log("汇总：" + summary)
    if counts.get("na"):
        log("ℹ️ N/A %d 项：reference_video 分支不适用，不代表这些步骤已验证。"
            % counts.get("na"))
    if counts.get("skip"):
        log("⚠️ SKIP %d 项：A 模式不要求（B 模式会要求）。"
            % counts.get("skip"))
    if counts.get("fail"):
        log("❌ 有 FAIL → 不许进入下一阶段。")

    payload = dict(project=ctx.root, mode=args.mode, stage=args.stage,
                   summary=counts,
                   results=[dict(stage=r["gate"]["stage"], key=r["gate"]["key"],
                                 script=r["gate"].get("script"),
                                 note=r["gate"].get("note", ""),
                                 status=r["status"], message=r["message"],
                                 fix=r.get("fix", ""))
                            for r in results])
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))

    if args.emit_md:
        lines = ["# 闸门缺口表", "",
                 "- 项目：`%s`" % ctx.root,
                 "- 模式：**%s**" % ("B 全闸门" if args.mode == "B" else "A 生产链"),
                 "- 阶段：%s" % args.stage,
                 "- 汇总：%s" % summary, "",
                 "| 阶段 | 闸门 | 状态 | 说明 |", "|---|---|---|---|"]
        label = {"pass": "PASS", "fail": "FAIL", "na": "N/A（分支不适用）",
                 "skip": "SKIP（A 模式未跑）",
                 "manual": "MANUAL（人工）", "not_run": "未运行"}
        for r in results:
            lines.append("| %s | `%s` | %s | %s |" % (
                r["gate"]["stage"], r["gate"]["key"], label[r["status"]],
                (r["message"] or r["gate"].get("note", "")).replace("|", "\\|")))
        media = media_status(ctx)
        if media:
            lines += ["", "## 镜头 × 状态", "",
                      "| 镜头 | 分镜图 | 视频 |", "|---|---|---|"]
            for row in media:
                lines.append("| %s | %s | %s |" % tuple(row))
            missing_video = [r[0] for r in media if r[2] == "—"]
            if missing_video:
                lines += ["", "未出片：%s" % ", ".join(missing_video)]
        changes = [(k, prev_results.get(k, "—"), st) for k, st in current.items()
                   if prev_results.get(k) != st]
        if prev_results and changes:
            lines += ["", "## 与上次对比", "",
                      "| 闸门 | 上次 | 本次 |", "|---|---|---|"]
            for key, before, after in changes:
                lines.append("| `%s` | %s | %s |" % (key, before, after))
        cost = cost_text(ctx)
        if cost.strip():
            lines += ["", "## 成本 / 耗时估算（只读）", "", "```", cost.strip(), "```"]
        fails = [r for r in results if r["status"] == "fail"]
        if fails:
            lines += ["", "## FAIL 详情", ""]
            for r in fails:
                lines.append("### `%s`" % r["gate"]["key"])
                if r.get("fix"):
                    lines += ["", "**修哪层：** %s" % r["fix"]]
                lines += ["", "```", (r["tail"] or r["message"]).strip(), "```"]
        os.makedirs(os.path.dirname(os.path.abspath(args.emit_md)), exist_ok=True)
        with open(args.emit_md, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        log("缺口表：%s" % os.path.abspath(args.emit_md))

    return 1 if counts.get("fail") else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
