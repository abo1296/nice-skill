---
name: nice-skill
description: 【奈斯 skill】ArcReel 视频生产一站式 skill —— 从剧本到成片，含运行环境资产。把剧本写成 ArcReel 能用的「成品剧本」源文并投递。五层链路：编剧层（vendor/screenwriting-pro，麦基+救猫咪）→ 导演层（references/v52/，ai-storyboard-director-v5.2）→ 设计层（表演用 vendor/emotion-performance-director，摄影运镜用 vendor/top-photography-master + cinematic-camera-script）→ 契约层（编译成 ArcReel 纯文本成品剧本）→ 品控层（vendor/director-screenwriter-master 的短剧评估体系 + 四道闸）。然后 upload_source(source_kind="screenplay") 投递、补台词、按 get_workflow_plan 跑生成、剪辑出口落地。另有 `runtime/` 存放运行环境资产（本地模型接入层 shim、ArcReel 源码补丁、批量调度器）与其恢复说明。当用户要写短剧 / 剧情演绎剧本、且目标是送进 ArcReel、或要求「画面专业 / 节奏感 / 导演思维」地拆剧本时使用。触发词：奈斯skill、奈斯、ArcReel 剧本、短剧剧本、写一集剧本、成品剧本、投进 ArcReel、剧本源文、跑一遍 ArcReel、剧本转分镜并投递、让画面更专业。
  不要用于：「给人看的文学化剧本」（那是 scriptwrite）；只做分镜不投 ArcReel（那是 分镜导演）；拆分镜与写 image_prompt/video_prompt（ArcReel 自己会做，见 normalize-drama-script / create-episode-script）。
---

# nice-skill（奈斯 skill）—— ArcReel 视频生产一站式（五层链路 + 运行环境）

> **2026-10-16 由 `scriptwrite-arcreel` 改名并扩充而来。**
> 原名只覆盖「写剧本 → 投递」；现在把**运行环境资产**也收进来了（`runtime/`），
> 换机器时照 `runtime/README.md` 就能恢复整套环境。
> ⚠️ **`runtime/` 里是权威副本，不是运行位置** —— 实际跑的东西仍在 `<WORK_ROOT>\`，
> 搬走会弄坏 docker-compose 的挂载。详见 `runtime/README.md`。

ArcReel 的剧情演绎流水线**缺的只有第一环：剧本**。其余环节它都自带——包括把剧本转成 `image_prompt` / `video_prompt`。

## 核心设计：通用手艺层**收外来的**，ArcReel 专属层**自己写**

> **铁律**：通用手艺（编剧/表演/评估/摄影/运镜/平台语法）**一律不自己写**，收录行业里已验证的技能原文到 `references/vendor/`。
> 自己闭门造车会漏掉整层东西 —— 实测教训见下。
> **ArcReel 专属的东西外部没有，才自己写**（契约/时长/时间线/声音字段）。

| 层 | 管什么 | 来源 | 入口 |
|---|---|---|---|
| **编剧层** | 讲什么、讲没讲清 | 🟢 vendor | `vendor/screenwriting-pro/`（麦基《故事》《对白》《人物》+《救猫咪》）、`vendor/richaro-scriptwriter-0715/` |
| **导演层** | 怎么拍 | 🟢 vendor | `v52/`（ai-storyboard-director-v5.2，MIT）+ `vendor/director-screenwriter-master/` 的导演思维 |
| **设计层** | 演得像不像活人、画面长什么样 | 🟢 vendor | `vendor/emotion-performance-director/`（表演）、`vendor/top-photography-master/`（摄影布光）、`vendor/cinematic-camera-script/`（运镜卡点） |
| **契约层** | 怎么喂 ArcReel | 🔵 自写 | `arcreel-contract.md`、`duration-mapping.md` |
| **品控层** | 拦住问题、设计有没有落到成片 | 🟢 vendor + 🔵 自写 | `vendor/director-screenwriter-master/reference/eval-system.md`（短剧评估 V12.3）、`qc.md`（ArcReel 四道闸）、`timeline-delivery.md` |

**收录台账**（来源/版本/下载量/许可证/排除理由）：见 [`references/vendor/PROVENANCE.md`](references/vendor/PROVENANCE.md)。**新增或替换 vendor 内容前先读它。**

**核心分界**：说话照搬，画面翻译，导演内部产物一律不进剧本。详见 `references/arcreel-contract.md`。

---

## 标准流程（SOP）

### ⚠️ 步骤表不在本 skill 里 —— 向 ArcReel 要

**铁律：投递之后，每一步都先调 `get_workflow_plan`，照它给的 `next_action` 走。不要背步骤表。**

```python
mcp__arcreel__get_workflow_plan({"project": "<项目名>", "episode_id": <N>})
# 返回 steps[]（每步 state: completed / ready / pending / skipped）
#     + status.operations（各操作的准入 state: admitted / refused / not_applicable）
#     + next_action（下一步该调什么、传什么参数）
```

ArcReel 项目自带的 `CLAUDE.md` 原文：

> **步骤表不在这里，也不在 skill 里**：调用 `mcp__arcreel__get_workflow_plan` 取回 `steps[]`、各 AI 操作的准入 `status.operations` 与建议的 `next_action`，照它路由。

步骤顺序会随 `content_mode` / `generation_mode` / `grid_storyboard` 变化（六种模式组合），**写死在 skill 里必然过时**。

实测的 drama + storyboard 顺序（仅作参考，每次仍以 `get_workflow_plan` 为准）：

```
project_input → episode_plan → script_plan_content → script_plan_review
→ final_script → asset_sheets → script_structure → storyboard → video → edit
```

### 📌 一页看懂全流程（本 skill 侧，投递前）

**唯一状态机是 ArcReel `get_workflow_plan`**：做到哪一步、下一步做什么、点哪些单元、有没有 blockers，全看它。只读入口：

```bash
python scripts/workflow_status.py --project <项目名> --episode-id <N>
```

**其余 ArcReel 能力统一走 `arcreel_tools.py`**（薄封装，只转发、不加工）：`caps`（视频能力/时长约束）、`pending-assets`、`script` / `script-plan`（读服务器版本）、`preview-videos`（报价+准入预检）、`timelines` / `timeline` / `edit-timeline` / `render` / `jianying`、`rename-asset` / `merge-asset` 等。写命令必须 `--yes`。

[`references/pipeline-sop.md`](references/pipeline-sop.md) 是**动作说明书**——只回答「计划把下一步指到这个动作时怎么做」，不是执行顺序。每步前后重查计划。
`run_gates.py` 是体检工具，不代表流程顺序；`workflow-overview.md` 只保留决策背景。

### 📌 先分清「问」和「做」（v3.6.84）

- **问**（「能不能 / 是干嘛的 / 有什么区别 / 为什么会这样」）：只回答、只分析，**不动文件、不调生成、不改项目**。
- **做**（「改 / 跑 / 生成 / 投递 / 出片」）：才执行，范围按用户说的来，不顺手扩大。
- 用户只是描述现象或报 bug，**不等于授权修**；要改先确认。
- 一次明确指令只授权这一次范围，不自动延伸到下一次。

### 📌 默认走 B 全闸门，降级到 A 要先说（v3.6.67）

「全流程」有两种含义，产物和前置条件完全不同：

| 模式 | 范围 | 产物 | 前置 |
|---|---|---|---|
| **A 生产链** | 资产 → 分镜 → 视频 → 剪辑 → 成片，加生成前闸门与像素/音频验收 | 能播的片子 | `script_plan.json` + ArcReel 项目 |
| **B 全闸门** | A + 全部审计（`audit_story` / `audit_director_plan` / `audit_shot_plan` / `audit_shot_intent` / `audit_continuity` / `audit_performance_beats` / `check_templates` / `compile_prompts` / `audit_artifacts` / `audit_asset_cards` / `audit_audio_timing` / `audit_fidelity` / `audit_episode_cut`） | 片子 + 审计报告 | 上述 + `project_profile.json` / `shot_ledger.json` / `shot_intents.json` / `prompts.json` |

三条纪律：

1. **默认走 B。** 开工就从故事包 / 导演计划 / 镜头账本 / 逐镜意图 / 编译提示词写起，不等人指定。
2. **只有明确降级才走 A**：用户说「这是返工，只改画面」「快出一版看看」，或其他明确的降级指令。降级前必须先说清楚「走 A 会跳过哪些检查」，得到点头再做。**缺 B 的输入文件也不许自己降级**——先说明缺什么，由用户决定补产还是降级。
3. **用户喊全流程通常是为了优化本 skill**。收工时交一张「检查项 × 状态」表（PASS / FAIL / 缺输入 / 被 waive），**并在表后附验收报告（Verdict / Claim / Steps / Findings，至少一条 🔍）**，新坑按三件套回填 skill + memory。**已有成片补审计只是文档追认，不会改变成片**；要补 B 等于重新开工，先说清代价。

> 🚦 这张表不用手写：`python scripts/run_gates.py --project <工作目录> --stage all --emit-md build/gate_report.md`，跑完直接就是体检表。**默认 B（缺输入=FAIL）；`--mode A` 才降级并逐条列明跳过了什么。**
> **B 冒烟（不生成）**：对已有项目先跑上面这条命令，只调审计脚本、不碰生成接口，用缺口表确认 B 到底缺什么。

> ⏸ **暂停 / 恢复**：不要只关窗口或只停 shim。用 [`references/ops-runbook.md`](references/ops-runbook.md) 的流程：
> `project_ops.py pause --stop-shim --stop-arcreel --restart-arcreel`。
> ⛔ **ArcReel 运行时不要直接写 `arcreel.db`**（实测会把库写坏）。

### ⛔ 节奏配方先行（2026-10-29 新增，硬闸门 —— 写台词之前）

> **事故**：华莱士项目先写完整台词，再用 `plan_shots` 按台词时长倒推，得到 14 镜 / 118 秒（平均 8.4 秒）；
> 参考片是 32 镜 / 77 秒（中位 2.2 秒）。所有闸门全绿，成片仍然像两个人念稿。
> 根因：**配方层被跳过，只跑了闸门层。**

**配方层内部顺序，不许颠倒**（这是动作内部的做法，不是全流程顺序）：

```
参考片拆解 → build/rhythm_plan.json → audit_rhythm_plan.py（0 FAIL）
→ 按配方拆短台词 → scene_ledger.json → plan_shots.py --rhythm-plan → shot_ledger.json
```

- 格式与三档参数见 [`references/rhythm-plan.md`](references/rhythm-plan.md)
- 闸门：`python scripts/audit_rhythm_plan.py --project <项目> --preset <project_profile.rhythm_preset>`
- 账本：`python scripts/plan_shots.py --ledger build/scene_ledger.json --rhythm-plan build/rhythm_plan.json --min-generation-seconds 4 --out build/shot_ledger.json`
- **铁律**：`project_profile.json` 写了 `rhythm_preset`，就必须有 `rhythm_plan.json`；缺 → FAIL，不许进入 `scene_ledger` / `plan_shots`
- `run_gates.py` 的 plan 阶段已包含 `rhythm_plan`，排在 `shot_plan` 之前；`--stage plan` 会直接拦住
- **先定密度，再写台词**：一行 30 字的长台词配一个 8 秒镜，就是所有“念稿感”的来源
- **场次节奏合同（可选，v3.6.120 起有闸门）**：`scene_ledger.json` 可带 `pacing_profiles`（信息率 / 表演能量 / 相机能量 / 剪辑密度 / 必要可读窗口）。闸门：`python scripts/audit_pacing_profile.py --ledger build/scene_ledger.json`。没声明只 WARN；**声明了但字段非法 → FAIL**；`project_profile.json` 写 `"pacing_profile_required": true` 可强制每场都声明（`run_gates` 会自动带 `--require`）。格式见 `rhythm-plan.md §四-B`

### ⛔ 硬性前置：写提示词前必须读模板并过闸（2026-10-17 定）

**任何一集在写生产稿 / 编译提示词之前，必须按顺序读：**

1. [`references/skill-bridge.md`](references/skill-bridge.md) **模板 A–H**（表演 / 运镜构图 / 叙事切分 / 节奏 / 首帧连续 / 视觉规格 / 真实尺度 / 开场站位）
2. [`references/visual-taxonomy.md`](references/visual-taxonomy.md) **§二-B**（`composition` + `camera_lens` → 真实尺度与画面占比）
3. [`references/shoot-baseline.md`](references/shoot-baseline.md) **§六**（选风格四问）
4. ⛔ **先查词库再写稿**：`python scripts/taxonomy_lookup.py --dims` 看 12 维，逐镜声明 **9 个适用维度**：光线 / 构图 / 镜头 / 色彩 / 氛围 / 场景 / 主体 / 人物特征（逐镜）+ 质量标记（GLOBAL 反向 Avoid）。生产稿**必须带「## 词库对齐（VOCAB ALIGNMENT）」节**。`compile_prompts.py` 会硬校验——**缺任何一维、或词不在 `oip-visual-v2` 对应词表 → 拒编译**（2026-10-17 新增，反证实测过）。⚠️ `visual_style` 归项目 `style`；`workflow`/`usage` 不是画面内容，不逐镜声明。
5. ⛔ **再读真实案例 + 写法规范**：先读 [`references/prompt-writing-patterns.md`](references/prompt-writing-patterns.md) **全文**（v3.6.25 合并版：A. ArcReel 官方两段式/四层/`composition`/`video_prompt`/风格块/`Avoid`/枚举 + B. 与官方的 P0/P1/P2 差距清单 + C. **12 维/185 标签转写 + 5 处文档遗漏** + D. **15 条 mood 可见信号** + E. **39 张风格卡盘点** + F. **21,168 条全量语料统计与四套句式** + G. 可复用模板与自检），再对每个关键镜头类型跑 `oip.py search --intent "<视觉标签>" --limit 3` 看真实写法。**scene 是静态单帧、至少覆盖「主体/环境/光线/氛围」四层中的三层**；动作链一律进 `video_prompt.action`；光线与氛围的细节分别进 `composition.lighting` / `composition.ambiance`；风格与 9:16 走独立 style 块；负向词只进 `Avoid:`。只取元素与粒度，不抄原句。

**硬闸门：**

> 🚦 **一键串行 + 缺口表（v3.6.69）**：
> `python scripts/run_gates.py --project <工作目录> --stage plan|compile|generate|deliver|all --emit-md build/gate_report.md`
> 默认 **B**：缺任何输入 = FAIL；只有明确降级才加 `--mode A`（缺输入记 SKIP，报告里逐条列明）。
> 遇 FAIL 默认停；`--keep-going` 才跑完全部。产出的 `gate_report.md` 是「检查项 × 状态」体检表，**不是流程顺序**；顺序以 `workflow_status.py` 读到的计划为准。

```bash
python scripts/check_templates.py <导演生产稿>.md   # 必须退出码 0
```

- 检查覆盖 **A 表演 / B 运镜构图 / E 首帧连续 / G 真实尺度**；**F 视觉规格**由项目 `style` 字段承担；**H 开场站位**暂为纪律（未机械检查）
- **词库对齐**是 `compile_prompts.py` 的独立硬闸门：每镜必须有「## 词库对齐」声明，**9 个适用维度**（光线/构图/镜头/色彩/氛围/场景/主体/人物特征 + GLOBAL 质量标记）的用词都必须在 `oip-visual-v2` 对应词表内；**质量标记只做词库校验，不再以“避免文字…”追加进正向 scene**（点名文字会诱导烧字，2026-10-30）。
- `compile_prompts.py` **默认自动跑同一检查，失败直接拒编译**；只有旧生产稿兜底才允许 `--skip-template-check`
- 未过闸的稿子**不许投递**——这一步就是为了防止「模板收了但没读、提示词全靠自由发挥」
- ⛔ **生成前产物审计（v3.6.27 新增，硬闸门）**：`python scripts/audit_artifacts.py --script-plan <script_plan.json> --prompts <prompts.json> --versions <versions.json> --target <目标秒> --aspect 9:16`。检查：**时长方差 / 台词下界、scene 是否静态（含 action 泄漏）、video 是否带 `Avoid`、segment_break 与场景切换是否一致、资产提示词细节与画幅**。**有 FAIL 不许调用 `generate_assets` / `generate_storyboards` / `generate_videos`。**
- ⛔ **LibTV 12 列 / 英文 AI 提示词 / FL2VA（v3.6.114 新增，v3.6.115 收尾，storyboard 编译后）**：
  - 生产稿 exec 可写 `ai_prompt_en：<英文 AI 提示词>` 与 `action_en：<英文视频动作>`；`compile_prompts.py` 有则直接用，见 [`references/libtv-12col.md`](references/libtv-12col.md)。
  - 两条路径都把 `@[角色]` 转纯名字（ArcReel 会渲染成「图N」，本地 Qwen Image 会当分格）；英文路径自动追加**英文**约束短语。
  - `audit_storyboard_design.py --prompts --script-plan --project-json`：scene 必须是英文（去掉角色名后 Latin <12 或中文 >8 → FAIL）；画面出现谁就必须在 characters_in_scene 挂谁（背影/过肩也算）、人物必须写视线/轴线且不看镜头、正向画面不许出现“文字/字幕/招牌/标签/logo/水印”及英文 `text/sign/label/caption/logo/watermark`。
  - `audit_fl2va_action.py --prompts`：`video_prompt.action` 含中文、内嵌 `Avoid:`（不区分大小写）或文字类词直接 FAIL；中文只放进 utterances 台词。
  - `run_gates --stage compile` 对 storyboard 项目自动跑这两道。
- ⛔ **节奏 / 切点（v3.6.116，storyboard 编译后）**：
  - `audit_shot_rhythm.py --project <项目> [--shot-ledger build/shot_ledger.json]`：storyboard 不再空转；按账本成片时长查单镜上限（fast 4.5s）、**台词密度 3.0–7.5 字/秒**、每 10 秒反应/插入镜。LibTV 67 镜实测中位 3.0s / 4.0 字/秒。
  - `audit_cut_design.py <导演生产稿>.md`：每镜「画面意图 / 剪辑动机」不得逐字复读；同场硬切要写清切点载体（动作高点/视线/表情/道具/声音/构图/景别）。
- ⛔ **配方使用审计（v3.6.59；v3.6.60 收紧；v3.6.123 防绕过，编译前）**：`python scripts/audit_recipe_usage.py <导演生产稿>.md`。每个镜头必须 `recipe：<id>` 或 `recipe：none` + 理由；组合/项目配方、缺 `action：` 行、假 id、缺变量 → FAIL。**同一 `recipe_none_reason` 重复 ≥3 次 → FAIL**（防整片复制一条理由绕开配方库）；**`recipe:none` 超 50%（镜头数 ≥4）→ WARN**。
- ⛔ **参考图预算（v3.6.60 新增，generate_storyboards / generate_videos 前）**：`python scripts/audit_reference_budget.py --prompts build/prompts.json --max-refs 5`。每镜参考图 > 5 → FAIL（本地模型会静默丢多余参考，v4 错人根因）。
- ⛔ **分镜生成前闸门（v3.6.64 新增，generate_storyboards 前）**：`python scripts/pre_storyboard_gate.py --prompts build/prompts.json --script-plan build/script_plan.json --max-refs 5`。一条命令同时查：**每镜 `image_prompt.scene` 非空**、**参考图 ≤ 5**、**script_plan 的每个 scene_id 都有 prompt（缺镜直接拒）**。有 FAIL 不许生成分镜；单镜重跑用 `--units E1S05`。
- ⛔ **生产画像证据审计（v3.6.46 新增，生成前）**：`python scripts/audit_production_profile.py --project <项目目录> --shot-ledger build/shot_ledger.json --prompts build/prompts.json --script-plan build/script_plan.json --versions build/versions.json`。检查画像与**单镜时长 / 提示词长度 / 参考图数量 / 音频 / 宫格 / workflow_shape** 是否自洽；观察性带宽只 WARN，非法枚举、矛盾 shape、>15s、必产缺失才 FAIL。
- ⛔ **资产签收 + 证件道具无脸契约（v3.6.70 新增，v3.6.72 加指纹）**：`python scripts/audit_asset_review.py --project <项目> --init-signoff` 出模板（每张图带 sha256）；看图后签收，或打开 `--emit-html build/asset_review.html` 勾选并导出 JSON。**签收绑定图片指纹：图重新生成后 sha256 不匹配 → 签收自动作废**。**证件类道具必须声明归属角色 + 「不出现可辨认人脸」+ 负向词**；YuNet 检测道具图人脸，**检测到人脸 = FAIL**；模型不可用默认 FAIL（`--allow-missing-face-model` 才降级 WARN）。
- ⛔ **资产卡审计（v3.6.48 新增，generate_assets 前）**：`python scripts/audit_asset_cards.py --project <项目目录> [--strict]`。检查角色（年龄/身高体型/发型/面部肤色/服装/特征）、场景（空间/前中后景/光线/时间天气/氛围）、道具（材质/尺寸/颜色/状态特征）的 `description` 是否够格；缺核心维度 → FAIL，缺建议维度 → WARN。**新版式词（三视图/纯白背景/9:16/资产图）写进 description 会与 ArcReel 内置 layout 打架**，脚本会单独警告。写法见 [`references/asset-card-style.md`](references/asset-card-style.md)。**建资产前先按 `asset-card-style.md §六-C` 判 `reuse / new_variant / new_asset / unresolved`**——同名不同人、同一人换称谓、同款多件道具都容易判错。
- ⛔ **黑边 / 方形构图检测（2026-10-28 新增，分镜与视频各跑一次）**：`python scripts/check_letterbox.py --dir <storyboards 或 videos 目录> [--max-ratio 0.08]`。上下连续黑边超过画面高度 8% → FAIL。根因是本地 Qwen Image 把 ArcReel 自动加的「图1/图2」参考图编号理解成拼图，输出方形内容贴在 9:16 画布上（2026-10-28 `baijiu-pricing` 实测：17 张分镜 11 张命中，视频继承首帧后整片带黑边，只能后期模糊填充）。shim 侧已加 `guard_single_frame_prompt`（「图N」→「参考图」+ 单画面约束，`SHIM_IMAGE_GUARD=0` 可关）；此脚本在产物层再拦一次。
- ⛔ **像素层验收（v3.6.47 新增，三阶段）**：资产 / 分镜 / 视频每阶段跑 `python scripts/audit_pixel_acceptance.py --project <项目> --stage asset|storyboard|video`。机械扫描文件/画幅/亮度/底部与全画面文字样纹理/原生音轨，并生成联络表 + 每镜参考对照；第一次只写 `build/pixel_review/pixel_review_<stage>.json` 模板（exit 1），**逐条改成 `pass|fail|waived`（waived 必须写 note）后重跑 exit 0 才许进下一步**。
- ⛔ **视频文字烧录风险预检（v3.6.47 新增，批量出视频前）**：`python scripts/check_video_risks.py --prompts build/prompts.json --script-plan build/script_plan.json --out build/video_risk_report.json`。high 镜（台词动词/文字道具/长 action/缺文字负向约束）必须先试片；再用 `python scripts/plan_video_lanes.py … --out build/video_lanes.json` 定车道与 variants。
- ⛔ **视频生成（v3.6.47 升级）**：`python scripts/run_videos.py --project <项目> --risk-policy block|test|allow`。默认 `block`：todo 里有 high 风险镜直接拒跑；`test` 只跑第一条 high；**生成前自动跑参考图预算（每镜 ≤ 5 张），超限拒跑**（`--skip-reference-budget` 可跳，不建议）；跑完用 `python scripts/calibrate_timing.py --report build/video_run_report.json --script-plan build/script_plan.json --out build/timing_calibration.json` 校准真实耗时。完整回路见 [`references/production-control-loop.md`](references/production-control-loop.md)。
> ⛔ **分镜提示词三条硬纪律（2026-10-28 两个项目实测，放进 `image_prompt.scene` 之前逐条核对）**
> 1. **不要写 `@[角色]`**：ArcReel 会把它替换成「图1 / 图2」，本地 Qwen Image 会把编号当成画面分格，输出上下两格或方形内容 + 黑边。用纯名字，并在句首写死站位（「画面左侧是老周，右侧是林岚」）。
> 2. **storyboard 模式下 `script_plan` 的 `segment_break` 一律 `true`**：`false` 会多带一张「上一分镜图」做延续参考，多图叠加同样诱导分格。代价是剪辑全硬切——知识口播、快切片本来如此，不要为了转场保留 `false`。
> 3. **夜景 / 暗室必须写足曝光**：本地 H3 会在首帧基础上二次压暗；分镜阶段就写「曝光充足、主体清晰明亮、暗部保留细节」，否则成片可能几乎全黑（`baijiu-pricing` E1S08 实测，重生一次才救回来）。
>
> 🚦 **黑边检测的暗部误报口径**：深色桌面、街道、暗室地面的渐变暗部会被 `check_letterbox.py` 判成黑边。看图确认是「有纹理的暗」而不是「纯黑边」后，按 waived 处理，不要为了过闸把画面提亮到失真。

- ⛔ **画面字幕零容忍（v3.6.79 新增，v3.6.89 升级检测，视频生成后/交付前）**：所有生成视频不得出现画面字幕/对白烧字（含 H3 把 `{台词}`/`<d>`/`(Sx)` 渲染成字幕）。**保留原生对白音轨，不许用“删台词”换干净画面。** reference_video 不得使用会触发 H3 `<d>` 字幕的写法；生成后跑 `python scripts/audit_video_subtitles.py --project <项目> --scan-fps 2`，检出即 FAIL。**v3.6.89 起默认就能抓 2–8 个字的短字幕**（同一基线 + 水平居中；长字幕走黑描边兜底），不再需要 `--min-components 2 --min-pixels 800`。提示词里**不要罗列“汉字/数字/字母/图案”这类文字名词**——实测会反向诱导 H3 全程烧字幕（见 `reference-video-mode.md §八-B.8`）。**必须改生成写法/重生成，不许用事后擦除当交付方案。**
- ⛔ **H3 提示词契约（v3.6.90 新增，v3.6.99 扩为七项，reference_video 生成前）**：`python scripts/audit_h3_prompt.py --project <项目目录> [--units E1U01] [--rendered]`。生成前逐句检查：冻结负向句是否在、有没有花括号/`<d>`、负向句是否逐个点名“垃圾桶/墙面/门牌/包装”、**每条「X 说：」是否点名了画面里其他人不说话**、多角色是否有镜头指向；v3.6.99 追加 **每个【镜头N|秒数】是否带时长、序号是否连续、时长合计是否与 unit 一致、每镜开头是否有［景别+运镜/static］标签、CAST 与 (Sx) 是否一一对应且说话人齐全**。`--rendered` 会真的跑一遍 ArcReel 三段论 + shim 六段式，再查：`<d>` 外无中文、`[Shot N] At MM:SS.mmm` 递增、同一 `<Subject N>` 只有一个 speaker ID、每镜有景别/运镜。`--design build/shot_design_v2.json` 再核对**正文与镜头表有没有分叉**（镜头数/台词内容）；旧散文 unit 只 WARN“尚未编译”，不假装通过。缺一条即 FAIL，几秒出结果——不要等 63 分钟出片后才发现。
- ⛔ **镜头表 → 契约文本编译器（v3.6.99 新增，改分镜后必跑）**：`python scripts/compile_h3_prompt.py --project <项目> --design build/shot_design_v2.json [--units E1U03] --write`。以 `build/shot_design_v2.json` 的 `shots[]` 为唯一真相源：写入 `【镜头N|时长】`、按正文首次出现顺序生成 `CAST: @[角色]=(S1)…`、一句台词没说完就切镜时自动在两个连接点写 `<scenetrans>`、**镜头时长合计超过 unit 时长按比例压缩**（最后一镜不能落在视频长度之外）、并删掉“说话人同时被写成闭嘴沉默”的矛盾句。旧散文 unit（没有【镜头N】）会跳过并提示，不中断整批。
- ⛔ **原生对白保留（v3.6.80 新增，reference_video 交付前）**：跑 `python scripts/audit_reference_dialogue.py --project <项目>`。用 Whisper 转写每个 unit 音轨，与 `script_plan` 的 `dialogue[]` 字符召回 ≥50% 才 PASS；无音轨/召回不足 = FAIL。专防“画面没字幕但也没说话声”。
- ⛔ **开头参考图闪帧（v3.6.82 新增，v3.6.100 加拼图检测，reference_video 交付前）**：跑 `python scripts/audit_reference_opening.py --project <项目>`。两条都查：①开头 1 秒近白低饱和像素峰值 ≥45%；②开头 1 秒内出现**多格拼图**（中心/三分位有贯穿全幅的拼缝 + 拼缝本身窄而均匀），命中 ≥2 帧即 FAIL。白底资产 sheet 走①，暖色实拍四视图场景图走②——实测 E1U04 开头 0–2.2 秒整段是 `scenes/水果摊.png` 的 2×2 拼图，①只有 4% 抓不到。检出必须重生成或用单视角场景图，不能当正常片交付。

### 本 skill 负责的部分（① ② ③），之后交给 ArcReel

```
剧本
 ↓
【创作访谈】references/creative-interview.md（项目决策之后、故事包之前）
   三组访谈：故事人物 / 摄影美术 / 声音制作 → 回填 build/creative_intent.md
   ⚠️ 关键项仍为 open 时，不写故事包（除非用户明确委托）
 ↓
⓪【编剧层 · 开写前诊断】vendor/screenwriting-pro（10 步工作流）
   体量路由 → 主角行动梗概 → 人物小传 → 三幕/分集大纲 → 场景价值转折卡 → 对白行动设计
   ⚠️ 先做本文件 ⓪ 节的三项诊断（因果断点／动机缺口／不可拍摄表达）
 ↓
⓪-B【故事引擎 v2 · 硬闸门】story_package.json（story-engine.md）
   设计原则 + 幽灵 → 起承转合 → Truby 七步 → 中段五组件 → 四角对立/力量平衡
   → 节拍表（价值变化/主动/因果/反派/新信息/钩子）→ 承诺回收 → 场景卡（目的/地点理由）
   ⚠️ audit_story.py 有 FAIL → 不许进导演层（schema_version=3 时新字段为硬性）
 ↓
⓪-C【剧本医生】script-doctor.md
   审稿三步 → 改稿六把刀 → 麦基五步场景 → 对白 12 条 → 诊断报告（🔴/🟠/🟡）
   ⚠️ 没有诊断报告 → 不许进导演层
 ↓
①【导演层】v5.2 骨架 → 设计稿（给人拍板）→ 生产稿
       读 references/v52/00-main-instruction.md，按 11 步走
       导演思维/风格选择：vendor/director-screenwriter-master/reference/director-thinking.md、director-styles.md
   ⭐ 多人场景写 exec 前先排「开场站位」（模板 H：谁开场在 / 坐站 / 朝向 / 群演），见 skill-bridge.md
 ↓
①-B【导演阐述 + 逐镜意图 · 硬闸门】director-thinking.md
   导演一句话/视觉规则/视点/母题/表演/节奏/声音 → shot_intents.json（逐镜四问）
   ⚠️ audit_shot_intent.py 有 FAIL → 不许编译
 ↓
②【契约层】编译成 ArcReel 成品剧本   ← 本 skill 的核心，规则见 references/arcreel-contract.md
   SEGMENT LEDGER → 场次 ｜ exec.dialogue → 说话人独占行 ｜ 首帧/光线/场景锚 → 画面描述散文
   时长按 references/duration-mapping.md 核对（先查 get_video_capabilities 拿模型档位）
   ⚠️ 编译时同步落实下面三个设计层：
   · 表演：vendor/emotion-performance-director/ —— 减法式微表情、双轨表演、语义节拍
   · 视觉：vendor/top-photography-master/（布光焦段）+ vendor/cinematic-camera-script/references/camera-movements.md、shot-composition.md（运镜构图）+ visual-design.md（ArcReel style 字段落地 + §三-B 连续性锁/参考板/定点修改）
   · 声音：sound-design.md —— 对白·旁白·音效·配乐四轨，旁白行要写足；口型纪律（OS/旁白画面不张嘴）见 skill-bridge 模板 C
 ↓
③【自检】python scripts/check_contract.py <剧本> [--source <原文>]
   ⚠️ 本地路径编译提示词（compile_prompts.py）会连过四道硬闸门，漏一道拒编译：
      a. check_templates（A/B/E/G 模板落实）
      b. 连续性锁（锁面逐字在场，见 visual-design §三-B）
      c. SEG 全覆盖（每场次被镜头 covers，无遗漏/顺序不乱）
      d. 词库对齐（9 维用词必须在 oip-visual-v2 对应词表内，见 visual-taxonomy.md）
   🆕 门失败统计：check_templates.py --gates-log <文件> 累积、--gates-stats 看哪道门最常响
 ↓
③-B【剧本 + 分镜展示 · 用户确认门】references/user-approval-gates.md
   同轮展示：终点一句 + 逐镜走表 + 逐镜块 + 段落节奏说明（不只给文件路径）
   记录 build/approval_log.json（用户原话 + 认可范围）；**认可剧本 ≠ 认可分镜**
 ↓
④【投递】upload_source(source_kind="screenplay")
 ↓
⑤【跑 ArcReel】每次先 get_workflow_plan 拿 next_action，按它走
   （含 generate_script_plan / confirm_script_review / generate_episode_script /
     generate_assets / generate_storyboards / generate_videos）
   ⭐ 导演层的设计在这里注入（见 references/skill-bridge.md）：
      generate_script_plan    --instructions $(build_instructions.py C D)
      generate_episode_script --instructions $(build_instructions.py A B E) ← 表演/运镜/首帧衔接在这落地
   E = 首帧纪律 + 跨镜连续；**改的是画面衔接的技术性根因**，别漏带（见 skill-bridge.md §2）
   光写进源文没用 —— scene_description 是非保真字段，会被 ArcReel 的 LLM 重写
 ↓
⑤-A【生成前后控制回路】v3.6.47 —— 见 references/production-control-loop.md
   · 资产前：audit_asset_cards.py（角色6维/场景5维/道具4维；写法见 asset-card-style.md）
   · 资产参考：多视角只留档；视频参考单视角（角色单正面/场景单视角/道具单视角），场景拆分见 asset-card-style.md §六-D
   · 资产后：audit_pixel_acceptance.py --stage asset（联络表 + review pass/fail/waived）
   · 分镜后：audit_pixel_acceptance.py --stage storyboard（另查底部文字样纹理 + 每镜参考对照）
   · 分镜后 / 视频前（可选）：set_end_frames.py --project <项目> --script episode_<N>.json --dry-run
     → 第 i 镜尾帧 = 第 i+1 镜分镜图（next-first），专治相邻镜跳变；核对无误后去掉 --dry-run 真设。
     ⚠️ 只对支持首尾帧的 provider 有效；设完必须 `generate_videos(force=True)` 才生效；最后一镜默认跳过。
   · 视频前：check_video_risks.py → plan_video_lanes.py → run_videos.py --risk-policy block|test|allow
   · 视频后：audit_pixel_acceptance.py --stage video（抽帧文字/亮度 + 原生音轨）
   · 视频后（H3 烧声）：`separate_vocals.py --video <mp4> --remux` → 去人声、留环境声，再走配音/混音
   · 视频后（烧字兜底）：`erase_text.py --video <mp4> --box x:y:w:h`（或 `--auto-bottom`），模式 delogo/blur/cover。**最后手段，能重生成就重生成**
   · 跑完：calibrate_timing.py（真实耗时回写，替代 1.25 估值）
   ⚠️ 像素验收第一次只写 review 模板并 exit 1；**必须逐条看联络表**后改状态
 ↓
⑤-B【返工闭环】生成后发现某镜不对 → **别重跑全链，只重生这一镜**：
   1. `patch_episode_script` 改这一镜的提示词
   2. 看返回值 `regeneration_required_ids`（stale 信号 —— ⚠️ **不是** `workflow_plan.needs_replan_ids`，那个是 reference_video 用的）
   3. `generate_videos(force=True)` 对着清单重生
   ⚠️ 两条硬事实：**改完不会自动重生**；`generate_videos` **不带 `force` 连 stale 的都不排**（实测 `total: 0`）。
   📄 完整六步与实测记录见 [`references/rework-drill.md`](references/rework-drill.md)。
 ↓
⑥【补台词】scripts/fill_utterances.py   ← ⚠️ 必做，否则台词全丢（见下方 ⑥ 节）
 ↓
⑥-B【声音时间轴 · 硬闸门】scripts/audit_audio_timing.py
   台词估算 vs 镜头时长 / 实际 TTS wav 时长 / 跨镜断句 / BGM 覆盖 / 音色绑定
   ⚠️ FAIL → 不许渲染（TTS 装不进镜头，渲染后必被截断）
 ↓
⑦【用户确认】ArcReel Web 端（localhost:1241）做内容确认 → 之后才是正式脚本
 ↓
⑧【质检】止损点顺序过闸（剧本→分镜资产→成片→合规），见 qc.md（含逐帧坏帧/切点亮度检测 §四）
   评估体系：vendor/director-screenwriter-master/reference/eval-system.md（硬闸门 / 合规分级 / 连载风险）
   平台语法与可执行校验：vendor/ai-video-industrial-gen/（platform-syntax.md、scripts/video_audit.py）
   ⚠️ 每一闸都是「继续花钱」前的一站，顺序不能颠倒
 ↓
⑧-B【成片级审片 · 硬闸门】scripts/audit_episode_cut.py
   镜头顺序/总时长 / 首 3 秒钩子 / 信息断供 / 台词容量 / 场次切换 / 结尾钩子
   计划版先跑；剪辑后带 --cut-map + --video 复跑
   ⚠️ FAIL → 不许交付（单镜都对、合起来看不懂，就是废片）
 ↓
⑨【剪辑出口】把导演层的转场 / 节奏 / 配乐设计落进时间线     ← 此前完全缺失的一环
   python scripts/apply_timeline.py <项目名> <设计稿.json>   （见 references/timeline-delivery.md）
   卡点参考：vendor/cinematic-camera-script/references/bgm-sync.md
   入出点取舍：timeline-delivery.md §五-B（对白试剪起点 / 删短不补齐 / set_reason 记理由）
   改完必须重新 render_final_cut 才进成片
```

---

### ⓠ-A 项目原型路由（**先于 ⓠ**，v3.6.44）

> **开项目第一步不是写剧本，是判断这是哪一种片。**
> 依据：LibTV 10 个公开画布里只有 1 个是剧本驱动；其余是资产参考图、参考视频换人、音乐/对口型、3D/宫格流。

| archetype | 什么时候选 | 必产 |
|---|---|---|
| `script_driven` | 有完整剧本，台词/因果是主要内容 | 故事包 + 镜头账本 + 生产稿 |
| `asset_driven` | 只有角色/场景设定和参考图 | 镜头账本 + 视觉参考清单 |
| `reference_video` | 有原视频，要换人但保留动作/背景/音乐/卡点 | 原视频 + 人物参考 |
| `audio_driven` | 有歌曲/完整配音，画面要对口型/跟节拍 | 音频 + 音频段落表 |
| `grid_3d` | 输入是成套原画/宫格/3D 素材 | 宫格清单 |

**动作**：

1. 按 [`references/project-archetypes.md`](references/project-archetypes.md) 的决策表**问用户**，不要默认 `script_driven`。
2. 写 `build/project_profile.json`（`archetype` / `aspect_ratio` / `target_duration_seconds` / `artifacts`）。
3. 跑校验：

```bash
python scripts/check_project_profile.py --project <项目目录> --stage plan
# 生成前：
python scripts/check_project_profile.py --project <项目目录> --stage pre-generate
```

**不过闸门 → 不许进 ⓪ / 编译 / 生成。**
`reference_video` 与 `audio_driven` 必须先做 **1 条 10s 端到端验证**，再批量。

---

### ⓠ-B 生产画像（与 ⓠ-A 正交，v3.6.46）

> **archetype 管「输入怎么来」，production_profile 管「这是哪一种片」。**
> 依据：LibTV 40 个公开案例（短剧 / 广告 TVC / 动画 / 古风各 10 个）的工作流对照，见 [`references/lib-tv-40-case-study.md`](references/lib-tv-40-case-study.md)。

| production_profile | 什么时候选 | 典型节奏 | 提示词 | 参考图 | 音频/宫格 |
|---|---|---|---|---|---|
| `short_drama` | 有剧情、台词/旁白是主叙事 | 中位 12s/镜 | 长（900–2400 字） | 1–8 | 音频常见；宫格可选 |
| `commercial_tvc` | 产品/卖点/品牌广告 | 中位 9.5s/镜 | 短（450–1400 字） | 1–4 | 音频常见；宫格可选 |
| `animation` | 动画/3D/角色驱动 | 本地 10–15s/镜 | 长（900–2400 字） | 2–8 | 音频常见；宫格可选 |
| `period_style` | 古风/中式美学/氛围片 | 中位 5s/镜 | 短（450–1400 字） | 0–1 | 不预期音频/宫格/脚本表 |

**动作**：

1. 先定 archetype（ⓠ-A），再定 production_profile；不确定就问用户「这是剧情片、广告、动画还是风格片？」
2. 在 `build/project_profile.json` 加两个**可选**字段：
   ```json
   "production_profile": "short_drama",
   "workflow_shape": ["image_to_video", "audio_driven"]
   ```
   `workflow_shape` 取值：`image_to_video` / `image_chain` / `draft_final` / `audio_driven` / `grid` / `reference_video` / `script_table` / `text_to_video`。
3. 跑画像闸门：
   ```bash
   python scripts/check_project_profile.py --project <项目目录> --stage plan
   python scripts/audit_production_profile.py --project <项目目录> \
     --shot-ledger build/shot_ledger.json --prompts build/prompts.json \
     --script-plan build/script_plan.json --versions build/versions.json
   ```
4. 镜头数由 `rhythm_plan.json` 决定；`plan_shots.py` 只从配方派生账本，不再接受 `--production-profile` / `--tier` 直接算镜数。生产画像只用于单镜容量与提示词带宽参考。
5. 旧项目可以不加这两个字段：只 WARN，不阻断；新项目建议显式写。

**可借/不可借**：借节奏、提示词预算、参考图预算、音频/宫格策略；**不借**云端模型依赖、20–30s 长镜、16:9 默认、14 列分镜表、宫格当最终素材。详见 [`references/production-profiles.md`](references/production-profiles.md)。

---

### ⓠ 项目创建时的必设项（在 ⓪ 之前）

> ⛔ **建项目前先问用户：走「参考生视频」还是「分镜生视频」** —— `generation_mode`（`storyboard` / `reference_video`）与项目名一样不可逆，**不许替用户默认、不许先建了再问**（2026-10-30 用户明确要求）。两条流水线的差别见 [`references/reference-video-mode.md`](references/reference-video-mode.md)。

新建项目时**六项必设**，漏一项后面全部返工：

| 项 | 怎么设 | 漏了会怎样 |
|---|---|---|
| **`style`** | ⚠️ **优先选 `live_*` 内置风格模板**，别自己编。36 个模板全表见 [`references/arcreel-internals.md`](references/arcreel-internals.md) §四。**要么选模板，要么自己编时必须做三件事**：①含「真人」强锚词 ②**按 [`shoot-baseline.md`](references/shoot-baseline.md) §三的互斥词表显式禁掉别的画风** ③**先答 §六 的四问**（只说了什么／什么时候别用／最容易被什么毁掉／哪些可换哪些必须保持）—— **每格只填有依据的，空着好过编**；词从 [`visual-taxonomy.md`](references/visual-taxonomy.md) 的 `visual_style` 维度找，但**标签名要转写、不能照抄** | 实测：「断供」自己编了「高对比冷硬社会派**写实影像**」→ 角色图渲成 **2D 卡通**。**「写实影像」压不住「三视图/网格/资产图」这些设计稿词汇，必须有「真人」这种强锚词**；只加锚词还只做了一半 —— 见右 |
| **`overview.world_setting`** | 写朝代/地域/装束/建筑风格 | 实测：「一碗粥」整个 `overview` 是空的 → 生图模型不知道朝代 → 「石雕」渲成**西方古典裸体雕像**，污染全部 32 张分镜 |
| **资产 `description`** | 点名**关键视觉特征**（含故事里要回收的细节） | 实测：「青梨」没写「交领右衽」→ 出了立领盘扣；没写「手腕冻裂口子」→ 丢了，而第 6 场要靠它回收 |
| **`narration_delivery`** | 决定成片有没有解说。⚠️ **实测（2026-10-16 smoke-test）：设 `narration_delivery="use_tts"` 时必须同时给 `audio_backend`**（例 `dashscope/qwen3-tts-flash`），否则 HTTP **422「选择 TTS 配音时必须指定 TTS 模型」** | 默认 `post_production` = **不出配音**，信息密度高的题材观众拿不到因果 |
| **`rhythm_preset`** | 选 `fast` / `standard` / `drama`（skill 级字段，写在 `build/project_profile.json`；不是 ArcReel 原生设置）。思维案例/反转故事/知识口播选 `fast`（2–4s 一镜），普通对话剧情选 `standard`，情绪戏/长镜头选 `drama`。判据见 [`rhythm-plan.md`](references/rhythm-plan.md) | 默认 `standard` 也会把 13s 一镜到底判 FAIL；选错档会把快切片剪成舞台录像，或把情绪戏切碎 |
| **`grid_storyboard`** | ⚠️ **⛔ 默认 `false`，不要开**（2026-10-16 用户定的交付规矩）。开了才解锁宫格装配（`generate_grid` + `split_grids`）：一集 N 个分镜按 `segment_break` 分组，2×2 一次出 4 格再切回单张。⚠️ **分辨率要一起算**：宫格大图与逐张同为 **704×1280**，但 2×2 切完每格只剩 **338×600**（长宽各半、面积 1/4），而分镜图是**视频的首帧** —— 视频原生只有 **480×832**，靠渲染上采样到 1080p，**细节是放大的不是原生的** | 默认 `false` = 逐张出图**（704×1280）**。宫格把**生成次数**按格数摊薄，**分辨率也按格数摊薄** —— 不是纯赚。**只有用户明说要赶量/试拍才开**。⚠️ 广告/短片项目不支持；只有 1 个分镜的组也占一张 2×2。**开了之后 MCP 改不回来**（不在 `patch_project` 白名单）→ 只能走 REST `PATCH /api/v1/projects/{name}`，且**已出的分镜图不会自动失效**，须显式点名 `segment_ids` 重生 |

> ⭐ **`audio_backend` 是项目级字段**（与 `narration_voice` 同级），**不是全局配置**（实测 2026-10-16 smoke-test）—— 意味着**它可以按项目指向本地 TTS**（将来 shim 做好后，逐项目切本地配音，不必动全局配置）。

### ⛔ 这两项在 MCP 路径上「建项目时一锤定音」

`narration_delivery` 与 `grid_storyboard` **都不在 MCP `patch_project` 的 settings 白名单里**
（白名单只有 `episode_target_units` / `episode_target_duration` / `source_language` / `brief` / `narration_voice` / `narration_speed` / `character_voice_binding`）。

| 路径 | 建项目时 | 建完之后 |
|---|---|---|
| MCP（Agent 走的这条） | ✅ `create_project` 收这两个字段 | ❌ **`patch_project` 改不了** |
| Web UI / REST `PATCH /projects/{name}` | ✅ | ✅ 能改 |

> **所以对 Agent 来说它们是「事实上的不可逆」** —— 想开宫格却建的时候没开，就只能回到 Web UI 改，或者重建项目。
> 源码：`server/tool_runtime.py:2425` 的 `PROJECT_SETTINGS`、`server/routers/projects.py:1037`（REST 侧可改）。

**`style_template_id` 与 `style` 是两个字段**：UI 按前者显示缩略图，**真正进提示词的是后者**。只改一个会出现「UI 显示吉卜力、实际用另一段文本」的不一致。

> ⛔ **真正不可逆的只有三个**：`content_mode` / `generation_mode` / 项目名（id）。其余都能后改（但改 `aspect_ratio` 要让全部资产图失效重做）。

---

### ⓪ 编剧层（⭐ 开写前必做）

**编剧层不自己写** —— 用收录的行业技能原文。

**主入口**：[`references/vendor/screenwriting-pro/SKILL.md`](references/vendor/screenwriting-pro/SKILL.md)（十年资深编剧方法论，MIT，麦基《故事》《对白》《人物》+《救猫咪》底层）。
按它的 **10 步工作流**走，**逐步确认、不跳步**。本项目相关分支：

| 阶段 | 读 vendor 的哪份 |
|---|---|
| 体量路由（先跑这步） | `screenwriting-pro/references/format-routing.md` ← 落到**短片**或**剧集**分支 |
| 短剧结构/爆点/卡点 | `screenwriting-pro/references/short-drama-structure.md` |
| 结构与节拍 | `screenwriting-pro/references/mckee-story.md`、`save-the-cat.md` |
| 情绪设计 | `screenwriting-pro/references/emotion-design.md` |
| 戏剧性 / 张力 | `screenwriting-pro/references/dramatic-tension.md` |
| 人物小传 / 压力选择 | `screenwriting-pro/references/mckee-character-engine.md` |
| 对白与声音指纹 | `screenwriting-pro/references/dialogue-craft.md`、`mckee-dialogue.md`、`step8-dialogue-design.md` |
| 剧本终审（交付前） | `screenwriting-pro/references/script-doctor.md` |

> ### ⛔ 铁律：vendor 的方法论照用，**正文格式一律用 ArcReel 契约**
>
> `screenwriting-pro` 的 `format-series.md`（剧集正文固定格式）与 ArcReel 契约**硬冲突 6 处**。**它的正文格式一个字都不要用。**
>
> | vendor `format-series.md` | ✗ | ArcReel 契约 |
> |---|---|---|
> | `第X集《标题》` | ✗ | 无书名号：`第1集 标题` |
> | `本集人物：` / `本集时长：` 元信息行 | ✗ | **不能有** —— 会被当正文生成多余分镜 |
> | `【集号-场号 场标｜地点｜时间｜人物】` | ✗ | `第N场 <地点>·<时间>`（`【】` 会被整段剥离） |
> | `▲ 动作/表演指示` | ✗ | **不能有** `▲` |
> | `角色名：台词`（同一行） | ✗ | **说话人独占一行**，台词在下一行 |
> | `【本集完】` | ✗ | 不能有 |
>
> **照 vendor 格式写 = 产出 ArcReel 解析不了的剧本**（同踩坑 #4「钩子行」#8「导演产物泄漏」：排版符号被剥离后，标记本身变成正文）。
>
> **取什么**：它的**结构方法**（三幕/分集大纲/场景价值转折卡/对白行动设计/剧本医生/表演量表）。
> **不取什么**：它的**正文字段格式**。
> **正文格式的唯一权威**是 [`references/arcreel-contract.md`](references/arcreel-contract.md)。

**补充**：[`references/vendor/richaro-scriptwriter-0715/`](references/vendor/richaro-scriptwriter-0715/)（0715 编剧，dl 4815）—— 取它的 `story-engine.md` 与 `scripts/check_script.py`。
⚠️ 它是 **70–90 集长剧**设计，与本项目单集 90 秒–3 分钟体量不符，**不要套用分集卡台账与 `【】` 富文本标记**（ArcReel 会剥离排版符号）。

#### ⭐ 三项诊断（本项目专属补充，vendor 里没有）

vendor 的方法论是**通用**的，管不到「AI 生图渲不出屏幕」这类**技术约束**。开写前**额外**过这三项：

| 诊断 | 问什么 | 不过怎么办 |
|---|---|---|
| **因果断点** | 有没有「这事怎么就到这一步了」的跳跃？ | 补交代；**交代不下就别压时长** |
| **动机缺口** | 每个关键选择，观众知道为什么吗？ | 补动机铺垫（一个镜头或一句旁白） |
| **不可拍摄表达** ⭐ | 有没有哪条信息是**靠看清屏幕显示什么**才能懂的？ | **一律换通道**：纸质文件／实物特写、让人物说出来、旁白讲 |

**为什么这三项单独列**：实测（usb-secret EP1）——编剧层、导演层、契约层全部合格，交付后被用户一句「**故事情节接不上**」打回。因为整条链路**没有任何一层对「观众能不能看懂」负责**，而 vendor 的技能也不知道「ArcReel 的生图模型渲不出 UI」这条本地约束。这一步就是补那个洞。

**准入检查**（vendor `screenwriting-pro` 的「主线准入检查」）：一场戏 / 一条支线 / 一集内容**至少满足一项**（独立单集至少两项）——
① 主角获得或失去主线信息 ② 获得或失去资源/权力/盟友 ③ 对抗力量采取新行动 ④ 主角改变策略 ⑤ 风险/代价/时限升级 ⑥ 做出影响结局的选择 ⑦ 已有设置被回收并改变方向。
**删除后主线完全不受影响的 → 优先删或合并。**（实测：EP1 的「昨天的钱还没找开呢」正是这一类，已删。）

#### ⭐ ⓪-B 故事引擎（v3.6.31 新增，硬闸门）

开写前先产出 `build/story_package.json`（故事圣经 + 节拍表 + 场景卡 + 设置/回收台账），
格式与示例见 [`references/story-engine.md`](references/story-engine.md)。

- 每个节拍必须有价值变化：`value_from != value_to`；
- 主角每拍必须做**可执行动作**，不能是「她感到/她觉得」；
- `cause` 必须写清「因为…所以…」，不能只写「然后」；
- 反派至少 40% 的节拍有动作（全片不少于 2 次）；
- 每个 `setup` 必须在本集回收，或在台账里标 `series_arc: true`；
- 场景卡的信息通道只能是 `dialogue / voiceover / visible_object / action / sound`；
  出现 `screen / ui / text_on_screen` 一律 FAIL（生图渲不出屏幕内容）。

**v2 结构（`schema_version: 2`）**还必须写：`theme_argument`（正反命题）、
`seven_steps`（Truby 七步）、`four_corner`（主角 + 主对手 + 2 个次要对手）、
`series_engine`（Rabkin 四要素 + springboard）、`hook`（期待→机制→可拍断点→下集回应）、
`promises`（承诺/兑现台账）、`short_drama_rules`（权力秩序/被看见/可见代价/正反馈节点）。

```bash
python <skill目录>/scripts/audit_story.py --story build/story_package.json --target 120
```

**有 FAIL → exit 1，不许进入导演层与编译。**

> `scriptwrite` 可以用来写“给人看的文学化剧本”和场景卡，但它**没有故事发动机**；
> 故事圣经与节拍表必须按本节的格式补齐。

#### ⭐ ⓪-C 剧本医生（故事审计之后）

读 [`references/script-doctor.md`](references/script-doctor.md)，过一遍：

- **审稿三步**：选题值不值得做 → 第一集合不合格 → 前三集有没有交代完；
- **改稿六把刀**：主线 / 逻辑 / 主角台词 / 人设执行 / 爽感权重 / 感情线；
- **麦基五步场景分析**：定冲突 → 标开篇价值 → 拆节拍 → 标结尾价值 → 审转折点；
- **对白 12 条**：遮名测试、说明当弹药、潜台词、话轮与停顿。

输出「诊断报告」：🔴 致命 / 🟠 严重 / 🟡 提示，每条必须带场次/台词证据与可执行改法。
**没有诊断报告 → 不进导演层。**

---

### ① 导演层 · v5.2 骨架

读 [`references/v52/00-main-instruction.md`](references/v52/00-main-instruction.md)，按 11 步决策骨架走：

```
读剧本 → 题材判断 → 定终点 → 立概念 → 切节拍 → 归并 AG-CLIP
      → 搭关系链 → 逐镜配镜 → 接口回填 → 翻车点预测 → 因果校验
```

**按需加载**知识库（不必全读），清单见 [`references/v52/README.md`](references/v52/README.md)。竖屏短剧先读 `scene-rhythm.md`，任意剧本先过 `script-reading.md`。

**双速交付**（v5.2 自带，正好当你的审阅闸门）：

- **设计稿**：章概念块 + 场策略 + 薄镜头表 → **给人拍板**。花钱生成前先看这一层。
- **生产稿**：完整输出契约（头部 + 走表 + 逐镜块 + exec + 自检）。

**为什么必须做**：ArcReel 的 `scene_description` 直接决定后面分镜图的质量，而它是**非保真字段**——进了 ArcReel 就会被它的模型重写。画面语言的专业度必须在**源文这一层**就给足，等进了 ArcReel 再想补救就晚了。

**六条铁律**（`references/v52/00-main-instruction.md` §8，最高优先级）：

| 铁律 | 一句话 |
|---|---|
| 一 · 思考在内清单在外 | 决策全做，输出零导演散文 |
| 二 · 只给物理事实 | 禁比喻/拟人/情绪形容 |
| 三 · 全覆盖不截断 | 每段剧本都要被拆进镜头（`exec.covers` 挂 SEG） |
| 四 · 台词逐字 | 原台词一字不改含说话人 |
| 五 · 禁搬运 | 视觉字段与原文连续重叠 ≥8 汉字＝判搬运 |
| 六 · 禁概括 | 每个视觉字段至少含一个物理基元：光源／表面／运动／可测量 |

铁律五、六恰好是 ArcReel 官方提示词规范（`image_prompt_writing_guide.md` + `docs/research/arcreel-prompt-best-practices-research.md`）的正面表述——**「反对空泛质量词」在两边是同一件事**。

#### ⭐ ①-0 导演规划账本（v3.6.37 新增，硬闸门）

按 Toonflow「导演规划」阶段，**先分场、统计台词、标情绪和表演依据、写场间过渡，不拆镜**。
产物 `build/director_plan.json`，格式见 [`references/director-plan.md`](references/director-plan.md)。

```bash
python <skill目录>/scripts/audit_director_plan.py \
  --plan build/director_plan.json --scene-ledger build/scene_ledger.json
```

**有 FAIL → 不许进入镜头规划。** 每场必须有：台词条数/字数、情绪 0–10 且首尾不同、
至少一条可见表演依据、场间过渡；新增过场必须标 `proposed_transition: true`。

#### ⭐ ①-A 镜头数规划（配方派生，硬闸门）

**镜头数唯一真相源是 `rhythm_plan.json`；`shot_ledger.json` 只是它的派生物，不能另起一套。**
先按 `references/rhythm-plan.md` 定密度、镜头类型和短句，再派生场次与镜头账本：

```bash
python scripts/audit_rhythm_plan.py --rhythm build/rhythm_plan.json --preset <项目档位>
python scripts/rhythm_to_scene_ledger.py --rhythm build/rhythm_plan.json \
  --out build/scene_ledger.json
# 导演层补齐 location / characters 后：
python scripts/plan_shots.py --ledger build/scene_ledger.json \
  --rhythm-plan build/rhythm_plan.json --min-generation-seconds 4 \
  --out build/shot_ledger.json
```

- `duration_seconds` 是**成片目标时长**；`generation_duration_seconds` 是**生成素材时长**。
- 本地 H3 最短 4 秒，所以传 `--min-generation-seconds 4`；其他模型按 `get_video_capabilities` 的实际下限决定，不全局写死。
- `plan_shots` 内部会重新跑配方审计，未通过就不写账本；也不再接受不带配方的旧倒推命令。
- 平台无硬性上限 → 让故事和配方决定时长；平台硬性 ≤N 秒 → 先确认再砍内容，不能改语速硬凑。

```bash
python scripts/audit_shot_plan.py \
  --ledger build/shot_ledger.json --story build/story_package.json \
  --intents build/shot_intents.json --production ep1-导演生产稿.md
```

**有 FAIL → 不许写/改生产稿。** 想改镜头数，只能改参考密度、故事节拍和节奏配方，再重建全部下游。

#### ⭐ ①-B 导演阐述 + 逐镜意图（v3.6.31 新增，硬闸门）

读 [`references/director-thinking.md`](references/director-thinking.md)，把「导演怎么想」落成两个产物：

1. **`director_treatment.md`**：导演一句话 / 视觉规则（色板·焦段·机位高度·运动词汇·光）/
   视点地图 / 母题追踪 / 表演指令（身体行为，不写形容词）/ 节奏曲线 / 声音设计。
2. **`build/shot_intents.json`**：每个镜头回答四问——
   戏剧问题 / 为什么这个机位 / 这镜结束变了什么 / 观众该感觉到什么。
3. **每镜写 `reference_plan`**（v3.6.45）：`level` = `t2v|i2v|multi_ref|heavy`，
   `refs` 列出 `{role,name,source}`。格式与判据见 `director-thinking.md §三`。

**五层决策链**（改编自 `分镜大师`，MIT）：价值转折 → 单一动作句 → 观众此刻想看什么 →
视觉对比 → 机位组接。**只取判断语言，不照搬实拍规则**（不强制 1 秒定场、不强制轴线连续、
不按 4 字/秒硬算时长）。机位-情绪、微表演、空间调度、转场可参考 `分镜导演` 的
`CAMERA_EMOTION.md` / `MICRO_BEATS.md` / `SPATIAL_BLOCKING.md` / `TRANSITIONS.md`。

**镜头衔接单独成文**：读 [`references/shot-continuity.md`](references/shot-continuity.md)。
开拍前至少落三样——**空间走位图 / 镜头表（轴线侧、机位类别、视线、道具入出状态）/ 道具状态账本**；
生成时用**首帧锚、正反打、反应镜、插入镜、动接动**；剪辑时默认硬切，只有时间/空间变化才用转场。

```bash
python <skill目录>/scripts/audit_shot_intent.py \
  --intents build/shot_intents.json --story build/story_package.json \
  --prompts build/prompts.json --strict-reference \
  --emit-manifest build/reference_manifest.md
python <skill目录>/scripts/audit_continuity.py \
  --intents build/shot_intents.json
```

**有 FAIL → 不许编译。** 四问答不出、`change` 写「无」、`why_this_shot` 只有
「展示/交代/过渡」的镜头，一律删或重写。

**衔接审计**检查相邻两镜：轴线是否一致（越轴要有 `axis_reason`）、反打视线是否相反、
运动方向、动作匹配（上一镜 `end_pose` → 本镜 `start_pose`）、道具手/位置、主光方向、
30° 规则、转场值是否合法。字段格式见 `references/director-thinking.md §六-B`。

脚本只能查**写在字段里的**衔接；成片还要按 [`shot-continuity.md §五`](references/shot-continuity.md)
逐对做**五查**：左右关系、视线、道具入出、光向、新信息。两问答不上就补插入镜或重出这一对，
不要整片重做。常见病（舞台剧病、均匀病、特写失忆、换景不换段、改切不读邻切）见同一文件的对照表。

#### ⭐ ①-C 表演节拍审计（v3.6.41 新增，硬闸门）

生产稿的「镜头内部时间线」就是表演节拍表。`audit_performance_beats.py` 把它当数据查：

```bash
python <skill目录>/scripts/audit_performance_beats.py --production ep1-导演生产稿.md
```

- 节拍必须覆盖 `0 → 镜头时长`，不能有空档/重叠；
- ≥5s 至少 2 拍，≥10s 至少 3 拍；单拍 >5s WARN，>7s FAIL；
- 每拍必须有**可见物理动作**（手/眼/呼吸/道具/空间），只写「紧张/悲伤/愤怒」→ FAIL；
- 有台词的镜头至少要有一拍呼吸/眼神/手部反应，否则 WARN。

#### ⭐ ①-D 配方使用审计（v3.6.59；v3.6.60 收紧，硬闸门）

**写逐镜 `exec` 前必须先查配方库**（`recipe_lookup.py`）。每个镜头必须二选一：

```markdown
# 用配方（只认 shot_recipes.json 里带 template.action 的镜头配方）
recipe：shot_over_shoulder_confrontation
recipe_vars：character_a=沈昭｜character_b=裴砚｜t1=3｜t2=6｜action1=抬眼｜action2=推回婚书｜reaction=沈昭不退
action：占位（会被配方替换）

# 不用配方（必须写理由）
recipe：none
recipe_none_reason：这镜是纯环境建立，配方库里的镜头模具都带人物动作，硬套会多出人
```

```bash
python <skill目录>/scripts/audit_recipe_usage.py ep1-导演生产稿.md
```

**有 FAIL → 不许编译。** 检查：
- 缺声明、`none` 没写理由、同一镜写多行 `recipe：` → FAIL
- `recipe_none_reason` 少于 6 字或写「无/不用/不想用/没必要」→ FAIL（必须写清为什么不适合套）
- 配方 id 不存在 → FAIL
- **组合/项目配方写进 exec** → FAIL（它们没有 `template.action`，展开不了，只能当规划）
- 用了配方但 exec 里没有 `action：` 行 → FAIL（expand 只替换已有行）
- 模板需要的变量没给 → FAIL
- **配方动作时间码超过本镜时长** → FAIL（如 4s 镜头套到 12s 的配方）
- `--allow-missing` 只给旧稿兜底（缺声明降 WARN），新稿别用

**变量分隔符**：优先用 `｜`（全角竖线）。旧稿的 `；` 仍兼容，但**变量值里含中文分号时会被切开**，必须改用 `｜`。

> 为什么要这条：配方库解决「有模具但不用」的问题；没有声明闸门，换一个会话就可能全手写，模具等于库存。

#### ⭐ ①-E 参考图预算（v3.6.60 新增，硬闸门）

本地图像模型参考图上限 **5 张**，超出会被静默丢弃（v4 E1S15–17 错人的根因之一）。
生成分镜/视频前必须查：

```bash
python <skill目录>/scripts/audit_reference_budget.py --prompts build/prompts.json --max-refs 5
```

- 默认从 `prompts.json` 的 `image_prompt.scene` 数 `@[名称]` 锚点（上限代理值）；
- 有显式清单时用 `--manifest refs.json`（`{"E1S01": 6}` 或 `{"E1S01": ["a.png","b.png"]}`）；
- **有超限 → 不许 generate_storyboards / generate_videos**；先删次要参考，主角只留一张最像的。

#### ⭐ ①-F 分镜生成前闸门（v3.6.64 新增，硬闸门）

真正调用 `generate_storyboards` 之前，跑一条统一闸门（内部复用 `audit_reference_budget.py`）：

```bash
python <skill目录>/scripts/pre_storyboard_gate.py \
  --prompts build/prompts.json --script-plan build/script_plan.json --max-refs 5
```

- 每镜 `image_prompt.scene` **不能为空**（空 scene 会被 ArcReel 拒：`generation_unit_request_invalid`）；
- 每镜 `@[锚点]` 参考图 **≤ 5 张**；
- 给了 `--script-plan` 时，plan 里的每个 `scene_id` **必须有 prompt**，缺镜直接拒（防「以为全生成了，其实少几镜」）；
- 单镜重跑加 `--units E1S05`，只查这几镜；`--json` 出机器可读报告；
- **有 FAIL → exit 1，不许生成分镜**。这一步和 ①-E 的区别：①-E 只查参考图预算，这条同时查空镜与缺镜。

#### ⭐ ①-G 资产多视角 vs 视频参考分层（v3.6.122 新增，硬规则）

> 多视角适合**资产库存档与人审**，不适合直接当 H3 的视频参考图。
> 完整证据（7 个项目实锤）与拆法见 [`asset-card-style.md §六-D`](asset-card-style.md)。

- **角色**：资产库可留 3×3；视频参考用一张正面单人头像。3×3 会脸漂；要锁脸就单正面。
- **场景**：2×2 场景 sheet 不直接喂视频；拆成 2–3 张单视角，分别注册成场景资产（如 `场景·正面`、`场景·侧`），unit 引用 1–2 张。
- **道具**：多视角留档，视频参考只给一张单视角；场景/道具多格会被 `audit_asset_layout.py` 判 FAIL。
- **预算**：每 unit 参考图 ≤5（`audit_reference_units.py`）；角色 3 + 场景 2 = 5 顶格。
- **先测一条**：第一条出片后跑 `audit_reference_opening.py`，确认前 1–2 秒无参考图/拼图/九宫格，再批量。
- **不要擅自替换已认可的资产**：先备份、给方案、等用户选；替换后刷新 `asset_signoff.json`。见 `user-approval-gates.md`。

---

### ② 契约层 · 编译成成品剧本

把生产稿编译成纯文本。**完整规则与源码出处见 [`references/arcreel-contract.md`](references/arcreel-contract.md)**，这里是提要：

| 导演层产出 | 编译到剧本 |
|---|---|
| 场景锚 `[S1]` | **场次标题** `第N场 <地点>·<时间>` |
| `exec.scene_anchor` + `first_frame` + `light` | 画面描述（主体／环境／光线） |
| `exec.action` + 内部时间线动作列 | 画面描述（动作层） |
| 内部时间线「环境音」列 | 画面描述（氛围层） |
| `exec.dialogue` | **说话人独占行 + 台词行** |
| `exec.narration_vo` | 说话人位写 `旁白` |
| 走表「时长」列 | **不外显**，按 `duration-mapping.md` 落 {4,6,8} 档 |
| `entry.*` / `anchors.*` / 翻车点 / 自检 | **一律不外显** |

**三条编译铁律**：

1. **禁术语**：不写「中景」「推镜」「过肩」。`scene_description` 非保真，术语会被丢掉；写可观察的物理事实（「左侧窗户透入的暖黄色晨光（约 3500K）」），模型才能重选出正确的 shot_type / camera_motion。
2. **禁空泛词**：「电影感／氛围感／高级感／唯美」＝ 官方定义的**模型噪声**。
3. **说话人必须在人物列内**：每句台词的 speaker 必须出现在该场的角色列表里，否则 ArcReel 会**整条丢弃台词**（根因见 `arcreel-contract.md` §2）。

#### 编译时同步落实的三个设计层（都是 vendor 的，不要自己编）

**① 表演 —— [`vendor/emotion-performance-director/`](references/vendor/emotion-performance-director/)**

AI 生视频最大的翻车点是**面瘫**。这份技能的核心是**减法式微表情**：

- **控制强度**：用「微弱／轻微／几乎看不见／克制」，**不要默认满格表演**。
- **动作归因**：先写**因为什么**而低头／移开视线／换气／放松肩膀，**再**写表情浮现。
- **时间顺序**：至少起始状态 → 触发动作 → 最终微表情。
- 每阶段只选 **2–4 个最有辨识度**的线索（眼神／眼睑／眉间／嘴角／呼吸／头部），**保持因果连续**，不要机械罗列五官。
- **双轨长镜头**：外部任务线（举枪／行走／驾驶）保持稳定，情绪只在眼神呼吸肌肉里失守 —— **不要因为悲伤就擅自让他放下武器或转身**。
- 长镜头用**波浪式**：`维持控制 → 出现裂缝 → 短暂压回 → 反弹 → 再次失控 → 最终失守`。
- ⚠️ 写进**画面描述**里，且**只写可观察的身体事实**，不写情绪形容词、不写导演术语。

按需加载：`expression-cues.md`（表情线索库）、`transition-patterns.md`（转折结构）、`subtractive-expression-prompting.md`（每次都要读）、`advanced-acting-continuity.md`（长镜头/双轨）。

**② 视觉 —— 摄影 + 运镜**

- 布光／焦段／影像风格：`vendor/top-photography-master/SKILL.md`
- 运镜库：`vendor/cinematic-camera-script/references/camera-movements.md`
- 构图：`vendor/cinematic-camera-script/references/shot-composition.md`
- ArcReel `style` 字段怎么注入出图提示词、色彩脚本、服化道与光线跨镜连续性：`visual-design.md`（**ArcReel 落地补充**）
- ⭐ **选风格先答四问**（只说了什么／什么时候别用／最容易被什么毁掉／哪些可换哪些必须保持）：[`shoot-baseline.md`](references/shoot-baseline.md) **§六**
- ⭐ **写之前按 12 个维度过一遍**，每维填够 `min` 个：[`visual-taxonomy.md`](references/visual-taxonomy.md)（185 标签中文速查 + **每维该落 ArcReel 哪一列** + 三条铁律）
  - ⚠️ **骨架仍用官方的四层**（主体→环境→光线→氛围的**连贯叙述句**，见 `arcreel-contract.md` §3.2）—— 12 维是往里填的**词库**，不是替代骨架。对应关系 + **标签→中文可观察事实的转写表**（`lighting`/`camera_lens`/`mood` 三维逐条）见 `visual-taxonomy.md` 末节
  - 🔍 **查词**（不知道标准标签叫啥、或用户用了口语词）：`python scripts/taxonomy_lookup.py <词>`（185 标签 + **别名表 95+ 条** + 否定词表），`--dim 光线` 列某维度全部词、`--dims` 列全部 12 维度
- 找视觉语法的写法参考：[`vendor/img-gen-taste-cards/`](references/vendor/img-gen-taste-cards/)（**39 张风格卡**，⚠️ **先读它的 README 三条边界**）
- ⭐ **选定风格后，把它填成【模板 F · 视觉规格】灌给 ArcReel** —— 这是"给 ArcReel 加一层"的落点：
  从 39 张卡里选 1 张 → 按骨架填中文（**≤459 字符**，v3.6.120 实测；旧口径 600 已不适用）→ 与 A+B+E 一起灌进 `generate_episode_script` 的 `instructions`。
  骨架 + 2 个填好的例子 + 字符预算见 [`skill-bridge.md`](references/skill-bridge.md) **模板 F**

⭐ **写画面描述前，先检索真实参考 —— `img-gen-prompts`**（🔗 外部 skill）

```bash
(cd "<CLAUDE_CONFIG_DIR>/open-image-prompts" && python "<CLAUDE_CONFIG_DIR>/skills/img-gen-prompts/scripts/oip.py" search --intent "<这个镜头要什么>" --limit 8)
```

> ⭐ **精确匹配没有时，用 `related_results`**（返回里同级的另一字段）——它按 `weighted_tag_similarity`（7 个重要维度加权：主体/风格/构图/光线/色彩/氛围/场景）补「只缺一个偏好」的近似参考，写稿卡壳时的退路。
> ⚠️ **必须带前面的 `cd`。** `oip.py` 按「`OIP_REPO_ROOT` 环境变量 → cwd 链 → 自身路径」三级找数据集（`oip.py:51-58`），**skill 副本脱离仓库后自己找不到**，缺 `cd` 就报 `repository not found`。
> `OIP_REPO_ROOT` 已配在 `<CLAUDE_CONFIG_DIR>\settings.json` 的 `env` 段，但**带上 `cd` 最稳**（不依赖配置是否生效）。
> ⚠️ **不要 `cd` 到 `<CLAUDE_CONFIG_DIR>` 就完事** —— 查找逻辑**不向下搜子目录**，必须正好在仓库目录里。

⛔ **意图必须用「视觉标签词」，不能用题材名词** —— 这是 2026-10-16 实测踩出来的：

| 输入 | 结果 |
|---|---|
| 「宋代香道 制香 香炉」（**题材词**） | `parsed_intent.must_tags = []` ❌ 一个标签都没解析出来；命中 6 条**全不相关**（擎天柱玩具／抽烟女人／情景喜剧网格） |
| 「突出手部 极近特写 侧光 暖色调 静物」（**视觉词**） | 命中 6 个标签：`hands-prominent` `extreme-close-up` `close-up` `side-lit` `warm-tones` `still-life` ✅ 结果对口 |

**词表**：⭐ **[`visual-taxonomy.md`](references/visual-taxonomy.md) —— 12 维度 / 185 标签全中文速查 + 每维该落 ArcReel 哪一列**。
原始 json 副本在 `references/taxonomy/oip-visual-v2.json`（**没有题材维度**）。

⭐ **写画面描述前逐维过一遍，每维填够 `min` 个、不超 `max` 个** —— 这是"该写多细"的量化口径
（`subject_type` 1–3 · `visual_style` 1–2 · `composition` 1–3 · `lighting` 0–3 · `color_palette` 0–2 ·
`mood` 0–2 · `scene` 0–2 · `camera_lens` 0–3 · `human_attributes` 0–3）。低于 `min` 写太粗、超 `max` 互相打架。

⚠️ **`visual_style` 维度里有 `cinematic`（电影感）—— 那是检索词，不是能抄进提示词的词**（踩坑 #29/#33）。
铁律：**检索用它，落进 ArcReel 时转写成可观察事实**。三条铁律见 `visual-taxonomy.md` 开头。

#### ⭐ 真实尺度锚点（人物与建筑/车辆/门窗同框时**必填**）

**只写「中景／全景」不够** —— 模型不知道人和楼谁大。画面描述里必须给出可核对的真实尺寸与镜头距离，最少包含：

- 人物身高（本项目 1.55 m；成年男性约 1.75 m）
- 门／窗／层高（单元门约 2.1 m，住宅层高约 3 m，窗台高约 0.9 m）
- 车辆（轿车长约 5 m、高约 1.5 m，后备箱门槛约 0.8 m）
- 镜头距主体多少米
- 人物占画面高度的比例（远景约 1/5、全景约 1/3、中景约 1/2、近景约 2/3）

正例：
> 中远景，镜头在院门内侧距人物约 8 米；人物身高约 1.55 米，占画面高度约三分之一；六层老楼每层约 3 米，单元门高约 2.1 米，人物明显矮于门框。

反例：只写「中景，她提着袋子走来」→ 实测把 1.55 米的老人画得比楼还大（2026-10-17 pickup-lady S07 返工原因）。

**生产稿的 `exec` 块用独立字段 `scale：…` 承载**，`compile_prompts.py` 会把它拼进 `image_prompt.scene`。

常用维度速查（**用中文标签名即可**，如「侧光」→`side-lit`、「突出手部」→`hands-prominent`）：

- `subject_type` — portrait / product / still-life / architecture-interior / food-drink / landscape-nature …
- `composition` — extreme-close-up / close-up / medium-shot / negative-space（留白）/ rule-of-thirds …
- `camera_lens` — macro / shallow-depth-of-field / wide-angle / 85mm-portrait / long-exposure …
- `lighting` — side-lit / backlit / rim-light / volumetric-light（体积光）/ low-key / candlelight / natural-daylight …
- `color_palette` — earthy / muted / warm-tones / dark-moody / high-contrast …
- `mood` — calm / elegant / nostalgic / mysterious / dramatic …
- `scene` — historical-setting（历史场景）/ indoor-home / studio / street …
- `human_attributes` — hands-prominent（突出手部）/ long-hair / jewelry …
- `usage` — ad-campaign / product-listing / poster …

⭐ **它的真正价值：学「写作粒度与结构」，不是找同题材素材**

库里**没有题材级参考**（没有「宋代」「香道」这类维度），别指望搜到同题作品。但它能找到**同类视觉效果**的优质写法。实测（2026-10-16，宋代香道广告）搜到的最佳两条：

- **产品摄影**：`placed slightly off-center` / `translucent glass in dark red tone` / `realistic liquid texture visible inside`
  → 给出**产品镜头的写法结构**：主体位置 → 材质 → 表面细节
- **静物微距**：`weathered wood` / `one thin raised ridge of pulp casting a small precise shadow across the seeds` / `dew still beaded on the uncut skin`
  → 给出**「光该写到什么程度」的标杆**（正对铁律六「至少一个物理基元」）

→ **取的是粒度与结构；具体器物（石臼／铜模／香篆／三足炉）得靠你自己的知识**，检索给不了。

⚠️ 结果里**混有噪声**：仅有评论/跟风文案的记录（如 `Creative direction is...` 那类）、负面提示词列表、题材完全无关的条目。**看到 score 高不等于对口，要扫一眼正文**。

> ⛔ **铁律：只取它的「画面里该有什么」，绝不照抄它的提示词文本。**
>
> 它是给 Midjourney／SD 那类**通用生图模型**写的英文提示词，**首尾全是 ArcReel 定义的模型噪声**。实测返回的一条：
> 开头 `Ultra realistic cinematic cyberpunk portrait`、结尾 `Hyper detailed, 8K, cinematic realism, no CGI or anime`。
> **`cinematic` 就是「电影感」** —— 直接抄就踩本 skill 的**空泛词黑名单**（`check_contract.py` 会报）。
>
> **可用的是中间段**：`worn table` / `hanging cables` / `steam` / `pipes` / `wet surfaces` / `deep shadows` / **具体色板** ——
> 这些正是 v5.2 **铁律二（只给物理事实）、铁律六（至少含一个物理基元）**要的东西。
> **剥掉形容词堆，只取元素。**
>
> 冲突逐项对照见 [`skill-bridge.md`](references/skill-bridge.md) §四。

**③ 声音 —— `sound-design.md`**

对白／旁白／音效／配乐四轨；`narration_delivery`／`narration_voice`／`voice_style`；SFX 三层。**旁白行要写足**（见 ②-B 规则 2）。

---

### ⚠️ ②-B 故事可看性闸门（编译前必做 —— 最容易漏的一步）

**这一步不检查格式，检查「观众能不能看懂」。**

**为什么单独设一道闸门**：整条链路**没有任何一层拥有「故事可看性」** ——

- `分镜大师`（导演层）优化**单镜头手艺**：价值转折 / 单一动作 / 机位 / 视觉对比
- `scriptwrite-arcreel`（契约层）优化**格式合规**：能否被 ArcReel 干净提取
- ArcReel **逐镜独立生成**，每镜只看自己的 prompt，**不看整体**

于是会出现：**14 个镜头每个都合格，合起来观众看不懂。**（实测踩过：格式全对、画面精美、有音轨有字幕，但故事情节完全接不上。）
**本闸门是唯一兜住「看懂」的地方，不许跳。**

#### 做法：信息通道核对表

短剧让观众看懂只有三条通道：**台词 / 旁白 / 画面实物**。
把这一集要交代的**每个剧情信息点**列出来，逐条指定通道，并确认该通道**真的跑得通**。

实测踩过的表（拿来当反面教材）：

| 信息点 | 原设计通道 | 可行？ |
|---|---|---|
| U盘里是商业机密（并购方案／财报／名单） | 画面：屏幕显示文件名 | ❌ 生图渲不出 UI，**渲成了主角的脸** |
| 陈志远是栽赃他的人 | 画面：名单上的名字 | ❌ 同上 |
| 他赚到第一笔钱 | 画面：券商 App 上的数字 | ❌ 同上（渲成了微信聊天列表） |
| 他为什么敢押上母亲的手术费 | —— | ❌ **三条通道一条都没给它** |

结果：三条通道**废了两条、第三条不够** → 观众看到的是「一个人对着电脑 → 一个人看手机」，剧情全断。

#### 四条硬规则

1. **屏幕内容一律不可信。** 生图模型渲不出 UI／表格／App 界面（除大字外）；实测笔记本屏幕渲成主角大脸、手机屏渲成微信聊天列表、还出现一帧塞两个画面的构图错误。
   **凡是要「看清屏幕上显示什么」才能看懂的信息，必须换通道**：
   - 改成**纸质文件／实物特写**（实物好渲）／**让剧中人说出来**／**旁白讲**
2. **旁白要开。** `narration_delivery` 默认 `post_production` = **不生成配音，成片没有解说**。信息密度高的题材（逆袭／悬疑／商战）**必须开 `use_tts`，或把 `旁白` 行写足**，否则观众拿不到因果。
3. **台词要够。** 实测：90 秒 14 个镜头只有 5 句口播、其中 3 句与主线无关（「习惯了」「昨天的钱还没找开呢」）→ 观众接不上。
   **每个推进剧情的信息点，至少要有一句口播（台词或旁白）承载。**
4. **压缩时长要报警。** 把 3 分钟压到 90 秒时，被砍掉的**恰恰是交代动机与因果的过渡镜头**。
   压之前先核对因果链是否完整；不完整就别默默压 —— **明确告诉用户「压到 90 秒会损失哪些交代」**，让他选。

#### 30 秒自问

> **把成片静音放一遍，只看画面 —— 我能看懂这个故事吗？**
> 看不懂 → 找出是哪一条信息断了 → 给它指定一条**跑得通**的通道 → 回导演层补镜头或补口播。

---

#### ②-B 忠实剧本审计（v3.6.37 新增，硬闸门）

编译出 `script_plan.json` 后，先对源文逐条核对，再投递：

```bash
python <skill目录>/scripts/audit_fidelity.py \
  --source episode_1_source.txt --script-plan build/script_plan.json
```

检查（对应 Toonflow 的 R2「忠实剧本」）：

- 台词/OS/VO **逐字**一致，不删词、不改词、不新增；
- 场次与说话人顺序不被改动；
- 每个源场在 script_plan 里都有落点；
- 允许一场拆成多镜，但拼接后的文本必须与源文一致。

**有 FAIL → 不许投递、不许生成。**

#### ⭐ ②-C 角色一致性 + 视觉多样性（v3.6.41 新增，硬闸门）

编译出 `prompts.json` 后跑：

```bash
python <skill目录>/scripts/audit_identity_locks.py \
  --project-json <项目>/project.json \
  --script-plan build/script_plan.json --prompts build/prompts.json \
  [--storyboards-dir <项目>/storyboards --sheets-dir <项目>]

python <skill目录>/scripts/audit_visual_variety.py \
  --prompts build/prompts.json --script-plan build/script_plan.json
```

**角色一致性**（提示词层是硬闸门）：
- 每镜出场角色必须能被身份检查识别：正文写纯角色名；`image_prompt.scene` 不直接写 `@[角色]`，避免 ArcReel 替换成「图N」诱导分格。角色参考图由资产绑定/编译清单提供，不靠把锚记号塞进静态场景句。
- 每镜必须写住至少一个「服装锁面」（从 `project.json` 描述里自动抽，如「白色衬衫」「粉色卫衣」「深灰西装」）；
- 细节镜（手/袖口/背影）允许不绑全身参考 → WARN；
- 给了分镜图目录时，追加图像层：应有人物但肤色像素 <0.5% → WARN；同场景光色直方图偏差 >0.75 → WARN。

**视觉多样性**：
- 单一景别 >55% WARN，>70% FAIL；同景别连续 3 镜 WARN、4 镜 FAIL；
- 固定镜头 >80% WARN；≥15 镜少于 3 种运镜 WARN；
- 同场色温跨度 >2500K WARN，>4000K FAIL。

**有 FAIL → 不许生成分镜图。**

### ③ 自检

```bash
python <skill目录>/scripts/audit_story.py --story build/story_package.json --target 120
python <skill目录>/scripts/audit_shot_intent.py --intents build/shot_intents.json --story build/story_package.json
python <skill目录>/scripts/audit_continuity.py --intents build/shot_intents.json
python <skill目录>/scripts/check_contract.py <剧本路径> [--source <原始剧本>] [--characters A,B,C]
```

前两条是 v3.6.31 新增的**故事层/导演层硬闸门**：故事审计不过 → 不进导演层；逐镜意图不过 → 不进编译。
`check_contract.py` 查到：钩子行 / markdown / 表格 / emoji / △ / 场次跳号 / 说话人带冒号 / 台词带引号 / 独立情绪标注 / 空泛词黑名单 / 搬运 ≥8 汉字 / speaker 白名单。

退出码 0 = 通过。**脚本查不到的三项必须人工过**：台词条数与场次数是否与原文一致、画面描述是否真的专业、时长是否落档。

---

### ④ 编译成品剧本 → 投递（**默认走本地**）⭐

**默认不投剧本纯文本** —— 改走本地编译，**绕过云端 `generate_script_plan`（付费）**：

```bash
python scripts/compile_script_plan.py <导演生产稿>.md --episode N \
  --shot-ledger build/shot_ledger.json --out build/script_plan.json
```

**用了配方的稿子走一键编译**（v3.6.55；v3.6.59 加配方使用闸门）：生产稿 `exec` 里写 `recipe：<id>` + `recipe_vars：k=v；…`，
`compile_with_recipes.py` 会**先跑 `audit_recipe_usage.py`**（每个镜头必须声明 `recipe：<id>` 或 `recipe：none` + 理由，否则拒编译），
再展开配方动作（**同时改写「镜头内部时间线」的「动作/画面」列**），最后依次编译剧本与提示词：

```bash
python scripts/compile_with_recipes.py <导演生产稿>.md --episode N \
  --shot-ledger build/shot_ledger.json \
  --out-plan build/script_plan.json --out-prompts build/prompts.json
```

⚠️ 时间线节拍的时间码必须与配方动作段一一对应；对不上直接报错（`compile_prompts` 以时间线为准，只改 `action` 行会被静默覆盖）。
配方本身先跑 `python scripts/audit_recipes.py` 自检。

产出 `{title, scenes[{scene_id, duration_seconds, segment_break, characters_in_scene,
scenes, props, scene_description, utterances, source_text}]}` + **对账报告**（镜数/总账覆盖/告警）。

⚠️ **本地路径也绕不开 `upload_source`**（实测 2026-10-16 smoke-test）：虽然绕过了云端 `generate_script_plan`，但 `promote_draft` 要求 `source/episode_N.txt` 在场，**必须先跑** `upload_source`：

```python
upload_source(role="episode", source_kind="screenplay")   # ⚠️ 漏了它 → 产不出 source/episode_N.txt
```

漏了它，`promote_draft` 报错原文：**「❌ 未找到本集派生源文: source/episode_1.txt；请先运行分集规划工具（plan_episodes）按账本派生该文件，再重试」**。
⚠️ **但报错里点名的 `plan_episodes` 不要跑** —— 它只服务整本源文（`whole_source`）的**自动分集**；而 `role="episode"` 已经**直接建好这一集**了。

然后**按顺序走正式 API 投递**（不是改文件 → 升级不会坏）：

```python
upload_source(role="episode", source_kind="screenplay")   # ① 先建出 source/episode_N.txt
# ② 手写 drafts/episode_N/script_plan_normalized_script.json（compile_script_plan.py 的产物）
# ③ 登记资产（角色/场景/道具 —— 只放文件不登记会报 unregistered_asset，实测 6 处）
open_draft(doc_type="drama_script_plan")   # ④ 拿 revision
promote_draft(base_revision=<revision>)    # ⑤
confirm_script_review()                    # ⑥
```

⚠️ **三个坑**（引用的场景/道具没登记会报 `unregistered_asset`；失败会留 `*.invalid.json` 隔离文件；
**只放文件不登记不行**）—— 详见 [`references/free-mode.md`](references/free-mode.md) §1.1。

> **备选 · 云端路径**（本地编译出问题、或想要云端重切时）：
> `upload_source(content=<剧本纯文本>, role="episode", source_kind="screenplay")` → ArcReel 自己跑 `generate_script_plan`。
> ⚠️ `source_kind="screenplay"` **漏了就按小说改编，台词会被改写** —— 最要命的一步。
> **改已有源文**用 `edit_source_text`（`episode_id` + `text`），不要重复 upload（那会新建一集）。

### ⑤ 编译提示词 → 灌进去（**默认走本地**）⭐

> ⛔ **提示词只能由 `compile_prompts.py` 从导演生产稿编译。** 手写 `prompts.json` 没有 `prompts_provenance.json` 来源指纹，`run_gates` 的 `prompt_provenance` 闸门直接 FAIL。新项目也不许用 `--skip-template-check`（必须同时 `--legacy` 才允许旧稿兜底）。

**默认不调 `generate_episode_script`**：

```bash
python scripts/compile_prompts.py <导演生产稿>.md --episode N --out prompts.json
```

产出 `{scene_id: {image_prompt{scene, composition{shot_type, lighting, ambiance}},
video_prompt{action, camera_motion, ambiance_audio}}}`。
**核心是两张中→英枚举映射表**（景别 9 个 / 运镜 16 个）—— 写错枚举 ArcReel 就拒收。

**内部时间线 ≥2 拍时，`video_prompt.action` 自动编译成逐秒动作**：

```text
0–4s：她把门禁卡贴上感应区，红灯亮起，道闸不动；4–9s：她收回卡，又贴一次……
```

- 只吸收「动作/画面」列；**台词 / 音效 / 光线不混进 action**（各走 utterances / ambiance_audio / lighting）。
- 编译后硬校验：时间线有几拍，action 就必须有几个时间码；缺一拍直接拒编译。
- 逐秒动作可能顶掉 `exec.action` 里的连续性锁面 → 编译时自动补「锁面外观一致」句。

**约束块**（v3.6.44）：生产稿顶部写 `## 约束配置` 的 `- default：…`，或单镜 `**exec**` 写 `constraints：…`。
编译时按 profile 追加到 `image_prompt.scene` / `video_prompt.action`（短语见 [`references/constraint-blocks.md`](references/constraint-blocks.md)）。
生成前跑：

```bash
python scripts/audit_constraints.py --production <生产稿>.md --prompts <prompts>.json
```

**字段隔离**由 `audit_artifacts.py` 硬校验：`action` 里出现 `音效:/台词:/对白:/{{Mixed N}}` → FAIL。

灌进正式脚本（**正式 API**）：

```python
patch_episode_script(project, script="episode_N.json", base_revision=rev, operations=[
  {"op": "update", "id": "E1S01", "fields": {"image_prompt": {...}, "video_prompt": {...}}}
])
```

⛔ **`fields` 必须是嵌套对象** —— 写成点号路径 `{"image_prompt.scene": "..."}` 会报 `operation_invalid`。

> **备选 · 云端路径**：不灌提示词，让 ArcReel 跑 `generate_episode_script`（步骤 id = `final_script`）。
> ⚠️ 跳过它会以 `generation_unit_request_invalid: 缺少 image_prompt` 拦住你。

### ⑤-B 生成 + 旁白（**默认走本地**）⭐

**(a) 出图 / 出视频** —— ArcReel 正常跑，走 `custom-1`（WanGP），**本来就免费**：

```python
plan = mcp__arcreel__get_workflow_plan({"project": P, "episode_id": N})
# 按 plan["next_action"] 调 → 轮询 get_generation_batch 到 done → 再问一次
```

⛔ **未读到 `done` 不许报完成**：只有 `get_generation_batch` / `versions.json` 明确显示任务为 `done`，且版本号与文件存在性对得上，才能说「已生成 / 已完成」。任务未结束就说「还在跑」；禁止用「应该好了 / 大概完成了」代替读取。批量时在**每批结束或状态变化**时按镜汇总一次（成功 / 失败 / 在跑），既不合并成一句「都好了」，也不在每次轮询刷一遍。

⏱ **阶段式进度**：长任务只在「开始 / 阶段切换 / 异常 / 结束」各报一次，不要每轮刷屏，也不要几小时不吭声。失败、重试、烧字、闪帧等异常**立刻报**，不等收工。

⚠️ **分镜图依赖资产图**：分镜引用的角色/场景/道具必须先有 `*_sheet`，否则 `generate_storyboards`
返回 `reference_asset_missing`。先跑 `generate_assets`。
⛔ **调 `generate_storyboards` 前先过 ①-F 闸门**：`python scripts/pre_storyboard_gate.py --prompts build/prompts.json --script-plan build/script_plan.json --max-refs 5`；空 scene / 参考图 >5 / 缺镜都会 exit 1，不许硬投。
⚠️ **`confirm_script_review` 会整份覆盖已有正式脚本** —— 返回 `script_overwrite_required` 时
**必须原文转述丢失清单给用户并取得同意**再用 `overwrite_revision` 重调。

**(b) 旁白** —— 用 `make_voice.py`（IndexTTS 2.5）替掉云端 TTS：

```bash
"<WANGP_ROOT>/env_venv/Scripts/python.exe" scripts/make_voice.py \
  --text "[sadness]旁白文本" --ref <参考音色.wav> --out-dir <WORK_ROOT>/_voiceout
```

→ 24kHz/单声道 wav → **四处同改**（`audio/` + `versions/audio/` + `versions.json` + `.arcreel_artifacts.json`）
→ `GET /presentations/videos/{unit}?variant=use_tts` **物化**（不做这步渲染必失败）。

⚠️ **只有这一步是"改内部文件"**（升级可能失效）；④⑤ 走的都是正式 API。

**完整步骤、两个致命细节（artifact key 编码 / `tts_basis_digest` 算法）、铁证实验、代价、以及
[`references/free-mode.md`](references/free-mode.md) §零-B 的**八步完整链路** —— 别凭记忆做，细节错一个整个项目就不可读。**

### ⑤-C 关键镜多版本 / 草稿→正片（v3.6.45，可选）

**只给开场 / 情绪高点 / 结尾 3 镜用，不要整集做。**

```bash
# 1) 列版本（只读）
python <skill目录>/scripts/video_versions.py --project <项目名> --key-shots --prompt

# 2) 抽帧对比（免费）
inspect_video_units(project=P, unit_ids=["E1S01"], version=1)
inspect_video_units(project=P, unit_ids=["E1S01"], version=2)

# 3) 切换 current（显式操作，调 MCP）
python <skill目录>/scripts/video_versions.py --project <项目名> --select E1S01=2
```

**草稿→正片**：shim 新增 `SHIM_RESOLUTION` / `SHIM_IMAGE_RESOLUTION` 覆盖（`SHIM_NUM_STEPS` 原本就有）。
完整窗口流程、前置检查、成本口径与自检见 [`references/draft-final.md`](references/draft-final.md)。

> ⚠️ 草稿覆盖是**进程级**的；批次在跑时绝不重启 shim。**未实测**，第一次先拿 1 镜 5s 验证。

### ⑥ 补台词（**默认跳过** —— 只有云端路径才需要）⭐

**走 ④ 的本地编译时，`utterances` 已经由 `compile_script_plan.py` 从 `exec.dialogue` / `narration_vo`
拆好填进 script_plan 了 → 这一步直接跳过。**

> **云端路径才需要它**：ArcReel 的 `lib/prompts/prompt_templates/templates/partials/text/drama_script_plan/utterances_rule/screenplay.md`
> 里有两句措辞会让文本模型**整条丢弃台词**，产出的 `utterances` 全是空数组：
>
> - `分镜无口播则留空。`
> - `speaker 命名角色来自 characters_in_scene`
>
> A/B 可复现：去掉任一句就正常出 5 条台词，加上就是 0。加 `instructions` 也覆盖不了。

**不要改 ArcReel 的提示词**（试过：改完模型会尝试输出台词，但结构化 JSON 写崩——把 utterances 对象塞进 `source_text` 字符串里，整份产物损坏）。**用确定性补写**：

```bash
python <skill目录>/scripts/fill_utterances.py <项目名> <集ID> <剧本路径>
```

脚本三步：

1. 从剧本原文解析 `(说话人, 台词)` 序列（识别「说话人独占一行 + 下一行台词」）
2. `open_draft(doc_type="drama_script_plan")` 取回草稿
3. 按 `source_text` 归属填进对应分镜 → `patch_draft` → `promote_draft`

**脚本依赖**：`sys.path.insert` 写死了 `<WORK_ROOT>`（为了 import 你的 `mcp.py` 调用助手）。换机器改这一行。

**核对**：剧本里有几句台词，产物里就该有几条 `utterances`，`speaker` 与剧本一致。

> 根治办法是给 ArcReel 提 issue。在那之前这是可靠通路。

### ⑦ 内容确认

- **本地路径**：④ 里的 `confirm_script_review()` **就是这一步**（Web 端 `http://localhost:1241` 也能看到结果）。
- **云端路径**：投递 + 补台词完成后，让用户在 Web 端做内容确认 —— 确认后 ArcReel 才生成正式脚本。

确认之后，后续分镜图 / 视频 / 旁白都在 ArcReel 链路里跑（走 `custom-1`，本地）。

### ⑧ 质检（止损点顺序过闸）

**每一道闸都是「继续花钱」之前的一站，顺序不能颠倒。** 完整闸门见 [`references/qc.md`](references/qc.md)：

```
① 剧本质检（投递前）→ ② 分镜/资产质检（生成后）→ ③ 成片质检（渲染后）→ ④ 合规质检（发布前）
```

> 🧹 **改 skill 后的静态扫底**：按 [`references/static-sweep.md`](references/static-sweep.md) **一次跑完**（F/E9、bugbear、参数接线、密钥、危险写法、孤儿/死链、空转检查），不要修一条回一条。

**评估体系用 vendor 的，不要自己编**：

| 要评估什么 | 读 vendor 的哪份 |
|---|---|
| 短剧硬闸门 / 合规分级 / 前 10 集连载风险 / 五维量表 | `vendor/director-screenwriter-master/reference/eval-system.md`（V12.3） |
| 剧本打分与改稿建议 | `vendor/director-screenwriter-master/reference/script-evaluation.md` |
| 故事核/冲突/爽点诊断与升级 | `vendor/director-screenwriter-master/reference/story-optimization.md` |
| 剧本终审（编剧视角） | `vendor/screenwriting-pro/references/script-doctor.md`、`eval-checklist.md` |
| 各 AI 视频模型的平台语法 | `vendor/ai-video-industrial-gen/references/platform-syntax.md` |
| 一条命令裁定模板与画幅时长 | `vendor/ai-video-industrial-gen/scripts/video_audit.py` |

⚠️ `eval-system.md` 是 **95KB 的完整体系**，含多平台 Profile 与受众分流 Router。本项目只需其中的**硬闸门 + 合规分级 + 连载风险**，**不要整份套用**。

**本项目专属的四条**（vendor 不管）：

1. **跨镜一致性** —— 把同场景分镜图拼成 **contact sheet** 一屏看全，查脸/服装/发型/光线方向/色温/道具状态。逐张看会漏，摆一起差异立刻显形。
2. **镜头衔接逐对五查** —— 成片按 [`shot-continuity.md §五`](references/shot-continuity.md) 查：左右关系 / 视线 / 道具入出 / 光向 / 新信息。脚本只查字段，五查必须看画面。
3. **屏幕文字默认不可信** —— 分镜里凡有屏显文字，实际打开看是不是渲成了别的东西。
4. **静音看一遍成片** —— 只看画面能看懂吗？这是故事完整性的最终验证。

#### 🔒 审片/审计阶段只读

审片、质检、对账时**禁止**：调 `generate_*`、写 `project.json` / `versions.json`、改时间线、跑 `project_ops pause`、清闸门缓存。允许读文件、跑只读审计脚本、抽帧、听音频、写 `build/` 下的报告。发现要修，先退出审计，单独说明改哪一镜、为什么。

#### 🧾 交付验收必须带观察证据

闸门 `exit 0` / 脚本 PASS 只是**必要条件**，不是交付证据。收工时在缺口表后附一段：

```
## 验收：<一集 / 一镜，一句话>
Verdict: PASS | FAIL | BLOCKED | SKIP
Claim: 这一版本该做到什么
Steps:
  ✅/❌/⚠️ 我实际做了什么 → 看到了什么（抽帧 / 听音频 / 看时间线）
  🔍 至少一条主动复检（非 happy path）
Findings: 我注意到、但没人提的事
```

规则：

- **至少一条 🔍**：主动抽一个非关键镜、看首尾帧、听静音版、按 1.0x 连续播放，而不是只截一张图。
- **不许部分通过**：N 镜过了 N-1 镜就是 FAIL，除非缺的那镜有明确 `waived` 记录。
- **拿不准就 FAIL**，附原始证据；不要用文字把模糊结果「解释」成 PASS。
- `SKIP` 只用于确实没有可观察表面（例如 reference_video 下不适用的 storyboard 闸门），并写一句原因。

#### 🧠 上下文预算

- 批量审计用**一条** `run_gates.py` 跑完，不要拆成 N 轮逐个问。
- 只读检索可以并行；**会写同一项目或同一 shim 的任务绝不并行**（两个 `run_videos` / 两个 `make_bgm` 同时跑 = 抢占和互相覆盖）。
- 大段工具输出优先落到 `build/` 文件再汇总，对话里只带结论。

### ⑨ 剪辑出口（把导演层设计落进成片）

**这一步此前完全缺失** —— v5.2 导演层的 `transitions.md` / `cutting-grammar.md` / `scene-rhythm.md` 设计，因为 ArcReel 剧本格式里没有对应字段，**一个字都没落到成片上**。结果是 14 个镜头全长一样、全硬切。

完整规则见 [`references/timeline-delivery.md`](references/timeline-delivery.md)。提要：

```bash
python <skill目录>/scripts/apply_timeline.py <项目名> <设计稿.json>   # 加 --dry-run 只打印不提交
```

脚本：读时间线拿 `片段ID ↔ 场景ID` 映射 → 把设计稿编译成 `edit_timeline` operations → **原子提交** → 回读验证。

- **12 种操作**：`set_transition` / `set_trim` / `set_hold` / `set_volume` / `set_reason` / `place_narration` / `insert_bgm` / `set_bgm` / `delete_bgm` / `move` / `insert` / `delete`
  ⚠️ **只有带 bgm 的三个有后缀**；增删移动是光秃秃的 `insert` / `delete` / `move` —— 写成 `delete_clip` 会被 schema 拒收（`lib/edit_timeline/operations.py`）
- **19 种转场**（**硬切不在词表里 —— 不设转场就是硬切**）
- ⚠️ **`transition_to_next` 语义是「从这一段到下一段」** —— 场次转场要打在场次**最后一个** clip 上，不是下场首镜
- ⚠️ 提交必须带 `base_revision`（乐观锁）；并发冲突会返回 `concurrent_revisions`
- **卡点节奏**参考 `vendor/cinematic-camera-script/references/bgm-sync.md`
- **改完必须重新 `render_final_cut`** 才进成片

**验收技巧**：比较重渲前后的**成片时长差**。实测 usb-secret 加了 1.5s 结尾定格 → 成片 115.5s → 117.03s，差值即定格时长，一秒就能确认生效。

> ✅ **BGM 已能落地（2026-10-15 打通并实测）**：`python scripts/make_bgm.py --mood <情绪> --project <项目>`
> 造曲 → 上传登记 → 打印可用的 `bgm_id`，写进设计稿的 `bgm` 段即可。完整说明见 [`references/sound-design.md`](references/sound-design.md) §四。
> ⚠️ **响度不用我们做** —— ArcReel 上传时自动算 EBU R128 增益（实测 `gain: 1.2735`），统一到 −16 LUFS。
> ⚠️ MCP 没有上传工具（只有只读 `list_bgm`），上载走 REST，脚本已封装。**跑之前确认 shim 空闲**（脚本起自己的 WanGP 会话）。
> ⛔ **必须用 WanGP 自己的解释器跑**：`<WANGP_ROOT>/env_venv/Scripts/python.exe scripts/make_bgm.py ...` —— 系统 Python 缺 `diffusers`（踩坑 #27）。

> ⛔ **渲染成片的两个默认值**（2026-10-16 用户定）：
> 1. **`burn_subtitles=false`** —— 不烧字幕进画面。字幕烧进去就改不了样式（ArcReel 字幕样式硬编码）、去不掉、可能被平台 UI 遮挡。要字幕后期在剪映做。
> 2. **出片后必跑响度体检**：`render_final_cut` **不做整体响度归一化**（实测出片 −17.9 LUFS 不达标）。跑 `vendor/ffmpeg-skill/scripts/loudness.py 成片.mp4 -I -14 --tp -1 -o 成品.mp4`（踩坑 #28）。
> 3. **默认不加 BGM**（2026-10-28 用户定）——不自动造曲、不自动 `insert_bgm`；用户明确要配乐时才询问并添加。已有项目里的 BGM 不擅自删除。

---

## 剧本格式规范（硬规则）

### 为什么格式必须这样

ArcReel 按 `source_kind=screenplay` 走「**提取优先**」口径（`docs/adr/0036`），它的提示词变体明确规定了模型怎么读剧本。逐条反推：

| ArcReel 的规则 | 对本 skill 的约束 |
|---|---|
| 「只做提取、不做再创作」 | 写**成品剧本**，不是素材、不是梗概 |
| 「排版符号（markdown、△、标签、表格、emoji）**一律剥离**」 | ❌ **禁止任何 markdown 装饰** |
| 「台词 / 画外音**不要写进**画面描述」 | 画面描述与口播**必须分行分离** |
| 「台词与画外音**逐字照搬**」 | 说话人标记必须**明确无歧义** |
| 「**沿用剧本自带的场次**，不要重新切碎」 | **场次 = ArcReel 的 segment_break 契约** |
| 「逐字字段不翻译不改写」 | 角色名全篇一致 |

### 1. 集头

**第一行**写集号与标题。**只写这一行**——不要写「钩子：」行（见踩坑 #4）。

```
第1集 捡到U盘后，我半年赚了一个亿
```

### 2. 场次标题

每场一行，独占：

```
第N场 <地点>·<时间>
```

- `N` 从 1 开始递增
- 场次**只在「地点变了 / 时间变了 / 场景切换了」时才新起**——同一地点同一时间的连续动作**不要**新开场次（ArcReel 不会重切你的场次，你切碎了它就跟着碎）
- 场次内 ArcReel 会自己再拆成 4–15 秒的分镜，**不必按秒切**
- 导演层的**场景锚 `[S?]` 就是场次边界**——一个 `S?` 一场

### 3. 画面描述

段落式纯文本，写**看得见的东西**。**鼓励写足**景别、机位、运镜、光向、影调、色彩、构图、氛围——ArcReel 会转写进 `scene_description`。

**但写法有讲究**（因为 `scene_description` 非保真，会被重写）：

- ✅ 写**可观察的物理事实**：光源+方向+色温、材质表面、位移与速度、可测量的距离/角度
- ❌ 不写**术语**：「中景」「推镜」「过肩」会被当噪声丢掉
- ❌ 不写**空泛词**：「电影感」「氛围感」「高级感」「唯美」＝ 模型噪声
- ❌ 不**搬运原文**：与原文连续重叠 ≥8 汉字就是搬运，要翻成画面
- ✅ 按**主体 → 环境 → 光线 → 氛围**分层

正例：

> 电线杆上的冷白路灯在积水里碎成一片光斑，废品站卷帘门半开，纸壳堆到齐腰高；雨刚停，水洼边缘泛着白汽。

**绝对不要**在这里放台词。

### 4. 台词

**说话人独占一行，台词在下一行**：

```
老赵
都这光景了还看书。

林越
习惯了。
```

- ❌ **不要写成 `老赵：都这光景了还看书。`**（同一行）——补词脚本按「独占行」解析，写成同一行**解析不出台词**
- ❌ 台词行**不要加引号**——引号会跟小说对话写法混淆，模型会当散文处理
- 说话人那行**不带冒号、不带句末标点**，只写名字
- 说话人用**全剧统一的角色名**（与 `project.json` 的 `characters` 登记名一致）
- 内心独白**也写成台词**挂角色名下（ArcReel 里内心独白是 `kind=dialogue`，不是画外音）
- 台词里**不要夹带画面提示**（如「（苦笑）」），那些放画面描述
- ⚠️ **每句台词的说话人必须出现在该场的角色范围内**——否则 ArcReel 会整条丢弃（见 `references/arcreel-contract.md` §2）

### 5. 画外音 / 旁白

同样的独占行写法，说话人位固定写 `旁白`：

```
旁白
在这座城市里，每一次心跳都值得被听见。
```

补词脚本识别为 `kind=voiceover`（无 speaker）。

### 6. 泛指群演

用原文称呼直接写（如 `路人甲`、`摊主`）。ArcReel 照填 speaker，**不会**登记为角色资产。

### 7. 资产引用

角色 / 场景 / 道具若已在项目里登记，**名字写得和登记名一致**；没登记的 ArcReel 会自动列进 `new_assets` 等你确认。

---

## 剧本模板

```text
第1集 <集标题>

第1场 <地点>·<时间>

<画面描述段落。可含景别/运镜/光影/构图。纯文本。>

<说话人>
<台词原文>

<说话人>
<台词原文>

<画面描述段落二。>

旁白
<无说话人的解说文本>

第2场 <地点>·<时间>
...
```

---

## ⚠️ 踩坑清单

| # | 坑 | 现象 | 对策 |
|---|---|---|---|
| 1 | **改完源文脏读** | `edit_source_text` 后**同一个进程里**立刻调 `generate_script_plan`，生成任务抓到的是**写盘前的旧快照**——你会以为改动没生效 | 改完隔开调用（sleep 8s），或先 `dry_run: true` 确认读到的是新文本 |
| 2 | **台词全丢** | `utterances` 恒为空数组 | 必跑 `fill_utterances.py`（SOP ⑥）。**不要改 ArcReel 提示词**——会让 JSON 写崩 |
| 3 | **同一行台词** | 写成 `老赵：台词` | 必须「说话人独占一行」。补词脚本按独占行解析 |
| 4 | **「钩子：」行变成内容** | 剧本第 2 行写「钩子：……」时，ArcReel 会**把它当成正文**生成一个多余分镜（实测：一个 4 秒的「深灰外套的人」镜头被顶到第一镜） | **不要写钩子行**。`role=episode` 的集没有分集规划消费它。真钩子要靠**第一场的画面与台词**呈现 |
| 5 | **账号欠费** | 所有文本生成 400 `Arrearage`（百炼） | 排查前先确认账号余额。`get_video_capabilities` 能过**不代表**文本后端可用 |
| 6 | **队列 worker 掉线** | `generation_enqueue_failed: queue worker is offline` | 重启容器：`docker restart deploy-arcreel-1`（先让用户知道） |
| 7 | **屏幕文字渲染乱码** | 分镜里有「已到账」「2400万」这类屏显文字 | AI 生图渲**密集中文小字必乱码**。编译时给退路：改成「冷蓝光斑映在瞳孔里 + 手指顿住」，文字交给字幕/台词承载 |
| 8 | **导演内部产物泄漏** | 把 `exec` 字段名、受控 token、【剪辑动机】、SEG 编号、翻车点写进剧本 | ArcReel 会把它们当正文生成多余分镜（同 #4）。`check_contract.py` 会报警；编译层铁律：**只输出纯文本散文** |
| 9 | **时长落不了档** | 按导演层带宽算出 1.5s / 20s 塞进剧本，超出模型档位 | **档位随项目配置的模型变**，不是固定 {4,6,8}。先调 `get_video_capabilities` 拿 `supported_durations`（Seedance 2.0 = 4–15 连续）。<最小档并入邻镜，>最大档拆镜。见 `references/duration-mapping.md` |
| 10 | **说话人悬空导致丢台词** | 台词 speaker 不在该场角色范围内 | 编译时逐句核对；`check_contract.py --characters` 校验。这是踩坑 #2 的**上游根因** |
| 11 | **描述过长稀释重点** | 导演版 `scene_description` ~120 字，可能稀释出图提示词 | 若生成 `image_prompt` 后质量下降，收敛到 80 字左右，只留景别 + 光影 + 关键构图 |
| 12 | **跳过提示词编写步骤** | `generate_storyboards` 返回 `generation_unit_request_invalid: 分镜 Exxx 缺少 image_prompt` | `generate_script_plan` 之后还有一步 **`generate_episode_script`**（步骤 id=`final_script`），它才写 `image_prompt`/`video_prompt`。别背步骤表——`get_workflow_plan` 会给 |
| 13 | **分镜图缺依赖资产** | `generate_storyboards` 返回 `reference_asset_missing: scene: xxx, prop: xxx` | 分镜引用的角色/场景/道具必须先有资产图（`*_sheet`）。先跑 `generate_assets`，`requested_ids` 就是 `next_action` 给的那串 |
| 14 | **背步骤表导致顺序过时** | 照 skill 里写死的 SOP 走，中途被准入拒绝 | 步骤顺序随 `content_mode`/`generation_mode`/`grid_storyboard` 变化（六种组合）。**每步先 `get_workflow_plan`**，照 `next_action` 走 |
| 15 | **关键信息设计成「看屏幕」** | 剧本写「屏幕显示三个文件夹」「券商开户页上的浮盈」——**生图渲不出 UI**，实测笔记本屏渲成主角的大脸、手机屏渲成微信聊天列表、还出现一帧塞两个画面 | **凡是要「看清屏幕上显示什么」才能看懂的信息，一律换通道**：纸质文件／实物特写、让剧中人说出来、或旁白讲。见 ②-B 闸门 |
| 16 | **旁白关闭 + 台词太少 = 剧情无人交代** | 成片有画面有字幕，**观众完全看不懂剧情** | `narration_delivery` 默认 `post_production`（不生成配音）。信息密度高的题材必须开 `use_tts` 或写足 `旁白` 行；**每个推进剧情的信息点至少一句口播** |
| 17 | **压缩时长砍掉因果链** | 3 分钟压到 90 秒后，剧情接不上（砍掉的正是交代动机的过渡镜） | 压之前核对因果链；不完整就别默默压 —— **明确告诉用户「会损失哪些交代」**让他选。见 ②-B 闸门规则 4 |
| 18 | **照 vendor 的正文格式写剧本** | 用了 `【场标｜地点｜时间】` / `▲` / `本集人物：` / `角色名：台词` 同一行 → **ArcReel 解析不了，标记变成多余分镜** | vendor 的**结构方法照用，正文格式一律用 ArcReel 契约**。冲突清单见 ⓪ 节的铁律框 |
| 19 | **口播写太长，字幕铺满半屏** | 竖屏单行字幕上限 **14 个全角字**；一条 78 字旁白 = **6 行字幕**盖掉半屏 | **单句口播 ≤ 30 字**（最多 2 行）。竖向项目尤其要卡死；超了**拆句**不要删内容。见 `arcreel-contract.md` §2.5 |
| 20 | **承诺做不到的声音层** | 声称"配乐 + 三层音效设计"，但 ArcReel **无音效库、BGM 需真实音频文件** | 对白/旁白能落地；SFX 只能靠视频模型按 `ambiance_audio` 描述生成；**BGM 需用户提供音频**。交付时如实说明，别假装配好了。见 `sound-design.md` |
| 21 | **自检把台词误报成「搬运」** | `check_contract.py --source` 一次报出近 30 处「画面描述搬运原文 ≥8 汉字」，其中大半是**台词行** —— 台词按铁律四本就该逐字照搬 | **脚本 bug，已修**（2026-10-15）：`classify()` 只认「说话人独占行」，紧跟其后的**台词行**掉进了 `desc`，被铁律五（搬运）/铁律六（空泛词）误检。修法：遇 speaker 行时把下一行一并消费，标成 `dialogue` 类别 ✅ |
| 22 | **`build_instructions.py --call` 直接崩** | `--call generate_script_plan --project duangong` 报「❌ 没有模板 GENERATE_SCRIPT_PLAN」 | **脚本 bug，已修**（2026-10-15）：模板名过滤只按 `startswith("--")`，于是 `--call`/`--project`/`--episode` 的**取值**也被当成模板名 ✅ |
| 23 | **补台词把全部台词塞进第一个分镜** | `fill_utterances.py` 报 `E1S01 <- 16 条`，该镜同时含旁白与对白 → 后续 `confirm_script_review` 会被 `speech_admission` 拒收 | **脚本 bug + ArcReel 行为叠加，已修**（2026-10-15）：ArcReel 的 `normalize-drama-script` 会把**整份原文**挂到**第一个分镜**的 `source_text` 上（实测 duangong：E1S01 = 2366 字 ≈ 全文，其余镜 60–260 字）。原归属逻辑「首个命中即认领」→ 第一镜一次抢光。修法：改「**最小覆盖优先**」（短 `source_text` 先认领，第一镜只兜底别处找不到的），并加**幂等清空** ✅ 详见 `arcreel-contract.md` §2.6 |
| 24 | **instructions 的纪律词外溢进画面描述** | `generate_script_plan` 的产出里，末镜 `scene_description` 结尾出现「末镜情绪极致，特写老张脸」—— 这是**模板 D 的节奏纪律原文** | 模型把附加指令内化后写进了描述。**影响有限**（「特写老张脸」本身是有效画面指令），但产生了导演注释口吻的句子。当前无自动检测；编译后**人工扫一遍末镜与开篇镜**是否有此类残留 ✅ |
| 25 | **`grid.py` 拼静态 PNG 必失败** | `error: output verification failed: ... not written`。ffmpeg 命令里带 `trim=duration=0.000` 与 `-t 0.000` | **`ffmpeg-skill/grid.py` 的 bug**（对无时长的静态图取到时长为 0）。**不要改 vendor 源码**。绕法：自己拼 ffmpeg —— `scale=W:H:force_original_aspect_ratio=decrease` + `pad=W:H:(ow-iw)/2:(oh-ih)/2` + `xstack`，输出用 **`-frames:v 1`**（不是 `-t`）。**拼竖版分镜图要用 `--cell-height`**（默认格子是 16:9，会把 9:16 的竖图缩成一条） |
| 26 | **宫格把分镜图分辨率砍成 1/4** | 宫格切分出的分镜图只有 **338×600**，而同批次逐张出图是 **704×1280**；宫格大图本身也是 704×1280，是**切分**这一步把它切小的 | 宫格大图要在一个画布里装 4 格 → 每格长宽各半。分镜图是**视频的首帧**，分辨率直接影响成片清晰度。**取舍**：赶量/试拍用宫格；**要成片质量、有特写英雄镜头，逐张出**。详见 ⓠ 表 `grid_storyboard` 行 |
| 27 | **`make_bgm.py` 用系统 Python 跑必崩** | `ModuleNotFoundError: No module named 'diffusers'`（`<WANGP_ROOT>\shared\api.py` 起的头） | 脚本要 import WanGP 的运行时，**必须用 WanGP 自己的解释器**：`<WANGP_ROOT>/env_venv/Scripts/python.exe make_bgm.py ...`。系统 Python 装的包跟 WanGP 那套无关。⚠️ 顺带：BGM 是**首尾相接不重叠**地摆放 —— 时间线相同时刻只能有一首，所以每段都要 `source_out` 卡住下一段的 `start` |
| 28 | **成片响度不达标（第二次遇到）** | `check.py` 报 `FAIL loudness -17.9 LUFS (expected -14 ± 2)` —— **整体偏轻 3.9 LU**，平台会自动归一化，可能把你的混音泵动 | ⚠️ **ArcReel 的 `render_final_cut` 不做整体响度归一化**（它只按上传时的 gain 混 BGM/旁白轨）。出片后**必跑** `vendor/ffmpeg-skill/scripts/loudness.py 成片.mp4 -I -14 --tp -1 -o 成品.mp4`。实测它自动重试 3 次码率压真峰值，最终 `-14.3 LUFS / -1.0 dBTP` ✅。**这与 v2.8 那次 `true peak -0.9 dBTP` 是同一类问题的两个面**（那次是峰值，这次是整体响度）——**成片体检这一站不能跳** |
| 29 | **照抄 `img-gen-prompts` 的提示词文本 / 词表标签名** | 把 `Ultra realistic cinematic … / Hyper detailed, 8K, cinematic realism` 抄进画面描述；或把词表标签 `cinematic`（电影感）、`elegant`（优雅）、`negative-space`（留白）、`mood:luxurious` 直接当描述词用 | 两者是同一类错：**它们是给 Midjourney／SD 的通用英文提示词与检索索引词，首尾形容词堆正是 ArcReel 定义的模型噪声**（`cinematic` ＝「电影感」）→ `check_contract.py` 的空泛词黑名单会报。**只取中间段的物理元素**（陈设／材质／光源方向／色板 / 焦段数值），噪声全剥；标签名要**转写成可观察事实**（`cinematic` → 「低照度高对比、主光单一方向、浅景深」）。见 SOP ②、`visual-taxonomy.md` 三条铁律、`skill-bridge.md` §四 |
| 30 | **用题材词检索 `img-gen-prompts`** | 输入「宋代香道 制香 香炉」→ `parsed_intent.must_tags = []`（一个标签都没解析出来），命中 6 条**全是无关条目**（擎天柱玩具／抽烟女人／情景喜剧网格） | **必须用词表里的视觉标签词**。词表 `taxonomy/oip-visual-v2.json`（12 维度 185 标签，**没有题材维度**）。中文标签名直接用：「突出手部 极近特写 侧光 暖色调 静物」→ **6/6 命中**。见 SOP ② |
| 31 | **指望它搜到同题材参考** | 想找「宋代香道」的现成画面参考 → 库里根本没有题材维度 | 它的价值是**学写法粒度与结构**（「光该写到什么程度」「产品镜头怎么组织」），**不是找素材**。具体器物靠你自己的知识。见 SOP ② |
| 32 | **`edit_timeline` 增删移动的 op 名后缀写错** | 写 `{"op":"delete_clip"}` 被 schema 拒收，**整批原子提交全废**（`insert_clip` / `move_clip` 同理） | **只有配乐那三个带 `_bgm` 后缀**；增删移动是光秃秃的 **`insert` / `delete` / `move`**（`lib/edit_timeline/operations.py` 的 `Literal`）。2026-10-16 审计抓出 —— **版本记录里那份「12 种 op 名逐字一致」的清单是对的，但脚本和另外两份文档没跟着改**。教训：**核实过 ≠ 改过**，核完要顺手搜一遍旧写法 |
| 33 | **给 `style` 编了没依据的内容** | 上一版自己编了一段 style 文本，顺手加了「电影感 / 氛围感」（v5.2 定义的**模型噪声**），还补了没要求的氛围与装饰 | **加得越多，模型跑偏的自由度越大** —— 「断供」那次角色图渲成 **2D 卡通**就是这么来的。**`style` 只用定好的六格，每格只填有依据的，空着好过编**。见 `shoot-baseline.md` §六 ① |
| 34 | **猜工具参数名** | 照 skill 里写的 `episode_id` 去调 `generate_storyboards` / `generate_videos`，报 `invalid_request: script: Field required` | ⚠️ **ArcReel 的参数名不统一**（实测 2026-10-16 smoke-test）：`open_draft`/`promote_draft`/`confirm_script_review`/`generate_assets` 用 **`episode_id`**；`get_episode_script`/`generate_storyboards` 用 **`script`**（文件名如 `episode_1.json`）；`generate_videos` 用 **`script`** + **`target={"scope":"episode","episode_id":1}`**。实测视频那条**试了 4 次**才凑对。**动手前先 `tools/list` 拿 schema** |
| 35 | **用 REST PATCH 设 `overview`** | `PATCH /api/v1/projects/{name}` 传 `overview` 或 `world_setting`，**HTTP 200 但字段根本没写进去**（check `project.json` 里没有 `overview` 键） | ⚠️ **REST 侧静默忽略未知字段**（实测 2026-10-16 smoke-test）。**`overview` 只能走 MCP 的 `patch_project(overview={...})`**（实测返回「✅ overview: 已更新 world_setting」）。同理 `style` 走 REST 可以，但如果同时给了 `style_template_id`，**模板正文会覆盖你传的 `style`**（模板快照机制） |
| 36 | **`tts_actual_duration_seconds` 照抄** | 四处同改时把**两条**旁白的时长都填成 `4.4`（照抄第一条），`ffprobe` 实测其实分别是 **3.425 / 0.998** | ⚠️ **物化会失败**：`GET /presentations/videos/{unit}?variant=use_tts` 报 422「旁白已超出实际媒体边界」。**必须 `ffprobe -show_entries format=duration` 逐条实测**再填。改对后 E1S01 **立刻物化成功**（实测 2026-10-16 smoke-test） |
| 37 | **给"纯台词镜"做 `use_tts` 物化，报 422** | E1S02 的 utterances 是 `dialogue`（角色台词「够了。」）**不是** `voiceover`，物化报「旁白已超出实际媒体边界」 | ✅ **这不是 bug** —— `use_tts` 是**旁白交付**变体，**没有旁白的镜本就不适用**（E1S01 有 voiceover → 成功；E1S02 只有 dialogue → 422）。**判据**：`read_timeline` 返回的 `clips[].narration` 是否为 `null`（实测 2026-10-16 smoke-test） |
| 38 | **`generate_videos` 的 `target` 格式猜错** | 写成 `{"scope":"scene","scene_id":"E1S01"}` → `target.scene.ids: Field required`；改成 `{"scope":"scene","scene":{"ids":[...]}}` → `target.scene.scene: Extra inputs are not permitted` | ✅ **正确是扁平**：`{"scope":"scene","ids":["E1S01"]}`；整集用 `{"scope":"episode","episode_id":1}`。**实测错了 3 次才凑对** —— 别再猜，先 `tools/list` 看 `$defs`（实测 2026-10-17 smoke-test） |
| 39 | **以为「改了提示词视频会自动重生」** | 改完 `video_prompt`，`patch_episode_script` 明明返回了 `regeneration_required_ids:['E1S01']`，但随后 `generate_videos`（**不带 force**）返回 `total: 0`，什么都不做 | ⚠️ **它只看「有没有成片」，不看「提示词变没变」**。**返工闭环 = 拿 `regeneration_required_ids` 清单 → 显式 `force=True` 重生**。另外 **stale 信号不在 `workflow_plan.needs_replan_ids`**（那是 reference_video 的），就在 patch 的返回值里（实测 2026-10-17） |
| 41 | **一次提交整集视频，后面的全部超时失败** | 10 条视频一起提交，只有第 1 条成功；其余报 `custom-1 任务超时（3600秒）`，但错误在 `get_generation_batch` 里显示为 `problem: null`。实测单条 12s 视频约 **52 分钟**，而 ArcReel 每条任务有 **3600 秒硬超时**（从任务被 worker 取走开始计时）；本地单卡又是串行队列——排在后面的任务**等待时间也算进自己的 1 小时**，等到 GPU 时已经没时间了 | **本地单卡必须逐条提交视频**：`generate_videos` 一次只给 1 个 `unit`（`target={"scope":"scene","ids":["E1Sxx"]}`），等这一批 `done=true` 再提交下一条。整集/整批提交只适用于云端可并行的供应商。失败原因别只看 `problem`（空的），要查数据库 `tasks.error_message` 或后端日志（实测 2026-10-18 reborn-revenge-v2） |
| 42 | **`patch_project(overview={"synopsis": None})` 想清除字段** | 报 `internal_error: overview 字段 'synopsis' 的值必须是字符串,收到 None`，与工具描述里的「值为 null 时清除」不一致 | **要清空就传空字符串 `""`**（实测 2026-10-22 可写入中文并读回，无 `?`）。`overview` 的 null 清除分支实现有缺口，别依赖 |
| 42 | **没有 prompts.json 时，参考图预算 / 文字风险闸门静默跳过** | 手写 script_plan 走生产链（如 retire-marriage 第 2 集），`run_videos.py` 只打印「⚠️ 没有 prompts.json，跳过参考图预算检查」就继续出片；`pre_storyboard_gate` / `audit_artifacts` / `audit_reference_budget` 也都没有输入可查 | **这是「A 生产链」的固有缺口，不是 bug**。手写路线没有 `prompts.json`，这两道闸等于不存在。要么先补 `compile_prompts.py` 产出 `prompts.json` 再跑；要么**开工前明确声明「本轮豁免参考图预算/文字风险预检」并写进收工缺口表**。别把「没报错」当成「通过」（实测 2026-10-21 retire-marriage ep2） |
| 40 | **重启 shim 后，在途生成任务全变「幽灵」** | 批次长时间停在 `running`，ArcReel 日志每 5–60 秒刷一次 `GET /images/<id> 404`；约 **7–10 分钟**后成员才变 `failed`，而且 **`problem` 字段是空的**——看起来像「莫名失败」。实测 2026-10-18 在 `reborn-revenge-v2` 上。根因：**shim 的任务队列只在内存里**（`shim.py` 用 `queue.Queue`），重启即丢；后端对 404 视为「任务未就绪」重试 10 次（`VIDEO_POLL_MAX_CONSECUTIVE_FAILURES`）后才终态失败 | **✅ v3.6.30 已根治**：`shim.py` 的任务记录改为**落盘 `state/jobs/<id>.json`**——启动时 `queued` 重新入队、`loading/running` 标记为「shim 重启，任务被中断」并立刻返回失败（ArcReel 不再对不存在的 job 轮询 404）；同时加 `state/shim.lock` **单实例锁**，第二个 shim 直接退出。仍建议**提交前跑 `python scripts/shim_preflight.py`**（查健康 + state 在途数 + WanGP 解释器能力）；批次在跑时**尽量别重启**，正在跑的那一条仍会白跑。已经变幽灵的批次不会自己恢复，等终结后重新提交；空 `problem` + 404 是该坑的识别特征 |

---

## 与其他 skill 的分工

| 想干什么 | 用哪个 |
|---|---|
| **把剧本变成 ArcReel 能吃的成品剧本**（含导演决策） | **本 skill** |
| 写给人看的、文学化的剧本（情绪曲线 / 关键画面 / 交接 JSON） | `scriptwrite` |
| 只想拆分镜、出 Seedance 提示词或分镜网页（不投 ArcReel） | `分镜导演`（DeepWhite） |
| 拆分镜、写 image_prompt / video_prompt（ArcReel 侧） | ❌ 不要做。ArcReel 自己会做，且和它的 schema 强绑定 |
| 查电影理论概念（价值转折 / 六元素 / 轴线 / 潜台词） | `vendor/screenwriting-pro/references/mckee-*.md`、`vendor/top-photography-master/`、`v52/` |
| 查某个镜头在**真实作品**里长什么样（成品图 + 原始提示词） | 🔗 `img-gen-prompts` —— **写画面描述前**查，**只取画面元素、不抄它的格式** |

> **「分镜大师」已退役，理论笔记已删**：它的执行规则（定场镜头、按秒算时长、轴线连续性）是实拍逻辑，与 AI 生成流程冲突；
> 它的 6 份电影理论笔记（112KB）与 vendor 的 `mckee-story.md` / `top-photography-master` 等**同源重复**，已整目录删除。
> 决策层由 `references/v52/` 接管；要查理论概念直接读 vendor，不要另建一份。

---

## 自检清单（投递前过一遍）

先跑脚本，再过人工项。

```bash
python scripts/check_contract.py <剧本路径> --source <原始剧本>
```

**脚本自动查**：

- [ ] 全文是**纯文本**？没有 `#`、`**`、表格、`>`、emoji、分隔线、`△`？
- [ ] **第一行只有集号标题**，没有「钩子：」行？
- [ ] 场次标题格式 `第N场 <地点>·<时间>`，编号连续？
- [ ] 台词**说话人独占一行、台词在下一行**？没写成 `说话人：台词`？
- [ ] 台词行**没有引号**、没有独立情绪标注？
- [ ] 画面描述**没有空泛词**？
- [ ] 画面描述**没有搬运原文**（连续 ≥8 汉字）？

**人工必须过**：

- [ ] 场次数与原文一致，无新增/合并？
- [ ] 台词条数与原文一致，speaker 一字不差？
- [ ] 每句台词的 speaker 都在该场角色范围内？

**⭐ 故事完整性（②-B 闸门，最容易被忽略、后果最严重）**：

- [ ] **静音看一遍，只看画面 —— 能看懂这个故事吗？**
- [ ] 每个剧情信息点都指定了**跑得通**的承载通道（台词／旁白／画面实物）？
- [ ] 有没有信息是「靠看清屏幕上显示什么」才能懂的？（**有就必须换通道**）
- [ ] 旁白是否开了（`narration_delivery` / `旁白` 行）？信息密度高的题材**必须开**
- [ ] 台词/旁白条数够不够撑起因果？（不是「有没有台词」，而是「剧情有没有被讲出来」）
- [ ] **单句口播 ≤ 30 字吗？**（竖屏字幕单行只有 **14 个全角字**，超了铺满半屏 → 拆句，见 `arcreel-contract.md` §2.5）
- [ ] 有没有在交付说明里**承诺做不到的声音**？（BGM 需音频素材、SFX 只能靠模型原生音频，见 `sound-design.md` §五）
- [ ] 如果压了时长 —— 因果链还完整吗？丢失的交代有没有**明确告诉用户**？
- [ ] 画面描述**写足了可观察事实**（光源+方向+色温、材质、位移），且**无术语**？
- [ ] 每镜时长设计都落在**该项目模型的 `supported_durations` 内**（先 `get_video_capabilities`）？
- [ ] 内心独白挂在**角色名下**（台词），不是写成「旁白」？
- [ ] 场次**只在换地点/时间/场景时**新起？

---

## 参考文件

### 🟢 vendor —— 外来技能原文（**通用手艺层，不自己写**）

| 目录 | 管什么 |
|---|---|
| `references/vendor/PROVENANCE.md` | **收录台账**：来源/版本/下载量/许可证/排除理由。**动 vendor 前先读它** |
| `references/vendor/screenwriting-pro/` | **编剧层**（MIT，麦基+救猫咪，19 份参考） |
| `references/vendor/richaro-scriptwriter-0715/` | 编剧层补充（故事引擎、`check_script.py`） |
| `references/vendor/emotion-performance-director/` | **表演层**（减法式微表情、双轨表演、波浪式失守） |
| `references/vendor/director-screenwriter-master/` | **评估层**（短剧全量评估 V12.3、导演思维与风格、剧本评估、故事优化） |
| `references/vendor/cinematic-camera-script/` | **运镜/卡点层**（运镜库、构图、BGM 同步） |
| `references/vendor/top-photography-master/` | **摄影层**（布光、焦段、影像风格） |
| `references/vendor/ai-video-industrial-gen/` | **平台语法层**（各模型语法、`video_audit.py`） |
| `references/vendor/ffmpeg-skill/` | ⭐ **成片质检 / 声音处理层**（kajisho5，**MIT，GitHub ★1948**）。42 个脚本：`check`（平台合规 PASS/WARN/FAIL + 修复命令）/ `probe` / `look`（contact sheet）/ `loudness`（EBU R128）/ `silence` / `fit` / `caption` / `render`。**本地、纯标准库、无 API Key**。⚠️ **上游没有中文平台预设**，抖音用 `--platform tiktok`，其余走 `custom` |
| `references/vendor/sfx-downloader/` | **音效素材供给**：从 sounds-mp3 / poppop / mixkit 搜免费商用音效返直链（⚠️ 只是抓取配方，不是工具集） |
| `references/vendor/ai-image-qc/` | ⭐ **图像参数质检**（虾评，★16）：`main.py` 纯参数计算，7+1 维（色温比/亮度/饱和度 OKLCH/对比度/天空·地面/地平线/视觉重心）+ 60-30-10 配色 + 102 场景标准 + 修复建议。**唯一能自动抓「跨镜色温/亮度漂移」的工具**。⚠️ 依赖 `numpy/Pillow/scipy`（本机已装 scipy 1.17）；默认拿**动画标准**判图，真人剧走 `--style realistic` 或只做内部横比 |
| `references/vendor/ancient-costume-guide/` | **朝代考据**：唐/宋/明/清四朝服饰库 + 锁脸三要素 → 写古装角色 `description` 时查。⚠️ 只有 2.9KB，薄但真 |
| `references/vendor/img-gen-taste-cards/` | ⭐ **39 张风格卡原文**（v3.6.2 收，77KB，来自 `img-gen-taste`，蒸馏自 21168 提示词 / 35900 图）。8 字段：`trigger` / `not_for` / 视觉DNA / 构图光色材质(**带数值**) / `boundaries`(可替换 vs 必须保持) / `anti_patterns` / 英文模板 / 真实参考。⚠️ **模板是英文 MJ/SD 风格，不能直接喂 ArcReel**（首尾形容词堆＝噪声，踩坑 #29）。**读它的 `README.md` 先看三条边界** |
| ⛔ ~~`vendor/seedance-video-director/`~~<br>⛔ ~~`vendor/vvge-shotlist/`~~ | **已删除**（2026-10-15，用户指令「重复的取舍掉吧」）—— 两份原文重复占比 >85%，独有部分已摘进 [`references/shoot-baseline.md`](references/shoot-baseline.md)。**理由与 skill_id（可重下）见 `vendor/PROVENANCE.md` §一-B** |
| `references/v52/` | **导演决策层**（ai-storyboard-director-v5.2，MIT） |

### 🔗 外部 skill 依赖（不在本仓，但流程里要用）

| skill | 管什么 |
|---|---|
| **`img-gen-prompts`** | ⭐ **写画面描述前的参考检索**（SOP ② 视觉层）—— 从 **21168 条真实提示词 + 35900 张成品图**里查「这个镜头该有什么具体元素」（陈设／材质／光源／色板）。⚠️ **只取元素，不抄它的提示词文本**（首尾是 ArcReel 禁用的空泛词）。依赖环境变量 `OIP_REPO_ROOT` → `<CLAUDE_CONFIG_DIR>\open-image-prompts`；冲突清单见 [`skill-bridge.md`](references/skill-bridge.md) §四 |
| **`img-gen-taste`** | **美术方向层**（同一数据集蒸馏的 39 张风格卡 / 10 个题材路由 / 产出 `creative_spec` 12 字段）。⭐ **v3.6.2 已全部收进 `references/vendor/img-gen-taste-cards/`**（39 张原文 + README 三条使用边界）；它的**四问纪律**已折进 [`shoot-baseline.md`](references/shoot-baseline.md) §六。⚠️ 卡是**静态单图**美术方向（无镜头运动/表演），当"视觉语法参考"用，**选风格仍走 §三/§六** |

### 🔵 自写 —— ArcReel 专属层（外部没有）

| 文件 | 内容 |
|---|---|
| **`references/arcreel-internals.md`** | **⭐ ArcReel 引擎内部原理** —— 通读源码得出（97 份 ADR + GLOSSARY + 15 个顶层模板 + 95 个 partial + `lib/` 全包 + 全部硬编码阈值）。**含 36 个风格模板全表、分镜切分机制、`@[]→图N` 替换、发声归属、`instructions` 插槽、`protected` 标记、阈值清单。排查疑难先读这份** |
| **`references/skill-bridge.md`** | **⭐ 桥接层**：外部 skill（分镜大师/分镜导演/scriptwrite + vendor 那几个）**产出 → ArcReel 字段**的映射表、**13 个注入点**、**多套可复制的 `instructions` 模板**（A 表演 / B 运镜构图 / C 叙事切分 / D 节奏 / **E 首帧纪律+跨镜连续** / F 视觉规格 / G 真实尺度 / H 开场站位）、**已落地的本机补丁清单**、冲突清单。**导演层的设计要落地，看这份** |
| **`references/creative-interview.md`** | ⭐ **创作访谈**（v3.6.119 收 tygg）：项目决策之后、故事包之前的三组访谈（故事人物 / 摄影美术 / 声音制作）；正文三选项提问 + 自由补充/委托；结果回填 `build/creative_intent.md`。**解决「画幅定了但故事想要什么没问」** |
| **`references/user-approval-gates.md`** | ⭐ **用户确认门**（v3.6.119 收 tygg）：五个确认点（创作方案 / 剧本+分镜 / 资产图 / 分镜图 / 视频）、`build/approval_log.json` 记录格式、认可范围不扩大（认可剧本 ≠ 认可分镜）、认可后不追加 AI 复核。**与 `audit_*` 机器闸门分开：那是机器查，这是用户看** |
| **`references/story-engine.md`** | ⭐ **故事引擎 v2**（v3.6.34 全文校正）：起承转合 + Truby 七步 + 设计原则 + 幽灵 + 中段五组件 + 四角对立 + 力量平衡 + 道德论证链 + 剧集引擎（过程问题/故事雷区/记账式单元）+ 承诺回收 + 钩子四步 + 陆军短剧手法。配套 `audit_story.py`（schema_version=2；=3 时新字段变硬性） |
| **`references/script-doctor.md`** | ⭐ **剧本医生**（v3.6.34 全文校正）：审稿三步 + 六把刀 + 麦基五步 + 场景设计（目的/地点压力/动作优先/悬念延宕/细节/道具链/同场两遍）+ 对白 12 条 + 全文补充（动作性/三层/直给例外/三人戏/沉默/升级律）+ 对抗式审稿 |
| **`scripts/audit_pacing_profile.py`** | ⭐ **场次节奏合同审计**（v3.6.120）：`--ledger build/scene_ledger.json [--require] [--json]`。没声明 `pacing_profiles` → WARN；声明了则 `mode` 必填、枚举越界/`required_readability` 非列表/profile 非对象 → **FAIL**；声明了但匹配不到 scene → WARN；读不到文件 → exit 2。`project_profile.json` 写 `"pacing_profile_required": true` 时 run_gates 自动带 `--require`。规则见 `rhythm-plan.md §四-B` |
| **`scripts/plan_shots.py`** | ⭐ **配方派生镜头账本**（v3.6.103 收口）：`--rhythm-plan` 必填，内部重跑配方审计、核对场次账本 id，再写 `shot_ledger.json`；同时记录成片时长与 `generation_duration_seconds`。旧的 `--tier` / `--production-profile` 倒推入口已移除 |
| **`scripts/audit_shot_plan.py`** | ⭐ **镜头账本审计**（v3.6.36）：账本 vs 故事包 vs 逐镜意图 vs 生产稿，镜数/时长/密度对不上直接 FAIL |
| **`scripts/audit_pipeline_counts.py`** | ⭐ **跨层数量对账**（v3.6.103）：配方 → 场次 → 镜头 → 意图 → 脚本 → 提示词，逐层核对 `shot_id`；缺文件/坏 JSON 默认 FAIL，只有 A 模式 `--allow-missing` 才跳过「尚未生成」；同时核对生成时长与账本一致 |
| **`scripts/build_cut_plan.py`** | ⭐ **剪辑计划生成**（v3.6.103）：镜头账本 → `cut_map.json` + `apply_timeline` 设计稿；逐镜按成片目标写 `set_trim`，成片目标长于素材直接 FAIL |
| **`scripts/check_production_draft.py`** | ⛔ **生产稿硬闸门**（v3.6.104）：新项目必须有导演生产稿；总账/锚/走表/逐镜 exec/词库对齐缺一即拒，镜数须与镜头账本一致 |
| **`scripts/audit_prompt_provenance.py`** | ⛔ **提示词来源硬闸门**（v3.6.104）：`prompts.json` 必须带 `compile_prompts` 生成的来源指纹；手写、hash 变化、legacy、非 plain 锚点一律 FAIL |
| **`scripts/audit_prompt_subject.py`** | ⛔ **主体绑定硬闸门**（v3.6.105）：speaker 镜先写说话人、reaction 镜先写反应人、insert 镜不出现人物；同场景相邻提示词逐字相同或 `image_prompt` 缺文字抑制 → FAIL |
| **`references/time-budget.md`** | ⭐ **时间预算**（v3.6.37）：Toonflow 口径（4/3/2 字/秒、标点停顿、首尾 1s、动作 2–3s/拍）；超预算先砍内容，不许改语速 |
| **`references/workflow-overview.md`** | ⭐ **全流程总表（v3.6.39，开工先读）**：十步主流程 + 每步产物/硬闸门/不过怎么办、时长政策决策表、时长算法、镜头数四输入、硬/软/项目决策三级标准 |
| **`references/production-profiles.md`** | ⭐ **生产画像第二维**（v3.6.46）：`short_drama` / `commercial_tvc` / `animation` / `period_style` 四画像；与 archetype 正交；时长档位/提示词带宽/参考图/音频/宫格策略；`workflow_shape` 枚举；可借/不可借 |
| **`references/lib-tv-40-case-study.md`** | ⭐ **40 案例证据**（v3.6.46）：LibTV 103 个公开画布中选 40 个（四类各 10 个）的抓取方法、指标表、代表案例、模型栈、五条结论与数据局限 |
| **`references/lib-tv-corpus/`** | ⭐ **50 案例广度语料 + 103 全量索引**（v3.6.46）：`50-case-index.md` / `analysis50.md` / `analysis50.json` / `cases_meta_all.json`；原始画布 154MB 在 `<LIBLIB_EXPORT>\batch50\`，不进仓库 |
| **`references/lib-tv-298-patterns.md`** | ⭐ **298 案例吸收**（v3.6.51）：复制画布 Top200 + 点赞 Top200 的并集；**88% asset_driven / 8% script_driven**；换人模板（STORM）、asset_driven 短片、摄影参数块、按秒物理动作链；复制榜为主、点赞榜为辅。原始画布 346.6MB 在 `<LIBLIB_EXPORT>\top200\`，不进仓库 |
| **`references/duration-policy.md`** | ⭐ **时长政策**（v3.6.38）：story_first（按内容自然时长）vs platform_first（按平台硬上限）；先问“硬限制还是目标”，再让账本算镜头 |
| **`references/director-plan.md`** | ⭐ **导演规划账本**（v3.6.37）：逐场台词统计、情绪 0–10、表演依据、场间过渡；确认后才拆镜 |
| **`scripts/audit_director_plan.py`** | ⭐ **导演规划审计**（v3.6.37）：漏场、台词字数不符、情绪无变化、缺表演依据/过渡 → FAIL |
| **`scripts/audit_fidelity.py`** | ⭐ **忠实剧本审计**（v3.6.37）：源文 vs script_plan，台词逐字、说话人顺序、场次覆盖对不上 → FAIL |
| **`references/director-thinking.md`** | ⭐ **导演思维**（v3.6.31 新增）：五层决策链（价值转折→单一动作→观众想看→视觉对比→机位组接）、导演阐述、逐镜四问、机位-情绪、微表演、空间调度、AI 版质检。改编自 `分镜大师`（MIT）与 `分镜导演`，**只取判断语言、不照搬实拍规则**；配套 `scripts/audit_shot_intent.py` |
| **`references/director-screenwriting-playbook.md`** | ⭐ **导演+编剧操作手册**（v3.6.118）：吸收《诸神愚戏》67 镜全文、96 个公开画布 / 4710 条视频提示词、`screenwriting-pro`。编剧层（场景价值卡 / 对白=行动 / 短剧 3 秒钩子与 60–90 秒爆点）+ 导演层（逐镜四问 / 动作三拍 / 特写只拍一张脸 / 空镜动因 / 双人调度 / 转场语法）+ 提示词结构模板 + kongshou 前 4 镜案例诊断。**写剧本/分镜前必读** |
| **`references/shot-continuity.md`** | ⭐ **镜头衔接口径**（v3.6.66 新增）：空间/动作/信息三层；空间走位图 + 镜头表 + 道具账本；首帧锚 / 首尾帧接力 / 正反打 / 反应镜 / 插入镜 / 动接动；入出点与五种切法；逐对五查与常见病；**方位用锚点写、不写裸左右**（§2.1）；来源对照（`分镜大师` / `分镜导演` / `novel-storyboard` / `short-drama-edit` / LibTV 50 案例） |
| **`references/shot-rhythm.md`** | ⭐ **镜头节奏 / 切镜密度**（v3.6.95；v3.6.116 加 LibTV 67 镜实测）：LibTV《诸神愚戏》191s/67 镜/中位 3.0s/最长 4s、台词中位 4.0 字/秒；三档 `fast / standard / drama` preset；fast 档 2–4s 单镜、4:3:3 说话/反应/插入配方；storyboard 单镜上限与台词密度硬边界；`shots[]` 计划格式；ArcReel 拆 unit（4s 生成、剪辑裁到 2–4s）；配套硬闸门 `audit_shot_rhythm.py` |
| **`references/case-intake.md`** | ⭐ **案例吸收流程**（v3.6.96）：量化 → 对照已有校准 → 归因到具体层 → 落成闸门；样本登记格式；单条案例不许改全局阈值；验收标准是「旧项目能被新闸门复现问题」 |
| `references/arcreel-contract.md` | **ArcReel 契约**：场次/台词/画面描述/资产，每条附源码出处 |
| `references/duration-mapping.md` | 导演层时长带宽 → ArcReel 模型档位映射 |
| **`references/visual-taxonomy.md`** | ⭐ **视觉词表 12 维度 / 185 标签全中文速查**（v3.6.2 新增）—— 来自 `oip-visual-v2` 封闭分类体系，**每维标了该落 ArcReel 哪一列** + 每维该给几个标签（`min`–`max`，即"写多细"的量化口径）。含 13 个概念映射 + 5 个否定词 + **三条铁律**（索引词≠提示词：`cinematic` 是噪声）。原始 json 副本在 `references/taxonomy/` |
| **`references/prompt-writing-patterns.md`** | ⭐ **提示词写法总规范**（v3.6.25 合并重写，v3.6.24 初版）：① ArcReel **官方两段式 + 四层 + `composition` 三字段 + `video_prompt` + style 块 + `Avoid` + 枚举**（151/151 模板源码级）；② 与官方的 **P0/P1/P2 差距清单**；③ **12 维/185 标签转写 + 5 处文档遗漏**（9 个概念 must、childrens-book、must/should、composition 每组≤1、否定词 many-to-many）；④ **15 条 mood 可见信号 + 光线/镜头转写**；⑤ **39 张风格卡全盘点**（含影视用法）；⑥ **21,168 条全量语料统计**（中位 1,232 字符；材质 76.3% / 光线 80.1% / 空间 76.7% / 镜头 73.6% / 皮肤 69.7% / 空气 29.9%）+ 四套句式；⑦ 可复用模板 + 四层自检。**写 `scene` / `action` 前必读** |
| `references/visual-design.md` | **ArcReel 落地补充**：`style` 字段如何注入出图提示词、色彩脚本、服化道与光线跨镜连续性（摄影/运镜方法论在 vendor） |
| `references/sound-design.md` | **声音设计层**：对白/旁白/音效/配乐四轨；`narration_delivery`/`narration_voice`/`voice_style`；SFX 三层；BGM 登记 |
| `references/qc.md` | **ArcReel 落地补充**：四道闸 + 止损点纪律（评估方法论在 vendor）+ **§六 成片级审片/声音时间轴** |
| **`references/rework-drill.md`** | ⭐ **单镜返工实测手册**（v3.6.40）：stale 信号 `regeneration_required_ids`、无 force 不排、force 只重生一镜；含 v3 E1S01 实测记录与五个坑 |
| **`references/reference-video-mode.md`** | **另一条流水线** `generation_mode=reference_video`（`video_units` 骨架 / 两套时长档位 / `inspect_video_units` 看画面）。**2026-10-17 已端到端跑通**（`refvid-test`：2 个单元 E1U01/E1U02 均出片 + 时间线 `tl-a6166e59` 建成）；v3.6.12 的源码逐条核实 + 计划层实测仍然有效。§八-B 含**说话人绑定 / 口型归属**规则（v3.6.88）。开它仍按「先单集小样再批量」 |
| **`references/shoot-baseline.md`** | **开拍基准**：⭐ **风格互斥负面词表**（治「渲染成别的画风」，比只加「真人」锚词更进一步）/ 空间锚点卡模板 / 色温情绪曲线 / 场景调度图。**从虾评两份里摘出独有部分，原文已删** —— 见 `vendor/PROVENANCE.md` §一-B |
| `references/timeline-delivery.md` | **剪辑出口**：导演层转场/节奏设计 → `edit_timeline` 的 12 种操作与 19 种转场 |
| **`references/free-mode.md`** | **全免费模式（应急通道，2026-10-16 实测通过）**：绕过云端文本（手写 script_plan/prompt JSON）与云端 TTS（本地 wav 替掉 `versions/audio/`）。**含两个致命细节**：artifact key 的 base64 必须用**紧凑 JSON**（带空格会让整个 manifest 不可读）、`tts_basis_digest` 要**调容器内函数算**（不是文件 hash）。⚠️ 手改内部文件，**升级可能失效**，日常别用 |
| `scripts/check_contract.py` | 契约自检 |
| `scripts/fill_utterances.py` | 确定性补台词（踩坑 #2 的可靠通路） |
| `scripts/apply_timeline.py` | **剪辑出口落地**：设计稿 JSON → `edit_timeline` 原子提交 → 回读验证 |
| `scripts/build_instructions.py` | **注入点⑤ 落地**：从 `skill-bridge.md` 解析模板并拼装 `instructions`（自动查 4000 字符上限），可直接带着它调 `generate_script_plan` / `generate_episode_script`。**`--extra <文件>`** 追加**每片不同**的模板（典型是【模板 F · 视觉规格】，从 39 张风格卡里选 1 张填出来）——它不能像 A–E 那样硬编码，所以走文件 |
| **`scripts/compile_script_plan.py`** | ⭐ **本地分镜**（v3.6.6 新增，2026-10-16 实测通过）：把 v5.2 **导演生产稿**（固定标题的 markdown：总账/档案锚/走表/**逐镜块+exec**）**机械编译**成 ArcReel 的 `script_plan_normalized_script.json`。用档案锚把 `C1`/`S1`/`P1` 换成真名；`utterances` 从 `exec.dialogue`/`narration_vo` 拆；`source_text` 从 `covers`→总账。**只产出 JSON + 对账报告，不投递**。规避云端 `generate_script_plan`，且走**正式 API**（`open_draft`→`promote_draft`）升级不会坏 |
| **`scripts/compile_prompts.py`** | ⭐ **本地提示词**（v3.6.7 新增，2026-10-16 实测通过）：生产稿 `exec` 块 → ArcReel 的 `image_prompt{scene, composition{shot_type, lighting, ambiance}}` + `video_prompt{action, camera_motion, ambiance_audio}`。**两个中→英枚举映射是核心**（景别 9 个 / 运镜 16 个，写错 ArcReel 就拒收）；照明与氛围**按 [`visual-taxonomy.md`](references/visual-taxonomy.md) 末节转写表**来（写可观察事实、带 K 值、不写标签名）。复用 `compile_script_plan.py` 的生产稿解析。**只产出 JSON，不投递** |
| **`references/compiler-robustness.md`** | **编译器缺陷档案**（2026-10-17）：`compile_script_plan.py` / `compile_prompts.py` 的 5 个静默产错 + 2 个边界问题的复现、根因与修复记录；**已全部修复，保留作回归参考，不是待办清单** |
| **`scripts/check_templates.py`** | ⭐ **编译前硬闸门**（v3.6.14 新增，v3.6.15 修三处缺陷）：检查 A 表演 / B 运镜构图 / E 首帧连续 / G 真实尺度，有问题 **exit 1**。A 的**人物名单从「## 人物档案锚」动态解析**（不再硬编码角色名；判不出时按「疑似人物」多查）；G **只在人物与建筑/车辆/门窗同框时**要求 `scale`（室内纯人像不强制）；「物件/环境主体」按锚类型 + 人体部位词判定。`compile_prompts.py` 默认调用它，失败拒编译（旧稿兜底才用 `--skip-template-check`） |
| **`scripts/make_voice.py`** | ⭐ **本地旁白**（v3.6.5 新增，2026-10-16 实测通过）：WanGP **IndexTTS 2.5** 用**参考音色**念文本 → 自动转 **24kHz/单声道/pcm_s16le**。**9–10 秒/句**，中文 + **情感标签**（`[sadness]` 等 8 种）+ 语速控制 + 音色克隆。参考音色直接用项目里已有的云端旁白（`{项目}/audio/segment_*.wav`），**切换后音色不跳**。接入见 `free-mode.md` §2.0 |
| **`scripts/taxonomy_lookup.py`** | ⭐ **写稿查词**（v3.6.19 新增）：185 标签 + **别名表 95+ 条** + 否定词表 + **概念映射 13 个**，四层查词。`--dim 光线/构图/镜头/色彩/氛围/场景/主体/人物特征/质量标记` 列某维词表、`--dims` 列全部 12 维。**写稿前先查它**，再填「## 词库对齐」节 |
| **`scripts/check_badframes.py`** | ⭐ **成片坏帧检测**（v3.6.18 新增）：按切点抽前后帧比平均亮度，差 >20 报「逐帧查看」。`--cuts 3.5,8.2,...`。只报告不阻断 |
| **`scripts/audit_artifacts.py`** | ⭐ **生成前产物审计**（v3.6.27 新增，硬闸门）：时长方差/台词下界、scene 静态（action 泄漏）、video `Avoid`、segment_break 与场景切换、资产提示词细节与画幅。**开生成前必须 exit 0**；旧项目 v1 实测抓出 30+ FAIL，新项目 v2 实测通过 |
| **`scripts/audit_episode_cut.py`** | ⭐ **成片级审片**（v3.6.40 新增，硬闸门）：镜头顺序/总时长、首 3 秒钩子、信息断供（>15s WARN / >30s FAIL）、台词容量、场次切换、结尾钩子；支持 `--cut-map` 与 `--video` 实测。**计划版先跑，剪辑后复跑** |
| **`scripts/check_project_profile.py`** | ⭐ **项目原型校验**（v3.6.44 新增，v3.6.46 加画像）：`build/project_profile.json` 的 archetype/画幅/时长/必产字段；v3.6.46 还校验可选 `production_profile` / `workflow_shape` 及 archetype 一致性；`--stage pre-generate` 还查文件是否存在。**不过在 ⓪ 之前** |
| **`scripts/audit_production_profile.py`** | ⭐ **生产画像证据审计**（v3.6.46 新增，生成前）：画像 vs 单镜时长/提示词长度/参考图/音频/宫格/workflow_shape；观察性带宽只 WARN，矛盾配置才 FAIL |
| **`references/asset-card-style.md`** | ⭐ **资产卡风格系统**（v3.6.48；v3.6.49 加多视角实测；v3.6.122 加 §六-D）：LibTV 结构化小传（6/5/4 维）+ 四视图/2×2 场景/3×2 道具版式；**ArcReel 自带 layout/guard，版式长句不能塞进 description**；含本机多视角实测结论（9:16、短 layout、完整描述、不对称道具四个条件）与好/坏示例；**§六-C 身份 vs 变体决策表**（v3.6.88）；**§六-D 资产库多视角 vs 视频参考单视角**（7 个项目实锤 + 场景拆分法） |
| **`scripts/audit_asset_cards.py`** | ⭐ **资产卡审计**（v3.6.48；v3.6.50 加角色衍生）：角色/场景/道具 description 的必填维度；缺核心维度 FAIL、缺建议维度 WARN；**角色 `derivatives` 也会审**（空描述 FAIL，与本体相同/看不出变化/重写完整小传 WARN）；版式词重复、场景人物词、文字道具、真人锚缺失单独告警；`--strict` 把 WARN 升 FAIL，`--require-sheet` 查生成后文件 |
| **`references/recipe-library/shot_recipes.json`** | ⭐ **可套用配方库**（v3.6.52；v3.6.54 扩到 32；v3.6.56 扩到 56；v3.6.57 扩到 77；v3.6.58 扩到 103）：**62 个镜头**（原 48 + 食物特写/运动跟拍/舞台全景/监控视角/手机自拍/访谈双机位/开箱手部/前后对比/烹饪过程/宠物视角/旅拍大景/时间冻结/屏录操作/产品对比）+ **22 个资产**（原 15 + 食物/发型/首饰手部/宠物/乐器/家具/妆容）+ STORM 换人 + **18 个工作流**（原 13 + 分屏合成/素材混剪/配音对位/批量重跑/AB选版）；每个配方带 `when` / 时长 / 景别 / 动作链 / 参数化模板 / 所需资产 |
| **`scripts/recipe_lookup.py`** | ⭐ **配方查询**（v3.6.52；v3.6.61 查三层）：`--tag 近景` / `--query 反转` / `--id shot_close_reversal` / `--list`；`--layer atomic\|combo\|project` 过滤；输出会标层与节拍/步骤 |
| **`scripts/recipe_apply.py`** | ⭐ **配方填充**（v3.6.52）：`--id <配方> --vars-file vars.json [--field action]`；缺变量会列出缺失项；直接输出可用的 prompt 片段 |
| **`scripts/recipe_expand.py`** | ⭐ **配方接入编译**（v3.6.54；v3.6.55 修时间线）：生产稿 exec 里写 `recipe：<id>` + `recipe_vars：k=v；…`，自动替换 `action：` **并改写「镜头内部时间线」的「动作/画面」列**（否则会被 compile_prompts 静默覆盖）；时间码对不上 / 缺变量直接报错 |
| **`references/recipe-library/combo_recipes.json`** | ⭐ **组合配方**（v3.6.55；v3.6.56 扩到 12；v3.6.57 扩到 19）：原 12 个 + 误会→解释 / 谈判拉扯 / 审问 / 告白摊牌 / 离别 / 时间流逝蒙太奇 / 平行剪辑；每个用 `beats` 引用原子配方 + 时长 |
| **`references/recipe-library/project_recipes.json`** | ⭐ **项目配方**（v3.6.55；v3.6.56 扩到 8；v3.6.57 扩到 12）：原 8 条 + 对话剧 / 悬疑 / 喜剧 / 恐怖惊悚；含 `workflow` 步骤与 `gates` |
| **`references/recipe-library/README.md`** | ⭐ **配方库说明书**（v3.6.55）：三层配方（原子/组合/项目）、查→套→展开→一键编译用法、新增配方 schema、边界（不抄原句 / ArcReel 不是 v2v / 超分擦除对口型不假装支持） |
| **`scripts/audit_recipes.py`** | ⭐ **配方库校验**（v3.6.55）：id 唯一 / 必填字段 / `{{变量}}` 空占位或未闭合 / 至少一个可用输出 / 组合 `beats` 引用真实存在；`required_assets` 前缀匹配；有 FAIL → exit 1 |
| **`scripts/audit_recipe_usage.py`** | ⭐ **配方使用审计**（v3.6.59；v3.6.60/61 收紧；v3.6.123 防绕过，硬闸门）：每个镜头必须二选一——`recipe：<id>` + `recipe_vars`，或 `recipe：none` + `recipe_none_reason`；只认带 `template.action` 的镜头配方；组合/项目配方、缺 `action：` 行、多行 recipe、假 id、缺变量、理由太笼统、动作超本镜时长 → FAIL；**同一 none 理由重复 ≥3 次 → FAIL；none 占比 >50%（镜头数 ≥4）→ WARN**；`--project <目录>` 还查角色/道具/场景是否已登记；变量优先用 `｜` |
| **`references/recipe-library/recipe-status.json`** | ⭐ **配方验证状态**（v3.6.62）：`verified` 列表 = 至少实填/编译过的配方；其余为未验证。`audit_recipes.py` 与 `recipe_lookup.py` 都会读它 |
| **`scripts/recipe_suggest.py`** | ⭐ **配方推荐器**（v3.6.62；v3.6.65 加中文分词）：`--text "两人隔案对峙" [--layer atomic\|combo\|project\|all] [--project <目录>] [--duration 6] [--top 3]`；按标签/同义词/最长匹配分词/bigram 打分，按项目资产和镜头时长过滤，输出 Top N + 理由，**不自动改稿** |
| **`scripts/recipe_plan.py`** | ⭐ **组合/项目配方展开**（v3.6.63；v3.6.65 加骨架）：`--id combo_face_slap [--emit-draft build/ep1-骨架.md --prefix E1S]` / `--id project_period_emotion`；规划稿之外可输出**生产稿骨架**（recipe 已写好、变量待填，填完才能编译）；骨架**不含「镜头内部时间线」**，表演节拍审计前要补 |
| **`scripts/render_asset_card.py`** | ⭐ **资产卡渲染/写入**（v3.6.63；v3.6.65 加 `--apply`）：`--id asset_character_six --name 沈昭 --category character --vars-file vars.json [--project <目录> --apply]`；默认只打印草稿，`--apply` 才写 `project.json`（先备份，只改 description）。**直写文件不是 ArcReel patch 接口；容器在跑时先停容器，避免并发覆盖** |
| **`scripts/self_test_recipes.py`** | ⭐ **配方自测**（v3.6.63；v3.6.65 跑真实展开器）：id 唯一/必填/占位符/组合引用/status 引用；再用 dummy 变量实跑 `recipe_expand`（含「镜头内部时间线」同步）；`--no-expand` 退回静态；不跑媒体 |
| **`scripts/mark_recipe_verified.py`** | ⭐ **标记已验证**（v3.6.63）：`--id shot_x,shot_y --note "项目/镜头/结果"`；`run_videos.py` 会读 `recipe_usage.json` 自动调用。**自动标记只代表出片任务成功，不代表画面正确**（错人/烧字也会被标） |
| **`scripts/audit_reference_budget.py`** | ⭐ **参考图预算闸门**（v3.6.60，硬闸门）：每镜参考图 ≤ 5；默认从 `prompts.json` 的 `@[锚点]` 估算，也可用 `--manifest`；超限 → exit 1 |
| **`scripts/audit_asset_layout.py`** | ⛔ **资产图布局闸门**（v3.6.108）：`scenes/`/`props/` 检出多格拼图 → FAIL（H3 会把它当第一帧）；`characters/` 多格默认放行；支持 `--waive` |
| **`scripts/audit_asset_names.py`** | ⛔ **资产名撞名闸门**（v3.6.108）：场景名含角色名 → FAIL；reference_video 的 `<d>` 台词里出现资产名 → FAIL；storyboard 只 WARN |
| **`scripts/workflow_status.py`** | ⭐ **唯一状态机入口**（v3.6.109，只读）：调 `get_workflow_plan` → 落盘 `build/workflow_plan.json` → 打印 `status.operations` / `steps[].state` / `next_action` / `requested_ids` / `blockers`；读 `build/workflow_skips.json` 标注「本地替代」的步骤。**不提交生成、不改服务器**；`blockers` 非空 exit 1，RPC/结构错误 exit 2 |
| **`scripts/arcreel_tools.py`** | ⭐ **官方 MCP 工具薄封装**（v3.6.110；v3.6.111 扩只读/剧本编辑；v3.6.112 接生成类）：只读 `caps` / `files` / `read-file` / `source` / `source-files` / `script` / `script-plan` / `project` / `batch` / `pending-assets` / `prompt-preview` / `timelines` / `timeline` / `revisions` / `bgm` / `preview-videos`；写命令（需 `--yes`）`create-timeline` / `edit-timeline` / `render` / `jianying` / `restore` / `rename-timeline` / `rename-asset` / `merge-asset`（默认 dry-run）/ `patch-project` / `patch-script`（官方原子改剧本，带 revision）/ `patch-meta` / `edit-source` / `cancel-batch`；**付费生成** `generate-assets` / `generate-storyboards` / `generate-videos` / `generate-grid`（默认只预览，`--apply` 才生成）/ `split-grids` / `edit-images`；**规划/草稿/修复** `open-draft` / `patch-draft` / `promote-draft` / `discard-draft` / `confirm-review` / `complete-rebuild` / `reset-planning` / `retry-migration`（均需 `--yes`；`generate_narration_audio` 与 `plan_episodes` 按云端文本红线不接）。**只转发，不另记账** |
| **`scripts/review_footage.py`** | ⭐ **素材审片薄封装**（v3.6.110，只读）：调 `inspect_video_units`，打印每单元时长/镜头/CUT/BLACK/FREEZE/版本候选与联系表路径；BLACK/FREEZE 默认 WARN，`--strict` 才 FAIL；写 `build/footage_review.json` |
| **`scripts/timeline_to_cut_map.py`** | ⭐ **官方时间线 → cut_map**（v3.6.111，只读）：调 `read_timeline`，按播放顺序摊平成 `audit_episode_cut` 认识的 cut_map；同 unit 相邻多段合并，不相邻 → FAIL；`--ledger` 对账缺镜/多镜/顺序；成片交付前的 cut_map 必须用它，不用账本另算 |
| **`scripts/audit_reference_units.py`** | ⭐ **reference_video 单元预检**（v3.6.79，硬闸门）：提交前查同 unit 混角色台词+画外音、说话人未登记、视觉参考图 >5、引用未登记资产、时长不在 4–15s；自动读 `drafts/episode_1/script_plan_reference_units.json` 或正式脚本 `video_units`；有 FAIL → exit 1 |
| **`scripts/pre_storyboard_gate.py`** | ⭐ **分镜生成前统一闸门**（v3.6.64，硬闸门）：一条命令查「每镜 `image_prompt.scene` 非空 + 参考图 ≤5 + script_plan 的 scene_id 全部有 prompt」；`--units` 只查单镜，`--json` 出报告；有 FAIL → exit 1 |
| **`scripts/compile_with_recipes.py`** | ⭐ **配方一键编译**（v3.6.55；v3.6.65 写对照表）：展开配方 → `compile_script_plan.py` → `compile_prompts.py` 全链路；展开稿落 `build/ep1-expanded.md`，并写 `build/recipe_usage.json`（镜头→配方，供出片后自动标验证） |
| **`references/production-control-loop.md`** | ⭐ **生产控制回路**（v3.6.47）：计划→资产像素→分镜像素→文字风险→车道→视频→视频像素→剪辑→时间校准；每道闸的命令、产物、判据、不过怎么办；像素 review 的 `pass/fail/waived` 规则 |
| **`scripts/audit_pixel_acceptance.py`** | ⭐ **像素层验收闸门**（v3.6.47；v3.6.61 加全帧扫描）：`--stage asset\|storyboard\|video`；扫描文件/画幅/亮度/底部 + 全画面文字样纹理/原生音轨；视频加 `--scan-fps 2` 可全帧扫（默认只抽 5 帧）；强制 `build/pixel_review/pixel_review_<stage>.json` 逐条 `pass\|fail\|waived`，未审完 exit 1 |
| **`scripts/audit_video_subtitles.py`** | ⭐ **画面字幕硬闸门**（v3.6.79；v3.6.81 修误报）：扫 `reference_videos/` 或 `videos/` 的底部 50% + 中部带，只数“同一基线的字块簇”（像素 + 数量双阈值），避免把散落白灯拼成字幕；检出 → exit 1，写 `build/video_subtitle_report.json`。**极短字幕（2–3 字）默认可能漏检，严格模式加 `--min-components 2 --min-pixels 800`**（4s 干净片默认 PASS、2 字合成字幕严格 FAIL）。**所有生成视频交付前必须 exit 0；保留原生对白音轨，不许用事后擦除替代重生成。** |
| **`scripts/audit_reference_dialogue.py`** | ⭐ **原生对白保留闸门**（v3.6.80 新增）：用本地 Whisper 转写每个 unit 的音轨，与 `script_plan` 的 `dialogue[]` 做字符召回（默认 ≥50%）；无音轨/转写为空/召回不足 → exit 1，写 `build/reference_dialogue_report.json`。补“画面没字幕但也没说话声”的盲区；4s 正例 88% PASS，旧 visual-only 负例 5% FAIL。 |
| **`scripts/audit_reference_opening.py`** | ⭐ **开头参考图闪帧闸门**（v3.6.82 新增）：抽开头 1 秒（5fps），算近白低饱和像素占比；峰值 ≥45% → exit 1，写 `build/reference_opening_report.json`。专抓 H3 Ref2VA 把角色九宫格/资产 sheet 当视频开头的 0.5 秒闪帧；v3 实测 47.9% FAIL，干净片 1.5% PASS。 |
| **`scripts/check_video_risks.py`** | ⭐ **视频文字烧录风险预检**（v3.6.47 新增）：按台词动词/文字道具/长 action/时间码/缺负向约束/参考图/时长打分；high 先试片。v4 实测 high 3（E1S10/18/19），命中实际烧字镜 |
| **`scripts/plan_video_lanes.py`** | ⭐ **逐镜生产车道**（v3.6.47 新增）：`image_to_video` / `image_chain` / `draft_final` / `multi_version` / `text_to_video`；输出 `build/video_lanes.json` 的 variants/draft_first，供 `run_videos.py` 读取 |
| **`scripts/calibrate_timing.py`** | ⭐ **时间校准**（v3.6.47 新增）：从 `video_run_report.json` 的 `elapsed_seconds` / `duration_seconds` 算真实「分钟/视频秒」，写 `build/timing_calibration.json`；v4 实测 3.60，旧估值 1.25 差 2.9 倍 |
| **`scripts/estimate_cost.py`** | ⭐ **成本/耗时估算**（v3.6.65 新增，只读）：`--script-plan build/script_plan.json [--calibration …] [--project <目录>] [--minutes-per-image 2] [--rates rates.json]`；汇总镜头数/秒数、待生成资产、图片数、视频 ETA、可选云端成本；不提交任务。图片耗时必须给 `--minutes-per-image`，重试/多版本/返工不计入 |
| **`scripts/audit_constraints.py`** | ⭐ **约束块审计**（v3.6.44 新增，硬闸门）：生产稿声明的 constraint profile，对应短语必须进 `image_prompt.scene` / `video_prompt.action` |
| **`scripts/constraint_profiles.py`** | 约束块单一真相源（九个 profile 的短语）；`compile_prompts.py` 与 `audit_constraints.py` 共用 |
| **`scripts/audit_performance_beats.py`** | ⭐ **表演节拍审计**（v3.6.41 新增，硬闸门）：解析生产稿「镜头内部时间线」，查覆盖/空档/重叠、节拍数量、可见物理动作、单拍长度、对话镜反应拍 |
| **`scripts/audit_identity_locks.py`** | ⭐ **角色一致性审计**（v3.6.41 新增，硬闸门）：提示词层查参考锚 + 服装锁面；图像层查人物肤色存在性与同场光色漂移 |
| **`scripts/audit_visual_variety.py`** | ⭐ **视觉多样性审计**（v3.6.41 新增，硬闸门）：景别/运镜分布、连续重复、特写占比、远景覆盖、同场色温跨度 |
| **`scripts/audit_audio_timing.py`** | ⭐ **声音时间轴审计**（v3.6.40 新增，硬闸门；v3.6.109 去音色绑定）：台词估算/实际 TTS 时长 vs 镜头时长、缺 TTS、跨镜断句、BGM 覆盖、长静默。**TTS 后、渲染前必须 exit 0**。音色绑定/音频版本以 ArcReel speech composition 为准，本地不另建账 |
| **`scripts/audit_story.py`** | ⭐ **故事引擎审计**（v3.6.31 新增，硬闸门）：故事圣经 / 节拍价值变化 / 主角主动动作 / 因果标记 / 反派动作占比 / 新信息 / 设置回收 / 场景卡信息通道 / 总时长。**有 FAIL 不许进导演层与编译**。格式见 `references/story-engine.md` |
| **`scripts/audit_shot_intent.py`** | ⭐ **逐镜意图审计**（v3.6.31 新增，硬闸门；v3.6.45 加 reference_plan；v3.6.118 加质量闸门）：每个镜头必须回答戏剧问题 / 为什么这个机位 / 变了什么 / 观众感觉；**`why_this_shot`/`change`/`dramatic_question` 跨镜逐字复读 → FAIL**；**动作镜 `start_pose=end_pose` → FAIL**；空镜/插入 `start=end` 且 change 没写运镜/新信息 → FAIL。`--strict-reference` 校验参考强度与 refs，`--shot-ledger` 用镜头类型判断动作变化，`--prompts` 核对参考进提示词。格式见 `references/director-thinking.md` 与 `references/director-screenwriting-playbook.md` |
| **`scripts/video_versions.py`** | ⭐ **视频版本清单/选版**（v3.6.45 新增）：读 `<项目>/versions/versions.json`，列全部/关键镜/指定镜的版本、时长、prompt 首行；`--select unit=version` 调 MCP `select_video_version`。配合 `references/draft-final.md` |
| **`scripts/audit_continuity.py`** | ⭐ **镜头衔接审计**（v3.6.32 新增，硬闸门）：相邻两镜的轴线 / 反打视线 / 运动方向 / 动作匹配 / 道具手位 / 主光方向 / 30° 规则 / 转场值。越轴无理由、反打同向、动作匹配缺失 → FAIL。字段见 `references/director-thinking.md §六-B`；完整方法与逐对五查见 `references/shot-continuity.md` |
| **`scripts/audit_shot_rhythm.py`** | ⭐ **镜头节奏审计**（v3.6.95 新增；v3.6.116 补 storyboard）：按 preset 查 units[] 或 scenes[]；storyboard 用 `--shot-ledger` 的成片时长查单镜上限、**台词密度**、每 10 秒反应/插入镜；**13s 一镜到底 / 10 字配 3.75s（2.7 字/秒）都会 FAIL**。规则见 `references/shot-rhythm.md` |
| **`scripts/audit_cut_design.py`** | ⭐ **切点设计审计**（v3.6.116 新增，硬闸门）：生产稿每镜的「画面意图 / 剪辑动机」不得逐字复读；通用套话 WARN；同场硬切必须写切点载体。规则见 `references/shot-continuity.md §4.6` |
| **`scripts/analyze_reference_video.py`** | ⭐ **案例视频拆解器**（v3.6.96 新增）：ffmpeg 切镜点 + 逐镜时长 + 中位/≤2.5s 占比/每 100s 镜头数 + YuNet 有脸/无脸镜头 + 中点帧联络表 + 建议 preset；`--transcribe` 可加 Whisper 分段。输出 `case_analysis.json/md`、`shots.csv`、`contact_sheet.jpg`。流程见 `references/case-intake.md` |
| **`scripts/audit_character_count.py`** | ⭐ **画面人数闸门**（v3.6.97 新增）：按 unit 出场角色数逐帧数人脸，超过即 FAIL（同一角色被复制/多余路人）。**尽力而为**：侧脸/背身会漏检，必须同时人工看联络表。接进 `run_gates.py` deliver 阶段 |
| **`scripts/compile_h3_prompt.py`** | ⭐ **镜头表 → 契约文本编译器**（v3.6.99 新增）：以 `shot_design_v2.json` 的 `shots[]` 为唯一真相源，写 `【镜头N|时长】`、`CAST: @[角色]=(S1)…`、跨镜台词 `<scenetrans>`、时长超 unit 自动压缩、删“说话人同时闭嘴”矛盾句；旧散文 unit 跳过 |
| **`scripts/audit_h3_prompt.py`** | ⭐ **H3 提示词契约闸门**（v3.6.90 新增；v3.6.99 扩七项 + `--rendered`）：镜头时间码/序号/时长合计、CAST 与 (Sx) 一一对应、每镜景别+运镜、说话人绑定、冻结负向句；`--rendered` 真跑 ArcReel 三段论 + shim 六段式，查 `<d>` 外无中文、`[Shot N] At MM:SS.mmm` 递增、speaker ID 稳定；`--shim` 可指定 shim 路径（默认读 `SHIM_PATH`） |
| **`scripts/audit_reference_cut.py`** | **reference_video 成片容量审计**（v3.6.79；v3.6.121 改编号口径）：unit_id **接受 `E1U1` / `E1U01` 两种**（未零填充只 WARN，跳号/重复才 FAIL）、总时长 vs `episode_target_duration`、每个 unit 的台词量按字/秒能否装进该 unit；`duration_seconds` 必须整数（`8.0` WARN、`8.5` FAIL） |
| **`scripts/audit_reference_fidelity.py`** | **reference_video 台词忠实审计**（v3.6.79）：`source_text` 必须是源文逐字子串；`@[角色]{台词}` 必须按顺序出现在 `source_text` 里；正文不得多出源文之外的句子 |
| **`scripts/shim_preflight.py`** | ⭐ **提交生成前的 shim 自检**（v3.6.28 新增）：查 `/health`、端口归属、**state/jobs 里的在途任务数**、WanGP 解释器能否 `import diffusers`。**每次 `generate_assets` / `generate_storyboards` / `generate_videos` 前先跑**；批次在跑时尽量别重启（见踩坑 #40） |
| **`scripts/run_videos.py`** | ⭐ **整集视频逐条生成器**（v3.6.30 新增；v3.6.47 接控制回路）：自动跳过已有成片、**一次只提交 1 个镜头**、按 `versions.json` 断点续跑、失败读数据库 `tasks.error_message`、自动把轮询超时调到 10800 秒。v3.6.47 增加 `--risk-policy block\|test\|allow`、读 `video_lanes.json` 的 variants、`force` 追加版本、每条记录 `elapsed_seconds`/`duration_seconds`/`native_audio`、按校准文件估 ETA；v3.6.63 生成前自动跑 `audit_reference_budget.py`，超 5 张拒跑；v3.6.65 出片成功后读 `recipe_usage.json` 自动标配方已验证（`--no-auto-verify` 可关） |
| **`scripts/audit_asset_review.py`** | ⭐ **资产签收 + 证件道具无脸契约**（v3.6.70 新增，v3.6.71 加人脸检测/HTML）：`--init-signoff` 出模板 → 人工逐张看图 → `reviewed/identity_ok=true`；`--emit-review` 出 md、`--emit-html` 出带缩略图清单。YuNet 检测道具图人脸（检测到 = FAIL）；证件类道具必须写归属角色 + 「不出现可辨认人脸」+ 负向词。`--no-face-check` 可关 |
| **`scripts/erase_text.py`** | ⭐ **事后擦烧字**（v3.6.71；v3.6.72 增强）：`--box x:y:w:h`（可重复给多个）或 `--auto-bottom`（`--bottom-pct` / `--width-pct` / `--pad` 可调）；`--preview out.png` 先看红框位置；`--mode delogo\|blur\|cover`。本地没有 subtitle-eraser，只能近似盖住；能重生成就别用 |
| **`scripts/separate_vocals.py`** | ⭐ **人声/环境声分离**（v3.6.70 新增）：`--video <mp4> --remux` 产出去人声版；依赖 `audio-separator`（本机 WanGP venv，脚本自动切），首次运行下载 Roformer 模型。专治 H3 把台词合成进原生音轨 |
| **`scripts/run_gates.py`** | ⭐ **体检工具 + 缺口表**（v3.6.69；v3.6.71–72 增强；v3.6.109 降级定位）：**只跑检查，不代表流程顺序**；按 `plan / compile / generate / deliver` 分组跑 **`--list` 列出的全部自动闸门（当前 30 道）+ 4 项人工验收**，默认遇 FAIL 停；数量以 `--list` 为准。**FAIL 时额外打印「修哪层」归因**（上游内容 / 编译 / 生成输入 / 重生成 / 剪辑 / 人工），并写进 `--json` 与 `--emit-md`。**B 模式缺输入 = FAIL；`--mode A` 才降级为 SKIP 并列明**。`--check-reviews` 把人工验收也变成 pass/fail；`--emit-md` 出缺口表 +「镜头 × 状态」+ 成本估算；`--only story,continuity` 只跑指定闸门；通过结果按输入 hash 缓存在 `build/gate_cache.json`（`--no-cache` 关闭）。 |
| **`scripts/set_end_frames.py`** | ⭐ **批量设尾帧**（v3.6.68 接线，此前是孤儿脚本）：第 i 镜尾帧 = 第 i+1 镜分镜图（`--source-mode next-first\|self`），走 REST `/shots/{id}/end-frame/select`；支持 `--only E1S01,E1S02` / `--dry-run`。**先 dry-run 核对再真设；设完 `generate_videos(force=True)` 才生效**。配合 `references/shot-continuity.md §3.2` 首尾帧接力 |
| **`scripts/project_ops.py`** | ⭐ **暂停/恢复/状态检查**（v3.6.42 新增）：`status` / `pause` / `resume`；暂停会取消排队、停 shim、把 running 落 failed，**写库前强制停 ArcReel 容器**。用法见 [`references/ops-runbook.md`](references/ops-runbook.md) |
| **`references/ops-runbook.md`** | ⭐ **暂停/恢复 runbook**（v3.6.42）：三个硬事实、僵尸任务处理、数据库写坏后的恢复、恢复自检清单 |
| **`references/static-sweep.md`** | ⭐ **静态扫底清单**（v3.6.78）：改完 skill 一次跑完 F/E9、bugbear、参数接线、密钥、危险写法、孤儿/死链、空转检查；**不要挤牙膏式修** |

#### ⛔ 脚本使用边界（何时不该跑）

工具说明只写用法容易误跑。以下是会花钱、写库、改项目或产生错误结论的脚本边界；**只读脚本（`estimate_cost.py`、`video_versions.py` 不带 `--select`、`recipe_lookup.py`、`recipe_suggest.py`、`taxonomy_lookup.py`、不带写参的 `audit_*`）可随时跑**。

| 脚本 | 不该跑的情形 |
|---|---|
| `shim_preflight.py` | 不是「不该跑」，而是**每次生成前都该跑**；`--require-idle` 用于确认没有在途任务 |
| `run_videos.py` | 没有先过 shim 自检；high 风险镜没有试片（默认 `block` 会拒跑，别用 `--risk-policy allow` 绕过）；参考图 >5（会自动拒，别加 `--skip-reference-budget`）；shim 已有在途批次时不要并行起第二条 |
| `make_bgm.py` / `make_voice.py` | shim 不空闲时不要跑（脚本会起自己的 WanGP 会话）；必须用 WanGP 自己的解释器，系统 Python 缺依赖 |
| `apply_timeline.py` | 没有 `--dry-run` 核对「片段 ↔ 场景」映射前不要真提交；提交必须基于当前 `base_revision`，遇 `concurrent_revisions` 要重读时间线再改 |
| `erase_text.py` | 不能当交付方案；能改生成写法或重生成就必须重生成，它只是最后手段 |
| `separate_vocals.py` | 单声道音轨不要跑（脚本会拒绝）；`--fallback center` 只是降级，不是正常路径 |
| `set_end_frames.py` | 没有 `--dry-run` 核对前不要设；设完必须 `generate_videos(force=True)` 才生效；最后一镜默认跳过 |
| `render_asset_card.py --apply` | 容器在跑时不要写（直写 `project.json`，有并发覆盖风险）；不带 `--apply` 只打印草稿 |
| `project_ops.py` | 没有 `--db` 真实路径不要猜；`pause` 会取消排队并停 shim，不要用在正常批次中途 |
| `video_versions.py --select` | 会改 current 版本；先用 `--json` / `--report` 只读核对，再显式切 |
| `fill_utterances.py` | 本地编译路径不需要（`compile_script_plan.py` 已填好 utterances）；只在云端路径补 |
| `compile_with_recipes.py` | 配方缺变量 / 时间码超出本镜时长会在展开时报错；不要用 `--allow-missing-recipes` 绕过 |
| `audit_asset_review.py` | 资产图未生成时跑没有意义；签收必须人工看图，不能把模板直接改成 true；`--refresh-hashes` 只刷指纹，不作签收 |
| `run_gates.py` | 输入变了不要拿旧缓存结论（加 `--no-cache`）；`--keep-going` 只在需要一次看全缺口时用，默认遇 FAIL 停 |

### ⚠️ 两个导演层怎么分工（有同名文件，别混）

`v52/` 与 `vendor/director-screenwriter-master/` **不冲突，是两层**。已逐份比对过：

| | `v52/`（340K，18 份） | `vendor/director-screenwriter-master/`（193K，9 份） |
|---|---|---|
| **管什么** | **怎么拍**：镜头语言、剪辑语法、节奏、转场、连续性 | **拍什么、值不值得拍**：立项、评估、优化、改编 |
| **独有内容** | 11 步决策骨架 + `shot-language` / `lens-movement` / `visual-grammar` / `cutting-grammar` / `transitions` / `scene-rhythm` / `continuity-chain` / `emotion-action` / `clip-mapping` / `decomposition` / `concept-design` / `genre` / `ai-feasibility` | `eval-system`（95KB 评估体系）/ `script-evaluation` / `story-optimization` / `story-to-script` / `topic-selection` / `ip-submission` / `director-thinking` |
| **用在哪一步** | SOP ① 导演层 | SOP ⓪ 编剧层（立项/优化）+ ⑧ 质检（评估） |

> ⚠️ **两边都有一个叫 `director-styles.md` 的文件，但不是一回事**：
> - `v52/director-styles.md`（28KB）= **18 位真实导演的镜头语言**（希区柯克 / 芬奇 / 诺兰 / 王家卫…）→ 选**镜头语汇**时读
> - `vendor/.../director-styles.md`（12KB）= **9 种短剧风格流派**（卡点爽感流 / 悬疑压迫流 / 都市写实流…）+ 按题材速查表 → 定**全剧调性**时读

### 五层接线表

| 层 | 管什么 | 对应文件 | 位置 |
|---|---|---|---|
| **编剧层** | 讲什么、讲没讲清 | `vendor/screenwriting-pro/`、`vendor/richaro-scriptwriter-0715/` | SKILL.md ⓪ / ②-B |
| **导演层** | 怎么拍 | `v52/`、`vendor/director-screenwriter-master/reference/director-thinking.md` | SKILL.md ① |
| **设计层** | 长什么样、听起来什么样、演得像不像活人 | `vendor/emotion-performance-director/`、`vendor/top-photography-master/`、`vendor/cinematic-camera-script/`、**`visual-taxonomy.md`（12 维度词表）**、`visual-design.md`、`sound-design.md`、`shoot-baseline.md` §六（**选风格四问**）、`vendor/img-gen-taste-cards/`（**39 张风格卡**）、🔗 `img-gen-prompts`（**视觉参考检索**） | SKILL.md ② |
| **契约层** | 怎么喂 ArcReel | `arcreel-contract.md`、`duration-mapping.md` | SKILL.md ② |
| **品控层** | 拦住问题、设计有没有落到成片 | `vendor/director-screenwriter-master/reference/eval-system.md`、`vendor/ai-video-industrial-gen/`、`qc.md`、`timeline-delivery.md` | SKILL.md ⑧ / ⑨ |

> **为什么要 vendor 而不自己写**：用户原话——「自己写的没用啊，我要的是人家的 skill 加进去」。
> 自己闭门造车会漏掉整层东西，且没有行业验证。
> 但**收录 ≠ 能用**：每份 vendor 文件都必须在上面两张表里出现，并挂到 SOP 的对应步骤，否则**下一轮执行时不会被加载**（实测踩过这个坑）。

---

## 版本

当前 **v3.6.125**（2026-11-05）。最近版本（完整历史见 `references/changelog.md`）：

- v3.6.125 **ArcReel 启动加速（本机补丁）**：
  - 实测容器 restart → health **64–68 秒**；逐段计时定位到两处阻塞：`cleanup_stale_backups` **51 秒**、`sync_all_agent_profiles` **8 秒**。
  - `deploy/local-patches/app.py`（基于容器内版本）把这两处改成 `asyncio.create_task` 后台执行；两者幂等，完成后再写日志。
  - 效果：restart → health **4.7 秒**；`docker compose up --force-recreate`（含依赖同步）25.8 秒。
  - 试过 `uv run --no-sync` 和关闭 `ARCREEL_SDK_SESSION_STORE`，均无收益，已回滚/恢复默认。
- v3.6.124 **本机两个止损修复（不跟上游升级）**：
  - **参考图超限不再静默截断**：`local-patches/reference_video_tasks.py`（基于容器内版本）把 `reference_images_clamped` 从「只发 warning、继续截断」改成**默认 `raise ValueError`**，提交前失败；`ARCREEL_STRICT_REFERENCE_LIMIT=0` 可退回旧行为。已在 `docker-compose.yml` 加挂载并重建容器验证。
  - **暂停不再丢已出结果**：`project_ops.py pause` 先把 running 任务按 `versions.json` 判定——产物已落盘且 mtime 不早于任务开始的标 `succeeded`，其余才标 `failed`；输出分开列「已落盘按完成收口 / failed」。新增 `tests/test_project_ops_pause.py` 5 项。
  - 全套 **145 项测试通过**；ruff/compileall OK；容器 health 200。
  - ⚠️ 这是**本机补丁**，不是升级 ArcReel；上游 0.35 仍未修，且整体升级后需要重新核对 local-patches。
- v3.6.123 **配方库补快切档 + 收紧使用闸门**（用户：「补 c 跟 a」）：
  - **A 补配方**：`shot_recipes.json` 新增 **20 条 ≤4s 快切配方**（快切听者反应 / 过肩正反打 / 眼神交换 / 手部道具 / 短推峰值 / 拉远揭示 / 转身离开 / 上前逼压 / 坐起 / 开关门 / 手机屏无字 / 递物 / 遮挡转场 / 空镜喘息 / 群像反应 / 侧脸沉默 / 猛然回头 / 背后跟拍 / 桌面细节 / 双人对峙）。≤4s 配方从 **8 → 28** 条；全库 154 条，`audit_recipes` 0 FAIL。
  - **C 收紧闸门**：`audit_recipe_usage.py` 同一 `recipe_none_reason` 重复 ≥3 次 → **FAIL**；`recipe:none` 占镜头数 >50%（且镜头数 ≥4）→ **WARN**。新增 `none_ratio` / `duplicate_reasons` 报告字段。
  - 新增 `tests/test_recipe_usage.py` 6 项；全套 **138 项通过**。
- v3.6.122 **资产多视角 vs 视频参考分层**（用户追问「资产库多视角影响多大」）：
  - `asset-card-style.md` 新增 §六-D：7 个项目实锤 + 角色/场景/道具分层规则 + 场景多视角拆法；**资产库存多视角，视频参考单视角**。
  - `SKILL.md` 新增 ①-G 硬规则 + ⑤-A 资产参考提示；`user-approval-gates.md` 新增「不要擅自替换已认可资产」。
  - 不改脚本：`audit_asset_layout.py`（场景/道具多格 FAIL）与 `audit_reference_units.py`（≤5）已覆盖硬检查。
- v3.6.121 **reference_video 正式脚本三个口径收口**（`market-kid` 实测反馈）：
  - `audit_reference_cut.py` 编号检查改为**归一化比较**：`E1U1` 与 `E1U01` 视为同一编号；未零填充只 WARN，跳号/重复/格式非法才 FAIL。
  - 新增 `duration_seconds` 类型检查：整数值浮点（`8.0`）WARN，`8.5`/字符串 FAIL（ArcReel 正式脚本要求整数，否则 `invalid_script_structure`）。
  - `references/reference-video-mode.md` 新增 §八-E：手写 `scripts/episode_1.json` 不生效、`patch_episode_script` insert 不补零且不能改名、时长必须整数。
  - 新增 `tests/test_reference_cut_ids.py` 12 项；全套 132 项通过。
- v3.6.120 **pacing_profile 硬化成闸门**（用户：「要」）：
  - 新增 `scripts/audit_pacing_profile.py`：没声明 WARN；声明了则校验 `mode` 必填 + 五个枚举 + `required_readability` 类型；非法 FAIL、未知字段 WARN、匹配不到 scene WARN、读不到文件 exit 2。
  - 接进 `run_gates.py` plan 阶段（`pacing_profile`，reference_video 分支标 N/A）；`project_profile.json` 写 `"pacing_profile_required": true` 时自动带 `--require`。
  - 新增 15 项测试 `tests/test_audit_pacing_profile.py`；全套 120 项通过。
  - ⚠️ 同时修正 v3.6.119 留下的字符预算错误：模板 A 加句后 `A+B+E = 3541`（原写 3353），模板 F 预算从 600 降到 **459**；已同步 `build_instructions.py` 与 `skill-bridge.md`。
- v3.6.119 **吸收 tygg-ai-film-studio 的流程纪律（只接 7 条 + 2 句）**：
  - 新增 `references/creative-interview.md`：三组创作访谈（故事人物 / 摄影美术 / 声音制作），正文三选项 + 自由补充/委托，回填 `build/creative_intent.md`。补上「项目决策之后、故事包之前」的空白。
  - 新增 `references/user-approval-gates.md`：五个用户确认点 + `build/approval_log.json` 记录；认可范围不扩大（认可剧本 ≠ 认可分镜）；认可后不追加 AI 复核。与 `audit_*` 机器闸门分开。
  - `pipeline-sop.md` 加「创作访谈」「剧本+分镜展示」两个动作。
  - `script-doctor.md` 加 §三-B「视点与揭示次序 + 失败方式」（悬念/惊讶/迟疑/追逐/力量关系）。
  - `rhythm-plan.md` 加 §四-B 场次级 `pacing_profile`（可选字段，脚本忽略，不进闸门）。
  - `director-screenwriting-playbook.md`：§2.2 加「三拍保留、段内不逐秒」上限；新增 §2.9「指定风格参照的前置研究」。
  - `skill-bridge.md` 模板 A 加「倾听者反应时机」；模板 C 加「多人受伤不同步倒下」。
  - ⛔ 未接：Blender 预演全套、Seedance `@素材职责` 提示词模板、人物设定板左 1/3 版式（与 ArcReel 3×3 冲突）、道具三视图（与 3×2 冲突）、项目目录结构、字符画。V52 已覆盖的 11 条不重复收录。
- v3.6.118 **吸收 LibTV 全量案例 + 编剧方法论**：新增 `references/director-screenwriting-playbook.md`（场景价值卡 / 对白=行动 / 动作三拍 / 特写只拍一张脸 / 空镜动因 / 双人调度 / 提示词结构；67 镜全文 + 96 画布/4710 条提示词 + screenwriting-pro）；`audit_shot_intent.py` 加质量闸门（模板复读 / 动作 start=end / 空镜无动因）。
- v3.6.117 **修正「H3 最短 4s」的说法**：4s 是 ArcReel `supported_durations` 的请求下限，不是模型硬下限；WanGP 按 `5+17k` 帧取整，理论可到 3.75/2.33s，但未放行、未实测。现阶段仍按 4s 生成 + 剪辑裁短。
- v3.6.116 **节奏/切点收口（LibTV 67 镜实测）**：
  - `audit_shot_rhythm.py` 修复 storyboard 空转：现在读 `scenes[]` + `--shot-ledger` 成片时长，查单镜上限、**台词密度 3.0–7.5 字/秒**、每 10 秒反应/插入镜；kongshou 实测抓出 31 项（S01 10 字/3.75s=2.7 字/秒）。
  - 新增 `audit_cut_design.py`：画面意图/剪辑动机不得复读；kongshou 实测 7 组复读（最多 18 镜同一句）。
  - 文档吸收 LibTV《诸神愚戏》67 镜：191s、中位 3.0s、最长 4s、台词中位 4.0 字/秒；验收看裁剪后的时间线，不看原始 4s 片段。
- v3.6.115 **LibTV 英文提示词收尾**：
  - `ai_prompt_en` 路径也把 `@[角色]` 转纯名字（原先保留锚点会渲染成「图N」，且与来源指纹的 `anchor_style=plain` 自相矛盾）。
  - 约束短语新增英文版；英文路径追加英文短语（中文混进 action 会被 FL2VA 闸门判「含中文」），`audit_constraints` 接受中英任一种。
  - `audit_storyboard_design` 新增英文 scene 硬闸门（Latin <12 或中文 >8 → FAIL）；英文文字词扩到 `text/sign/label/caption/logo/watermark`；修正 `not looking at the camera` 误报；去掉过宽的「包装」。
  - `audit_fl2va_action`：`Avoid` 不区分大小写、英文文字词同样拦截、审计前剥离约束短语；`action_en` 的角色名只用英文（`Zhao`，不要 `Zhao (老赵)`）。
  - 真实 CLI 2 镜小样端到端：编译 → 四道闸门全 0；旧式坏样本被抓 8 + 3 项 FAIL。修掉「否定词跨分句误放行」。
  - `audit_episode_cut` 容量模型改 5.0 字/秒 + 0.2s buffer（H3 实测），避免把爽快短镜误判「装不下」。
  - 测试 103 项全过；ruff F/E9 干净；compileall OK。
- v3.6.114 **LibTV 12 列 + 英文 AI 提示词 + FL2VA 分镜规则落地**：
  - 新增 `references/libtv-12col.md`：12 列表、AI 英文提示词列、映射到生产稿 `ai_prompt_en` / `action_en`。
  - `compile_prompts.py` 支持 `ai_prompt_en`（直接做 image_prompt.scene）与 `action_en`（直接做 video_prompt.action）；不再把 GLOBAL 质量标记以“避免文字…”追加进正向 scene，也不再在 action 里内嵌 Avoid。
  - 新增 `audit_storyboard_design.py`：画面出现谁就必须挂谁、视线/轴线、文字诱导词；新增 `audit_fl2va_action.py`：中文 action / 内嵌 Avoid 直接 FAIL；均接入 `run_gates` compile（storyboard 模式）。
  - `runtime/arcreel-h3-shim/shim.py` 同步：`render_official_fl2va`（FL2VA 官方三段式，英文动作 + `<d>[Chinese]` 台词 + 英文 soundscape + N/A）。
  - 新建项目规则：**先让用户选 `generation_mode`（参考生视频 / 分镜生视频），不许默认**。
  - 测试 87 项全过；ruff F/E9 干净；compileall OK。
- v3.6.113 **补完规划状态机 / 草稿 / 修复**（用户：「继续补完吧」）：
  - `arcreel_tools.py` 新增（均需 `--yes`）：`confirm-review`（确认 script_plan，带覆盖令牌）、`open-draft` / `patch-draft` / `promote-draft` / `discard-draft`（草稿生命周期）、`complete-rebuild`（stale 重建完成）、`reset-planning`（先拿受影响清单，`--confirm-consumed` 才执行）、`retry-migration`。
  - `plan_episodes` 按云端文本红线**不接**，SOP 写明分集手工切源文。
  - SOP 新增「规划状态机」一节。
  - 测试 80 项全过；ruff F/E9 干净。
- v3.6.112 **接上付费生成类官方工具（封装 ≠ 自动跑）**（用户：「接」）：
  - `arcreel_tools.py` 新增写命令（均需 `--yes`）：`generate-assets`（type/names/all/episode）、`generate-storyboards`（segment_ids）、`generate-videos`（selected/episode/all + `--force` + 报价确认）、`generate-grid`（默认 `list_only=true` 只预览，`--apply` 才生成）、`split-grids`、`edit-images`（局部图生图，storyboard 需剧本）。
  - SOP 资产/分镜/视频段补对应命令；新增「局部改图」「宫格」两节；视频段写明先 `preview-videos` 再带 `confirmed_request_durations` 提交、`--force` 只允许点名单元。
  - `generate_narration_audio` 按红线不接。
  - 测试 75 项全过；ruff F/E9 干净。
- v3.6.111 **补齐第一档官方能力 + cut_map 改读官方时间线**（用户：「听你的改」）：
  - `arcreel_tools.py` 新增只读 `source-files` / `project` / `batch`；写命令 `patch-script`（官方原子改剧本，带 revision）/ `patch-meta` / `edit-source` / `cancel-batch`（均需 `--yes`）。
  - 新增 `timeline_to_cut_map.py`：`read_timeline` → cut_map；同 unit 相邻多段合并、不相邻 FAIL；`--ledger` 对账；成片交付前的 cut_map 以官方时间线为准。
  - SOP：交付段加「从官方时间线生成 cut_map」；剧本改动用 `patch-script`，不直写文件。
  - 测试 68 项全过；ruff F/E9 干净；孤儿 0。
- v3.6.110 **接上 ArcReel 官方能力（不再自己造轮子）**（用户：「全部改完来 要契合上ArcReel」）：
  - 新增 `arcreel_tools.py`：官方 MCP 工具薄封装。只读 `caps`（视频能力/时长约束）、`pending-assets`、`script` / `script-plan`、`prompt-preview`、`timelines` / `timeline` / `revisions` / `bgm`、`files` / `read-file` / `source`；`preview-videos`（`generate_videos preview=true`，报价+准入，不入队）；写命令（需 `--yes`）`create-timeline` / `edit-timeline` / `render` / `jianying` / `restore` / `rename-timeline` / `rename-asset` / `merge-asset`（默认 dry-run）/ `patch-project`。
  - 新增 `review_footage.py`：`inspect_video_units` 薄封装，打印每单元时长/镜头/CUT/BLACK/FREEZE/版本候选与联系表；BLACK/FREEZE 默认 WARN，`--strict` 才 FAIL。
  - `pipeline-sop.md` 的视频/交付段改为官方链路：`caps` 取时长下限 → `preview-videos` 报价 → `review_footage` 审片 → `create-timeline` → `timeline` / `edit-timeline` → `render`（默认不烧字幕）→ `jianying`；回滚用 `revisions` / `restore`；资产缺口用 `pending-assets`。
  - 测试 59 项；ruff F/E9 干净；实测 `caps`（H3 4–15s）、`pending-assets`、`timelines`、`review_footage`（E1S01–03）均正常。
- v3.6.109 **工作流总账化 + 删除第二本账**（用户：「只要能把视频跑通」「加了什么要被删掉」）：
  - 新增 `workflow_status.py`（只读）：调 `get_workflow_plan` → 落盘 `build/workflow_plan.json` → 打印 `status.operations` / `steps[].state` / `next_action` / `requested_ids` / `blockers`；`build/workflow_skips.json` 标注「本地替代」的步骤；`blockers` 非空 exit 1。
  - `pipeline-sop.md` 降级为**动作说明书**：唯一状态机是 `get_workflow_plan`，不再声称 ⓪–⑨ 是执行顺序；`run_gates.py` 降级为**体检工具**，输出明确「不代表流程顺序」。
  - **删除** `audit_native_audio.py` 及 4 条测试、`build/audio_mix.json` 契约、run_gates 的 `native_audio` 闸门；音频以 ArcReel audio versions / speech composition 为唯一账本。
  - `audit_audio_timing.py` 删除 `--strict-voice-binding` 与 `--project-json` 音色检查，只保留台词/TTS 时长与 BGM/静默检查。
  - `check_project_profile.check_project_json` 只查 ArcReel 不管的 `style` 为空与宫格未豁免；`content_mode` / `generation_mode` / `aspect_ratio` / `episodes` 交还 ArcReel schema。
- v3.6.108 **三个新硬闸门（历史缺口收口；native_audio 已于 v3.6.109 删除）**：
  - `audit_asset_layout.py`：场景/道具资产图多格拼图 → FAIL；角色多格放行；接 run_gates generate。
  - `audit_asset_names.py`：场景名含角色名 → FAIL；reference_video 台词花括号里出现资产名 → FAIL；接 run_gates compile。
  - `audit_native_audio.py`：新增 `build/audio_mix.json` 契约；TTS 未去人声、环境音轨缺失/近无声、原声全静音且无环境音 → FAIL；接 run_gates deliver。
  - 回归测试 54 项；umbrella compile 14 PASS / 1 N/A，generate/deliver 新闸门均 PASS。
- v3.6.107 **历史项目经验回填**（用户要求「读取所有之前生成的项目，看有没有本该升级没升的」）：
  - `check_project_profile.py` 新增 project.json 一致性：`style` 为空、内容/生成模式或画幅与画像冲突、开了宫格但没写 `grid_storyboard_allowed`、`episodes` 为空 → FAIL。
  - `audit_artifacts.py` 资产风格块改为「`Style:` 后必须有内容」，空风格不再放行。
  - `audit_audio_timing.py` 新增 `--strict-voice-binding`；TTS 项目的说话人没登记 `character_voice_binding` → FAIL；run_gates 自动带 `--project-json` 与严格模式。
  - SOP 补「批量前先 1 条端到端验产物内容」「环境音必须是独立可听轨，不能拿 BGM 充数」。
  - 测试 45 项；umbrella plan 0 FAIL / 1 WARN，compile 13 PASS / 1 N/A。
- v3.6.106 **主体闸门补失败关闭**：
  - 账本 speaker 不在本镜人物，或 action 第一个名字不是 speaker → FAIL。
  - reaction 可在生产稿 exec 写 `focus：C1 角色` 指定主体；没写才按 action 第一个名字推断。
  - `video_prompt` 出现「字幕，汉字，数字」长负向词 → FAIL（点名文字会诱导烧字）。
  - 修复 `_ab_switch.py`：默认切到修复版 `A_fixed` / `B_fixed`，并支持 second episode 的 E1→E2 映射。
- v3.6.105 **提示词主体绑定 + 资产细节误报修复**：
  - `compile_prompts.py` 用镜头账本 `type/speaker` 绑定 `image_prompt` 主体：speaker 先写说话人、reaction 先写反应人、insert 明确空镜；不再把通用 `subject` 原样当画面主体。
  - 新增 `audit_prompt_subject.py`：主体顺序、同场景相邻提示词逐字相同、`image_prompt` 文字抑制，三项硬闸门；接入 `run_gates` compile。
  - `audit_artifacts` 资产细节词表补充人物/服装/体貌词，避免详细角色卡被误判「细节不足」。
  - 实测：umbrella E1S01/S02 旧提示词 32 项 FAIL，修复后 0 FAIL；compile 13 PASS / 1 N/A。
- v3.6.104 **封死手写提示词路线**：
  - 新增 `check_production_draft.py`：新项目必须有生产稿，结构/镜数不合格直接 FAIL。
  - 新增 `audit_prompt_provenance.py`：提示词必须由 `compile_prompts.py` 编译，手写/改 hash/legacy 全拒。
  - `compile_prompts.py` 自动写三方 sha256 来源指纹、默认剥掉 `@[角色]`；`--skip-template-check` 必须配 `--legacy`。
  - `run_gates` compile 阶段加入生产稿与来源指纹闸门；按 `generation_mode` 隔离 reference_video 专属闸门。
- v3.6.103 **流程闸门收口 + 双时长契约**：
  - 失败关闭：跨层对账缺文件/坏 JSON、镜头账本/意图/画像读失败都 FAIL；只有 A 模式显式 `--allow-missing` 跳过「尚未生成」。
  - 配方唯一入口：`plan_shots` 必填 `--rhythm-plan`，内部重跑配方审计并核对场次 id；删除旧 `--tier/--production-profile` 倒推算法。
  - 节奏窗口修正：固定 10 秒窗含末尾残窗；fast 完整窗各需反应+插入，残窗至少一个非说话人；密度/配比越界改 FAIL。
  - 双时长：`duration_seconds`（成片）与 `generation_duration_seconds`（素材）分离；编译读后者，审片用前者。
  - 新增 `build_cut_plan.py`：账本 → `cut_map.json` + `apply_timeline` 设计稿；`episode_cut` 系列必须带 cut_map。
  - 闸门编排：`fidelity`/`episode_cut` 前移 compile，接入黑边当前版本检查，参考图预算改按 `reference_plan` 计数；新增 21 项纯 JSON 回归测试。
- v3.6.102 **H3 契约闸门修「静默放行」+ 台词链路实测校正**（用户：「你提示词没写好，怪模型啥事」「认真检查根源」）：
  - ✅ **保留的修复**：`run_videos.py` 的 `prompt_contract_preflight` 项目路径改用 `project_root/project`（原 `"."` 在 skill 目录下找不到 project.json），异常/FAIL **不再跳过放行**，一律拒跑。
  - 📌 **实测校正（重要）**：`@[角色]{台词}` 是**正确写法**。ArcReel 的 `_render_segment_two` 会自动重组成 `<角色>说 {台词}`，shim 再放进 `<d>[Chinese] …</d>`，中文画面描述被清空 —— 用 three-case-reversal 的真实 unit 跑 `render_official_ref` 验证：E1U05/E1U09/E1U13 的 `<d>` 数量分别 1/3/2，`<d>` 外无中文。
  - ⚠️ **不要手写「说」字**：`text_parser.split_speech_line` 只认「mention 紧贴花括号」，`@[角色]说{台词}` 反而不会被识别成台词。
  - 📌 对白审计 FAIL 的真实原因：Whisper 同音字误识（E1U09「钓不上来→掉不上来」、E1U13「借力→解理」），不是提示词或生成问题；E1U05 extra 56% 是环境音/路人声。
  - 📌 E1U01 开头四格的真实原因：参考图本身是 2×2 拼图（`scenes/*.png`），H3 把它当第一帧；与提示词无关（结尾那句点名词会被 shim 的 `只参考图片[^\n]*` 整句删除，不会进 H3）。
- v3.6.101 字幕闸门修误报：贴着字幕带上边界被截断的大白块（塑料盒/货架）不再算字形；已知烧字样片仍 FAIL
- v3.6.100 开头闸门加多格拼图检测：抓“暖色实拍四视图场景板”被 H3 当成 `[Shot 1]`（E1U04 实测 0–2.2s 全是 `scenes/水果摊.png` 的 2×2 拼图）
- v3.6.99 H3 契约七项：`compile_h3_prompt.py`（镜头表→时间码/CAST 稳定 speaker ID/跨镜 `<scenetrans>`/时长压缩/删矛盾沉默句）+ `audit_h3_prompt.py --rendered` 真跑三段论与六段式检查
- v3.6.98 重读旧案例：291 画布/11003 条提示词统计机位用法；角度按时间分段+运镜，不按配额；fast 单镜硬上限 8s
- v3.6.97 人物复制：shim 加身份护栏 + 服装锚点；新增 `audit_character_count.py`；提示词改动后五项一起验
- v3.6.96 案例吸收：新增 `case-intake.md` 四步流程 + `analyze_reference_video.py` 拆解器（切镜/时长/有脸无脸/建议 preset）；`rhythm_preset` 进建项目六项必设
- v3.6.95 镜头节奏：新增 `shot-rhythm.md` 与 `audit_shot_rhythm.py`，按 fast/standard/drama 三档硬查切镜密度；13s 一镜到底在 fast 档 FAIL
- v3.6.94 修「分镜说明被念成台词」：shim 六段式只留英文画面模板 + `<d>` 台词；对白闸门加查多念/分镜用语
- v3.6.92 台词回到 ArcReel 原生 `@[角色]{台词}`，shim 翻成纯散文再下发；元数据与不烧字幕兼得
- v3.6.91 补闸门交接：每个出场角色必须有 `@[角色名]`；`h3_prompt` 进 run_gates；identity_locks 的 N/A 不再误导
- v3.6.90 新增 H3 提示词契约闸门（`audit_h3_prompt.py`）：生成前查冻结负向句/禁止语法/逐句说话人绑定
- v3.6.89 字幕闸门改「基线/居中 + 黑描边兜底」，短字幕不再漏检；补“负向约束不许罗列文字名词”
- v3.6.88 吸收 drama-skills 三条：身份 vs 变体、H3 说话人绑定、方位锚点
- v3.6.87 闸门失败归因「修哪层」；JSON / Markdown 同步

完整历史（v3.6.83 及以前）见 [`references/changelog.md`](references/changelog.md)。新增版本先写 changelog，再在这里留一句摘要。