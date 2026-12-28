# 参考生视频模式（`generation_mode = reference_video`）

> ⭐ **2026-10-17 端到端实测（`refvid-test`）：整条链跑到 `edit` 完成。** 2 个视频单元（E1U01/E1U02）均出片，
> 剪辑时间线 `tl-a6166e59` 已建（10.333s，2 个片段，无 issue）。E1U02 前两次的环境失败与第三次成功见 §十。
> 依据：`refvid-test` 的真实调用序列（`create_project` → `generate_script_plan` → `confirm_script_review` →
> `generate_episode_script` → `generate_assets` → `generate_videos` → `create_timeline`）+ ArcReel 源码逐文件核对 +
> `smoke-refvid` 的计划快照。
> ✅ **结论：契约与实际行为一致，可以开它了。** 实测暴露的坑集中在**本地 WanGP shim 的重启语义**（§十·4），不在 ArcReel 的链路本身。
> 仍按 `feedback_batch_pipeline_verify_first` 先单集小样，再批量。

## 〇、证据分级（看下面的标记）

| 标记 | 含义 |
|---|---|
| 🧪 **端到端** | 2026-10-17 在 `refvid-test` 上真实执行并拿到产物的结论（调用序列、耗时、成本、报错原文） |
| 🟢 **实测** | 2026-10-17 在 `smoke-refvid` 上实拿到的 `get_workflow_plan` 返回值 |
| ✅ **源码** | 本轮在 `<WORK_ROOT>\ArcReel\` 源码里逐条核对过的确定结论（附文件） |
| 📖 **判断** | 我的经验判断，非机器结论；也许对，但没证据 |
| ⚠️ **未验** | 读源码推测、或项目/环境事实，本轮没复核 |

---

## 一、它和 storyboard 模式的区别（✅ 源码）

| | `storyboard`（一直在用） | `reference_video`（本轮核实） |
|---|---|---|
| 画面怎么来 | 每个分镜**先出一张分镜图**，该图当视频**首帧** | **不出分镜图**，角色/场景/道具的资产图直接作为 `reference_images` 喂视频模型 |
| 骨架（`script_plan` 条目数组键） | `segments` / `scenes` / `shots` | **`video_units`** |
| 骨架 id 字段 | `segment_id` / `scene_id` / `shot_id` | **`unit_id`**（格式 `E{集}U{两位序号}`） |
| 单元粒度 | 一镜一个动作 | 一个 unit = **一次视频生成调用**，可含多个镜头 |
| 逐条角色名单字段 | 有（`characters_in_scene` 等） | **无**（`chars_field=None`，角色以正文 `@[名称]` 提及形态存在，读时派生） |
| 编排时长上限 | 分镜 ≤60s（`le=60`） | 视频单元 ≤**300s**（`REFERENCE_UNIT_DURATION_RANGE=(1,300)`） |
| 本地模型 | `MiniMax-H3-**FL2VA**`（首尾帧） | `MiniMax-H3-**Ref2VA**`（参考图）｜⚠️ 环境事实，见 §八，本轮未复核 |
| 时序控制 | 强（逐帧定首帧） | 📖 弱（模型自己排） |
| 人物一致性 | 靠参考图绑定 + 分镜图首帧 | 靠**正文 `@[名称]` 派生的参考图** | 

> 出处：`lib/script/script_skeleton.py`（`SKELETONS` 窄表 + `resolve_declared_kind`）、
> `lib/script/script_models.py`（`ReferenceVideoUnit`）、
> `agent_runtime_profile/.claude/references/generation-modes.md`。

**它是建项目时的决策**（`generation_mode`），**不是运行中能换的**；`content_mode` 亦同（见 SKILL.md ⓠ）。
两条生成模式的差别只落在「数据结构 / 中间文件 / schema / 视觉参考来源」，**不落在「跳过哪一步」上——只有分镜图这一步被跳过**（`generation-modes.md` 原话）。

---

## 二、⭐ 真实步骤序列（✅ 源码：`lib/workflow/workflow_rules.py`）

参考生视频的步骤表**只比分镜图生视频少了 `storyboard` 一步**。`drama + reference_video` 的有序步骤：

```
project_input → episode_plan → script_plan_content → script_plan_review
   → final_script → asset_sheets → script_structure → [storyboard 跳过] → video → edit
```

（`narration + reference_video` 同表；**`ad` 少的不止 `episode_plan`** —— 还缺 `script_plan_content` 与 `script_plan_review`（`workflow_rules.py:60-69`）；`selling_points` 仅 ad。）

各步「完成」的判据（`lib/workflow/workflow_plan.py::_step_done`，只陈述进度，不做前置）：

| 步骤 | 完成的判据 | 该步的动作（`next_action.type`） |
|---|---|---|
| `script_plan_content` | 正式脚本在场，或 script_plan 为 current/stale | **`prepare_script_plan`** |
| `script_plan_review` | 正式脚本在场，或评审 gate 为 confirmed | `confirm_script_plan` |
| `final_script` | 有正式脚本条目，且**无** `pending_authoring` | `author_prompts`（补视觉层） |
| `asset_sheets` | 有条目，且无「被引用却缺资产图」 | `generate_asset_sheets` |
| `script_structure` | 有条目，且**无** `needs_replan` 单元 | `repair_video_units` |
| `video` | 有条目，且无缺视频 | `generate_videos` |
| `edit` | 有条目，且有剪辑时间线 | `create_edit_timeline` |

> ⚠️ `asset_sheets` 排在 `script_structure` **之前**、`final_script` 之后——顺序是陈述顺序，不是前置条件（`workflow_rules.py` 原话：「order is presentational only and never a precondition」）。

---

## 三、入口：`prepare_script_plan` 之后是什么（🟢 实测 + ✅ 源码）

### 3.1 实测快照（`smoke-refvid`，投 1 集后）

```json
{"generation_mode": "reference_video",
 "operations": {
   "plan_episodes":       {"state": "refused",         "reason": "whole_source_missing"},
   "create_edit_timeline":{"state": "refused",         "reason": "no_available_video"},
   "prepare_script_plan": {"state": "admitted",        "reason": null},
   "generate_script":     {"state": "not_applicable",  "reason": "operation_not_applicable"},
   "author_prompts":      {"state": "refused",         "reason": "formal_script_missing"}
 }}
```

**逐条对上源码**（`lib/workflow/operation_admission.py` + `lib/workflow/workflow_state.py::_episode_status`）：

- `plan_episodes` refused：`admit_plan_episodes` 判 `whole_source` 空即拒。`smoke-refvid` 的
  `whole_source_files=[]`、1 集来源是 `own`（自带成品剧本）→ 无整本源文可分集规划。**这是项目状态决定的，不是 reference_video 特性。**
- `prepare_script_plan` admitted：`admit_script_plan(mode, episode_source=…)` 只问「本集有没有集原文」。
  本项目有 `source/episode_1.txt` 且非空白 → 放行。**这是真正的入口。**
- `author_prompts` refused：`admit_author_prompts` 在无正式脚本时拒，理由码 `formal_script_missing`。
- `create_edit_timeline` refused：`admit_edit_timeline` 只问「有没有可用视频」，此刻无 → `no_available_video`。

> ⚠️ **勘误（对本轮任务前提的一处纠正）**：`generate_script: not_applicable` **不是 reference_video 的特征**。
> `generate_script` 走 `admit_ad_script`，对**任何非 ad 项目**都恒为 `not_applicable`（storyboard 的 drama/narration 项目也一样）。
> 它只证明「本项目不是 ad 模式」。真正标记 reference_video 的是下面三样：**骨架 = `video_units`、
> 脚本规划子智能体 = `split-reference-video-units`、无 `storyboard` 步骤**。

### 3.2 `prepare_script_plan` 之后

`prepare_script_plan` **不是可直接调用的 MCP 工具**（`server/` 下没有同名入口）。它是一个**计划动作**，
由主 Agent 按 `next_action.args.preprocessor` **dispatch 子智能体**（`agent_runtime_profile/.claude/references/workflow-plan.md` 受控动作表）。

- 本项目 `(drama, reference_video)` 的 `preprocessor` = **`split-reference-video-units`**（✅ `workflow_rules.py::_PREPROCESSORS`）。
- 该子智能体内部再调 MCP 工具 **`mcp__arcreel__generate_script_plan`** 产出结构化拆分
  （`agent_runtime_profile/.claude/agents/split-reference-video-units.md`）。**`generate_script_plan` 是这个工具名，不是计划动作名。**

之后按 `next_action` 顺流：

```
prepare_script_plan  ──dispatch──▶ split-reference-video-units ──tool──▶ generate_script_plan
   → confirm_script_plan   （内容确认：script_plan 整集物化为正式脚本 scripts/episode_N.json）
   → author_prompts        （视觉层编写：dispatch create-episode-script → generate_episode_script，
                            把 unit 正文扩写成「景别→构图→运镜→画面内容」，写回同一段 text）
   → generate_asset_sheets （补本集引用而仍缺的资产图；由子智能体 generate-assets 执行）
   → repair_video_units    （仅在出现 needs_replan 单元时；见 §四）
   → generate_videos       （视频生成，入队按项目 generation_mode 定路径）
   → create_edit_timeline  （本集视频齐、无时间线时按脚本机械新建一条 → 进 edit-video 剪辑）
```

---

## 四、`video_units` 的字段（✅ 源码 —— ⭐ 本节改正了原文的多处错误）

出处：`lib/script/script_models.py`（`ReferenceVideoUnit` / `ReferenceScriptPlanUnit` /
`ReferenceScriptPlanFlatUnit` / `ReferencePromptAuthoringFlatUnit`）。

### 4.1 正式脚本里的单元（`ReferenceVideoUnit`，l.830）

| 字段 | 约束 / 说明 |
|---|---|
| `unit_id` | `E{集}U{两位序号}`；**机器派生**（工具按数组顺序编号），LLM/人都不手写 |
| `text` | **该单元唯一持久化的内容真相**：一段自由文本，内含 `@[商品]/@[角色]/@[场景]/@[道具]` 引用，以及**行内**的台词/画外音记号（见 4.3）。参考图与发声归属都从它**读时或执行期派生**，不另存结构 |
| `duration_seconds` | 一次生成调用一个时长；结构区间 **1–300s**；须落在该单元引用状态对应的生效档位内（见 §五） |
| `source_text` | 该单元所依据的**逐字原文锚**（可截首尾，中间不得删改）。正式脚本里手动新增的单元可为空 |
| `note` / `generated_assets` / `needs_replan` / `pending_authoring` | 运行时/人工字段，对 LLM 隐藏。`needs_replan=true` 的单元是**重新规划壳**（允许 `text` 空 + `duration_seconds=0`），会驱动 `repair_video_units` |

### 4.2 script_plan 中间态（`ReferenceScriptPlanUnit`，l.910）

只含 `unit_id` / `text` / `duration_seconds` / `source_text`（`unit_id` 由工具编号）。
落盘于 `drafts/episode_{N}/script_plan_reference_units.json`。
**LLM 的扁平产出（`ReferenceScriptPlanFlatUnit`，l.958）更窄：只有 `duration_seconds` / `source_text` / `text` 三个字段**——
`unit_id` 由工具按数组顺序编号。

### 4.3 ⚠️ 原文写错的地方（原文说 `image_prompt` / `video_prompt` / `utterances`，都不存在）

- ❌ **`image_prompt` / `video_prompt`：参考生视频没有这两个字段。** 它们是分镜族
  （`NarrationSegment` / `DramaScene`）的视觉层字段。参考生视频把视觉编排**并入同一个 `text`**——
  `prompt_authoring` 的产出单元（`ReferencePromptAuthoringFlatUnit`，l.983）**只有 `text` 一个字段**，
  把正文扩写出景别/构图/运镜，时长与顺序不进它的输出（「不给 LLM 写的字段就没有漂移可校验」）。
- ❌ **`utterances`：参考生视频没有 `utterances` 数组。** 台词/画外音以**行内记号**写在 `text` 里：
  `@[角色名]{台词}` 表示某角色说话，`{台词}` 表示画外音；花括号只用于台词与画外音。
  「unit_id / 参考图 / utterances / 音频编号一律机器派生」（`script_models.py` l.952）——**派生自 `text`，不是独立字段**。
  （`utterances: [{kind, speaker, text}]` 是 drama 分镜族的字段，别混进来。）
- ⚠️ **`unit_id` 示例**：原文写 `E1U01` 基本对，补两点——正式格式是 `E{集}U{两位序号}`；
  **LLM 的扁平产出里没有 `unit_id`**，由工具按数组顺序编号。

---

## 五、时长：两套档位（✅ 源码）

同一个 unit，按**画面描述里有没有 `@` 资产引用**取不同档位：

```
带 @ 资产引用  → 取 reference_unit_durations.with_references（r2v 桶）
不带 @ 引用    → 取 reference_unit_durations.without_references（i2v 桶）
```

- 出处：`server/services/tasks/video_caps.py::annotate_reference_unit_tiers`（`reference_unit_durations`
  的 `with_references` / `without_references` 分别由 r2v / i2v 两个桶的 `allowed_durations` 给出）、
  `lib/prompts/prompt_templates/templates/text/reference_video_script_plan.md`。
- 服务端按该 unit **此刻可用的参考图**定桶：引用的资产**还没生成参考图**时，该 unit 按「不带引用」那套走
  （`get_video_capabilities` 也会在 `reference_unit_durations.units[unit_id]` 里点名 `problems` / `unavailable_references`）。
- 台词记号 `@[角色]{台词}` 的**说话人不计入**参考图判定——它只驱动音色声明，不生成参考图。
- **两者取其一**：要么把取值改到该状态对应的档位内，要么**调整引用**（把次要资产融进描述文字、不用 `@`）从而适用另一套。
- 台词量超过最长档（`max_duration`）时**把 unit 拆开**，别硬塞（`reference_video_script_plan.md` l.94）。

### 打包效率（✅ 源码，含 `episode_target_duration` 分支）

正文在 **1–3 个 unit 之内**组织完；有 `episode_target_duration` 时按目标时长打包，
单个 unit **可长可短、不必贴近上限**；没有目标时才让 unit 贴近 `max_duration`。**不要默认选最短值。**

> 附：生成期还有一层与规划无关的**容量取档**（`lib/script/reference_video/duration_slots.py`）——
> 申请能装下规划时长的**最小**合法档位，向上取档（`up`）要用户确认，超过最大档（`down`）会判 `needs_replan`。
> 这与上面的「规划档位」是两回事，别混。

---

## 六、看画面：`inspect_video_units`（✅ 源码，两种模式都用得上）

出处：`server/media_tools/video_review.py` + `lib/video_review/{contact_sheet,signals}.py`。

只读、不收费，给每个视频单元抽帧拼联系表，图片内容块附在 JSON 之后。

- ✅ unit id：分镜图生视频传分镜 ID（如 `E1S01`），参考生视频传 `unit_id`（如 **`E1U01`** —— `f"E{episode}U{index:02d}"`，`server/text_generation.py:1118`；工具 description 里的 `E1U1` 是旧示例）。
  资源路径按项目生成模式二选一：`reference_videos` / `videos`（`resource_type` 分支）。
- ✅ 每帧下标注**该帧的起始时刻**（秒，以视频首帧为 0，与剪辑时间线入出点**同一时间轴**）→ 可直接用来定入出点。
- ✅ 首次看某版本时，用随包 ffmpeg **本地**算出三类信号并**按版本缓存**（`.cache/video_signals/`）：
  **BLACK**（黑屏段）/ **CUT**（镜头切换点）/ **FREEZE**（卡帧段，**黑屏不重复计入**）。
  命中信号的帧在时刻下标注。
- ✅ `version` 省略取各单元的 current 版本；`version` 对**列表里每个单元**都取该版本。比较同一单元候选版本时**每个版本各调一次**。
- ✅ 帧预算：单次 `MAX_FRAMES_PER_CALL = 96`。单元数 × frames 超限时**按单元数平分**（结果 `frame_budget_per_unit`）；
  但**镜头数超过每单元预算时该单元帧数会提到镜头数**（上限 `MAX_SHOT_FRAMES = 24`）——所以实际总帧数可能超预算，以 **`units[].frame_count` / `total_frames`** 为准（`video_review.py:247,258`；**没有** `frame_counts` 这个字段）。
- ✅ 单元数本身超过 96 返回问题码 `frame_budget_exceeded`，**分批调**。

> 💡 **即使用 storyboard 模式，这个工具也值得用** —— 它是「看成品画面」的正式通路，
> 比拿 ffmpeg 自己抽帧多了一层 BLACK/CUT/FREEZE 信号检测。

---

## 六-B、换人模板（STORM 系列，复制榜最高频的「工具型」工作流）

LibTV 298 案例里，复制画布最高的工具型模板是 STORM 系列：

```
[角色图 / 人物参考] ──┐
                      ├──► [生成视频]（换人）
[原视频（无声 / 动作参考）] ┘
```

- 3 个节点、2 条边；生成 prompt 仅 **156–208 字**。
- 代表：`STORM 视频模板` copy 964 / like 41；`storm2` copy 822；`storm2爆款视频复刻` copy 621。
- 本质：**保留原视频的动作、镜头、节奏，只替换人物**（v2v）。

### ArcReel 能复刻吗？——只能复刻一半

| 能力 | LibTV STORM | ArcReel `reference_video` |
|---|---|---|
| 输入原视频 | ✅ 直接作为动作源 | ❌ 不支持 v2v 输入原视频 |
| 输入角色图 | ✅ | ✅ `@[角色]` → `reference_images` |
| 保留原动作/镜头 | ✅ 模型直接继承 | ⚠️ 只能把动作写成 `video_units.text`，靠文字复述 |
| prompt 长度 | 156–208 字 | 同样宜短，但需要补动作/镜头文字 |

所以：

- **可吸收**：极简参考结构（一张干净角色图 + 一条动作明确的原视频）、短 prompt、先定动作再定人物。
- **不可声称**：ArcReel 的 `reference_video` 不是 v2v，不能直接继承原视频动作；要真正换人，需要外部 v2v 工具，本地暂无。
- **折中做法**：用原视频抽帧 + 动作分析，把「谁在什么时间做了什么、镜头怎么动」写进 `video_units.text`，再用 `reference_video` 生成；这是「文字复述动作」，不是像素级 v2v。

> 结论：STORM 模板值得学的是「素材极简 + prompt 极短」；不要把它误写成 ArcReel 已支持 v2v。

---

## 七、什么时候值得考虑（📖 判断，不是实测结论）

- ✅ 内容以**人物/产品为主、镜头运动简单**（口播、带货、对话为主）
- ✅ 参考图资产已经齐、质量高（一致性完全押在它们身上）
- ✅ 想省掉「每镜先出一张分镜图」那一道（省时间/算力）
- ❌ 需要**精确的镜头调度**（谁在画面哪一侧、什么时候切）—— storyboard 模式才控得住
- ❌ 动作复杂、需要首尾帧插值咬合的——用 `FL2VA` 那条

---

## 八、要真正用起来，还缺什么

1. **本地模型**：✅ **已实测可用**。日志中真实请求为 `model_type: minimax_h3_ref2va_pruned`，5s 竖屏出片成功（见 §十）。
2. **端点**：✅ **已实测可用**。`custom_provider id=1`（显示名 `WanGP 本地`，`base_url=http://host.docker.internal:8210`）下有专用端点
   `custom_endpoint id=3`「WanGP MiniMax H3 Ref2VA (Local)」，声明 `media_type=video`、`defaults.duration=5`、`defaults.aspect_ratio=9:16`、
   `max_reference_images=5`；参考生视频走它，分镜图生视频仍走 `minimax_h3_fl2va_pruned` 那条。`custom_provider.video_max_workers=1`。
3. **源文写法**：本 skill 的 `references/arcreel-contract.md` **不覆盖 `video_units`**（已核：全文无 `video_units` 字样）。
   `video_units` 的源文契约只在上一级 ArcReel 里：`reference_video_script_plan.md`（拆分规则）+ `split-reference-video-units.md`（子智能体工作流）。
   ⭐ 注意 `source_kind`：`smoke-refvid` 那集的源文是 **`screenplay`（成品剧本）**——拆分规则里台词/画外音**逐字照搬作者原文**，
   与 `novel` 源文口径不同（`source_kind` 从 `project.json` 的 `episodes[]` 读，缺失按 `novel`）。
4. **端到端**：✅ **已跑通到底**（2026-10-17，`refvid-test`）。2 个 unit 全部出片（各 5.167s），`create_timeline` 建成 10.333s 时间线，
   workflow 的 `video` 与 `edit` 两步均为 `completed`。E1U02 前两次因本地 shim 重启丢 job 失败，第三次在独占空窗口成功（§十）。
   **ArcReel 链路本身没有阻塞性 bug。**

**结论：可以说「会用」了。** 能按 `next_action` 从空项目跑到出片；需要额外盯的只有本地 shim 的“一次只能跑一个 job、跑完即重启”这一条环境约束（§十·4）。
批量前仍按 `feedback_batch_pipeline_verify_first` 先用单集小样验内容。

---

## 八-B、画面字幕硬约束（v3.6.80）

**H3 对 `@[角色]{台词}`（ArcReel 渲染成 `<角色>说 {台词}`）会把台词烧进画面；`Avoid: 文字字幕` 压不住。**

2026-10-22 实测（business-reversal-strict / E1U01，15s）：

- 带 `{台词}` 的写法 → 画面底部出现中文字幕，`audit_video_subtitles.py` 判 FAIL。
- 改纯散文「刘嫂说：六点到九点……」、正文不含任何花括号 → **画面零字幕，原生对白完整**；Whisper 转写与台词逐字一致。
- 4 秒实测语速约 6.5 字/秒（27 字 / 4 秒）；本地 H3 项目可在 `script_plan` 的 unit 上写 `speech_rate_chars_per_second: 6.5`，`audit_reference_cut.py` 会采用；TTS 路径仍用默认 4.0。

硬规则：

1. **所有生成视频不得出现画面字幕/对白烧字；原生对白音轨必须保留**，不许用“删台词/改 visual-only”换干净画面，也不许把事后擦除当默认交付方案。
2. **台词用 ArcReel 原生记号，适配放在 shim 的官方六段式**：正文写 `@[角色]{台词}`（ArcReel 的「台词」栏/utterances 靠它派生），**不要写裸 `{画外音}`**。本地 H3 由 shim 把整条 prompt 转成官方 Ref2VA 六段式（`subject_definitions / summary / retention_analysis / detailed_description / overall_soundscape / non_diegetic_music`），台词统一放进 `<d>[Chinese] …</d>`。2026-10-22 实测：4s + 13s 都是**原生说话声完整、画面零字幕**；纯散文和“正向点名文字/字幕”都试过，前者会随机烧字，后者会反向诱导。画面描述里的 `@[角色]` 保留（参考图绑定要用），每 unit 末尾只留：「只参考图片里的人物长相和场景风格，不要把参考图本身、九宫格、角色设定图或多视图排版画进视频；视频第一帧就是实拍画面。」**不要再写“画面中不出现任何文字、字幕、招牌…”**——正向点名这些概念会反向诱导模型烧字（WanGP issue #1631 实测），`audit_h3_prompt.py` 会直接 FAIL。
   **2026-10-23 追加（严重）**：`detailed_description` / `summary` 里**不能留中文画面散文**。H3 会把 `<d>` 之外的整段中文逐句念出来——实测把「白天/傍晚/深夜/清晨」「这段镜头对着脸」「不说话，嘴唇闭合」全念成了台词。shim 的 `render_official_ref` 现在只保留：①英文画面模板；②按原顺序排好的 `<d>[Chinese] 台词</d>`；中文分镜说明不再下发给模型。改完后对白闸门会额外检查“多余内容/分镜用语”，见规则 4。
   **镜头密度不在这一条里解决**：思维案例/反转故事必须按 [`shot-rhythm.md`](shot-rhythm.md) 的 `fast` 档拆镜（2–4s 一镜，13s unit 拆 4–6 镜，生成时每镜 4s、剪辑裁到 2–4s）。`project.json` 写 `rhythm_preset`，`run_gates.py` 的 `shot_rhythm` 会在 compile 阶段拦 13s 一镜到底。
   **2026-10-23 追加（人物复制）**：删中文散文时，**不能把「不要画参考图多视图 / 不要复制人物」一起删掉**。房东设定图是三视图，模型会照着多画一个房东。shim 现在固定追加英文身份护栏：`Only the defined subjects appear, each exactly once; do not duplicate any person and do not add extra people`，并且每镜用服装锚点绑定（如 `the stocky man in the light blue shirt` / `the thin older man in the dark green work jacket`）。改提示词后必须同时验「画面人数 = 出场角色数」。
   **多镜容器**：要在一个 unit 内硬切，用 `【镜头1】…【镜头N】` 分段写英文画面提示 + 中文台词；shim 会转成 `[Shot 1]…[Shot N]`。不写标记就还是单镜。
3. 结构化台词（忠实/容量审计要用）同时写进 `script_plan` 的 `dialogue: [{speaker, line}]`；正文用原生 `@[角色]{台词}` 后，ArcReel 也会自己派生一份。`audit_reference_units/fidelity/cut` 已优先读该字段。
4. 生成后跑 `python scripts/audit_video_subtitles.py --project <项目> --scan-fps 2`；它扫底部 50% + 中部带，检出即 FAIL，写 `build/video_subtitle_report.json`。**v3.6.89 起默认就能抓 2–8 个字的短字幕**：判据是①同一行字底齐平（`baseline_std ≤ 8px`）+ 水平居中，或②长行且黑描边占比 ≥0.55；白墙/白柜门/反光不再算字幕。回归样本：4 个干净片 0 误报，2 个烧字片 15/21 帧命中。再跑 `python scripts/audit_reference_dialogue.py --project <项目> --script-plan <审计用plan>`：Whisper 转写与 `dialogue[]` 字符召回 <50% 即 FAIL；**v3.6.94 起同时查“多念”**——转写里出现分镜用语（镜头/画面/嘴唇闭合/不说话/这段…）或场次时间词开头（白天/傍晚/深夜/清晨）→ FAIL；非台词字符占比 >45% 也 FAIL。旧版只查召回，所以“把分镜说明念出来”能带着 68–98% 的召回率蒙混过关。再跑 `python scripts/audit_reference_opening.py --project <项目>`：开头 1 秒近白像素峰值 ≥45% 即 FAIL，专抓“角色九宫格/资产 sheet 当视频开头”的闪帧。
5. 返工顺序：**改生成写法/重生成** → 仍不行再讨论事后处理。
6. 该闸门已接进 `run_gates.py` 的 deliver 阶段；`check_video_risks.py` 会把 `<d>` / `(Sx)` 与花括号台词记号都标成高风险。
7. **改动提示词/shim 后必须一次跑完五项回归**（v3.6.97，用户：「别出错了，把该的写进 skill」）：
   1. `audit_reference_dialogue.py`：转写只剩台词，没有分镜说明；
   2. `audit_video_subtitles.py`：画面无烧字幕；
   3. `audit_reference_opening.py`：开头无参考图闪帧；
   4. **画面人数 = 出场角色数，无复制人**：跑 `audit_character_count.py`（人脸计数，尽力而为）+ **必看该 unit 的联络表**（侧脸/背身的人脸计数会漏，眼睛仍要数一遍）；
   5. `audit_shot_rhythm.py`：镜头数与单镜时长符合 preset，**不能一镜到底**。
   少一项不算过；只验刚改的那一项，正是这次「声音对了、人物乱了」的原因。
7. **说话人绑定（v3.6.88）**：纯散文也要写清「谁在说、谁没说」。优先把不说话的人安排出画或背身；做不到时，在正文里明写「XX 不说话，嘴唇始终闭合」。台词紧跟说话人的可见动作句；台词期间画面里有别人正脸时，必须点名他不说话。生成后人工核对口型落在谁脸上——`audit_reference_dialogue.py` 只查声音召回，**不查口型归属**。
   > 来源：`drama-skills` v0.9.2 `minimax-h3.md` 的说话人绑定实测（未点名的非说话人正脸，3 次里 2 次抢口型；明写 + 出画后 3/3 正确）。只借语义，**不用它的 `<d>` / `(S1)` 语法**——本地 H3 会把它们烧进画面。
8. **多角色逐句模板（v3.6.90，按槽位填，不要自由发挥）**。每个 unit 按这个骨架写，缺一项就会被 `audit_h3_prompt.py` 拦：

   ```text
   @[场景] 时间，地点。@[角色A] 动作。@[角色B] 动作（不说话的那个先标静默）。
   @[A]{台词一。}
   B 不说话，嘴唇闭合。@[B]{台词二。}        ← 说话人换人时，上一个人立刻标静默
   A 不说话，嘴唇闭合。A 做动作。@[A]{台词三。}
   这段镜头对着 A；B 站在另一侧，侧身，不说话，嘴唇闭合。  ← 多角色必须给镜头指向
   A 说完，@[B]{台词四。}
   ```
   - 每条台词前/后 1–2 句内，画面里出现的其他角色必须带 `不说话 / 嘴唇闭合 / 侧身 / 背对 / 说完`。
   - 台词用原生 `@[角色]{台词}`（ArcReel 台词栏靠它填充）；不要用 `<d>` / `(Sx)`，也不要写裸 `{画外音}`。
   - 长 unit（≥10s、≥4 句）必须在台词之间给镜头指向，否则口型会落到错的人。

9. **每个出场角色必须带 `@[角色名]`（v3.6.91）**。正文里出现的角色，第一次出现就写 `@[角色名]`；
    漏一个，该角色就没有参考图，H3 会用别人的脸补位。实测 E1U02 漏了 `@[房东]`，
    模型把房东换成了第二个老陈（两个一样的人）。
    - 多男性/多人同框再加一句**服装锚点**（颜色 + 服装，来自资产卡），因为 H3 的服装保持是软的：
      「穿军绿色外套的 @[老陈]」「戴黑框眼镜、穿米色毛衣的 @[小李]」。
    - 生成前 `audit_h3_prompt.py` 会对「正文有名字但没有 @」直接 FAIL；`run_videos` 拒跑。
    - `audit_identity_locks.py` 对 reference_video 是 N/A，**不代表已覆盖**，别被它的 N/A 骗了。

10. **负向约束只写一句，不要逐个点名“哪些表面必须无字”（v3.6.89）**。
   - 实测（2026-10-22，reversal-triptych / E1U01，13s，同一镜头、同一参考图）：v1 结尾是 v1 模板（…所有牌子必须是空白木板，不得出现汉字、数字、字母或图案。）→ **全程零字幕**；v2 在同一句后追加「垃圾桶、墙面、门牌和包装也必须是纯色无字」→ **2.5–12.5 秒每句台词都烧成画面字幕**，且 9 秒处老陈的台词烧在房东脸上。
   - 判读：逐个点名“垃圾桶/墙面/门牌/包装”等于给模型一张“画面里要有这些带字表面”的清单；`Avoid: 文字字幕` 压不住。追加那句并没解决垃圾桶印字（v2 桶身仍有白标），却把整条片子带成字幕版。
   - 写法：负向句停在「画面中不出现任何文字、字幕、招牌、菜单、价目表、横幅或可读标识；所有牌子必须是空白木板，不得出现汉字、数字、字母或图案。」场景里确实有垃圾桶/门牌时，用**画面动作**绕开（让桶背对镜头、让门牌在景深外），不要用文字清单去压。
   - 同理：`audit_video_subtitles.py` 的默认阈值已升级（见第 4 条），不再用 `--min-components 12` 这种只抓长字幕的设置，否则 3–8 字的短字幕会静默漏检。

## 八-C、2026-10-22 E1U01 v3 实战踩坑（已固化）

| 坑 | 真相 / 对策 |
|---|---|
| **开头 0.5 秒闪出角色九宫格** | H3 Ref2VA 偶尔把参考图（资产 sheet）当成视频开头，然后才切实拍。`audit_video_subtitles.py` 只会把它当“底部有字”，抓不到本质。→ 用 `audit_reference_opening.py`（开头 1 秒近白像素 ≥45% FAIL）；提示词明确“不要把参考图/九宫格/多视图排版画进视频，第一帧就是实拍画面”。 |
| **开头整段是暖色四视图场景板（v3.6.100）** | `scenes/水果摊.png` 是 2×2 四视图；新版多镜契约下 H3 把它当成 `[Shot 1]`，E1U04 前 2.2 秒全是拼图，2.25 秒才切实拍。近白闸门只有 4%，抓不到。→ `audit_reference_opening.py` 新增拼图检测：中心/三分位有贯穿全幅的强拼缝 + 拼缝本身窄而均匀，开头 1 秒命中 ≥2 帧即 FAIL。根治仍要靠单视角场景参考图。 |
| **夜市出现可读大招牌** | “不要文字/字幕”压不住语义上就该有招牌的场景。→ 提示词必须写明“招牌/菜单/价目表/横幅不出现任何汉字、数字、字母；所有牌子是空白木板”。字幕闸门只抓字幕状白字，大招牌要靠抽帧看。 |
| **`run_videos` 永远认为 reference_video 是 0 版本** | 版本记录在 `versions.json` 的 **`reference_videos` 表**，不是 `videos` 表。→ 读对表并优先取 `versions[-1]`；只有表缺失才回退 `versions/reference_videos/` + `reference_videos/` 文件扫描，避免重复计数和把 file 指到 v1。 |
| **改提示词时整行删除含负向句的行** | 会把同一行的画面描述/场景锚点一起删掉，参考图从 4 张掉到 2 张。→ 只替换负向**句子**（正则 `画面中不出现任何[^。]*。`），不要整行删；改完用 `get_prompt_preview` 核对 references 数。 |
| **`run_gates` 的 N/A 被当成 SKIP** | reference_video 不适用的 storyboard 闸门是 `N/A`，不是“通过”，也不是 A 模式的 SKIP。→ v3.6.81 起独立 `na` 状态、汇总单列；B 模式不再误报“A 模式跳过”。 |

## 八-D、H3 六段式契约七项（v3.6.99）

依据 H3 自己的提示词规范（`<WANGP_ROOT>\models\minimax_h3\prompt_enhancer.py` 的
`FL2VA_DEEPY_PROMPT_INFOS` 与 Ref2VA 段落）：

1. **镜头时间码**：`[Shot 1]` 不带时间码；后续镜 `[Shot N] At MM:SS.mmm, …`，时间必须严格递增。
2. **speaker ID 稳定**：台词写成 `<Subject N> (Sx) says <d>[Chinese] …</d>`，同一个人的 `(Sx)`
   在全时间线保持一致，不能按“谁先说话”临时分配。
3. **跨镜台词**：一句话没说完就切镜，在**两个连接点**都写 `<scenetrans>`，并说明声音跨切点继续；
   只有结尾硬切才用 `<cutoff>`。
4. **运镜写法**：描述成“类型 + 有意义幅度 + 速度”；小距离/小角度变化用运镜，不切镜。
5. **台词边界**：只有确切的台词/歌词能进 `<d>[Language] …</d>`；`<d>` 外的中文会被念。
6. **环境声/配乐分开**：环境声进 `overall_soundscape`，观众才听到的配乐进 `non_diegetic_music`（没有写 N/A）。
7. **不靠负向词**：CFG=1 时负向词基本无效；靠结构（谁说话、谁闭嘴、镜头对着谁）而不是罗列“不要什么”。

落地方式：
- `scripts/compile_h3_prompt.py` 从 `build/shot_design_v2.json` 生成 `【镜头N|时长】` 与 `CAST:`；
  一句台词行尾不是句末标点时，自动在镜尾/下一镜镜首写 `<scenetrans>`；
  镜头时长合计 > unit 时长时按比例压缩（最后一镜不能落在视频长度之外）。
- shim `render_official_ref` 把 `【镜头N|时长】` 转成 `[Shot N] At MM:SS.mmm`，把 `CAST: @[X]=(S1)`
  转成 subject_definitions 里的 “speaks as (Sx)”，并把 `<scenetrans>` 放到台词的正确一侧。
- `scripts/audit_h3_prompt.py --rendered` 会真的跑一遍这两层，查 `<d>` 外无中文、时间码递增、
  speaker ID 唯一、每镜有景别/运镜。

## 八-E、正式脚本三个硬口径（2026-11-02 `market-kid` 实测）

| # | 事实 | 正确做法 | 错误症状 |
|---|---|---|---|
| 1 | **直接手写 `scripts/episode_1.json` 不会被认成正式脚本** | 先 `POST /api/v1/projects/{name}/episodes/{id}/blank-script` 注册；或手写 `drafts/episode_1/script_plan_reference_units.json` 后 `confirm_script_review` | `get_workflow_plan` 仍报 `formal_script=absent`、`next_action=prepare_script_plan` |
| 2 | `patch_episode_script` 的 `insert` 分配 `E1U1`（**不补零**），且 **不能改名** | 审计接受 `E1U1` / `E1U01` 两种；要零填充只能在 plan 里写 `E1U01` 再 `confirm_script_review` | `update` 改名报 `operation_invalid`；旧版审计误判「编号不连续」 |
| 3 | 正式脚本 `duration_seconds` **必须是整数** | 写 `8`，不要写 `8.0` | `invalid_script_structure` |

`audit_reference_cut.py`（v3.6.121）已按上表调整：

- 编号：`E1U1` 与 `E1U01` 视为同一编号；未零填充只 **WARN**，跳号 / 重复 / 格式非法才 **FAIL**。
- 时长：整数值浮点（`8.0`）只 **WARN**；`8.5`、字符串等真正非整数 → **FAIL**。

## 八-F、资产多视角与视频参考分层（v3.6.122）

参考生视频的参考图来自 `characters/`、`scenes/`、`props/` 的 `*_sheet`。**资产库可以存多视角，但视频参考只喂单视角**：

- **角色 3×3**：可用，但 H3 会把 9 张脸平均 → 脸漂；要锁脸就用一张正面单人头像（可从已接受成片裁）。
- **场景 2×2**：不要直接喂；H3 会把 2×2 当第一帧（reversal-triptych E1U04 开头 0–2.2s、three-case-reversal E1U01 grid=5）。拆成 2–3 张单视角，分别注册场景资产，unit 引用 1–2 张。
- **道具多视角**：不要直接喂；`audit_asset_layout.py` 对场景/道具多格硬 FAIL；对称道具多角度看起来像重复。
- **预算**：每 unit 参考图 ≤5（`audit_reference_units.py`）；角色 3 + 场景 2 = 5 顶格。
- **先测一条**：第一条出片后跑 `audit_reference_opening.py`，确认前 1–2 秒没有参考图/拼图/九宫格，再批量。

完整实锤表和场景拆法见 [`asset-card-style.md §六-D`](asset-card-style.md)。

---

## 九、本轮修正记录（原说法错在哪）

| # | 原文说法 | 实际（本轮核实） |
|---|---|---|
| 1 | `video_units` 有 `image_prompt` / `video_prompt` 字段，由 `generate_episode_script` 补 | ❌ **不存在**。视觉编排并入 `text`；`prompt_authoring` 产出单元只有 `text` 一个字段 |
| 2 | `video_units` 有 `utterances`，同 storyboard 的 `{kind,speaker,text}` | ❌ **不存在**。台词/画外音是 `text` 里的行内记号 `@[角色]{台词}` / `{台词}`，机器派生 |
| 3 | 人物一致性「靠 `image_refs` 扇出」 | ⚠️ 字段名不准。实际是 `reference_images`（由正文 `@[名称]` 首现顺序解析） |
| 4 | 文档整篇只标「读源码写的、从未跑过」 | ✅ 已升级为**源码核实 + 端到端实测**（2026-10-17，`refvid-test`，见 §十） |
| 5 | （本轮任务前提）`generate_script: not_applicable` 证实「是另一条骨架」 | ⚠️ 该 not_applicable 对**任何非 ad 项目**都成立，非 reference_video 独有。真正的标记是 `video_units` 骨架 + `split-reference-video-units` + 无 `storyboard` 步骤 |
| 6 | 文档未提 `needs_replan` 单元 / `repair_video_units` 步 | ➕ 补：视频单元有「重新规划壳」（空正文 + 0 秒）与专属修复步 |
| 7 | 「每帧标注…与 `read_timeline` 同一时间轴」 | ✅ 核实无误（`signals.py` / `contact_sheet.py` 均以首帧为 0） |

---

## 十、端到端实测记录（🧪 2026-10-17，`refvid-test`）

> 这是本文档从「契约说明」变成「可操作手册」的那一轮。所有时间均为本地时间（UTC+8），
> 工具调用经 `scripts/mcp.py` 走 `http://localhost:1241/mcp`。

### 10.1 项目与源文（能抄 `smoke-refvid` 就抄）

`create_project` 实际参数：

```json
{"name":"refvid-test","title":"参考生视频小样","content_mode":"drama",
 "generation_mode":"reference_video","grid_storyboard":false,
 "aspect_ratio":"9:16","narration_delivery":"post_production"}
```

- 与 `smoke-refvid` 的 `project.json` 逐字段一致（`narration_delivery=post_production`，不做旁白）。
- 另用 `patch_project` 写 `settings.episode_target_duration=12`（软目标；不是必须）。
- 源文用 `upload_source`，`role=episode`、`source_kind=screenplay`、`filename=refvid_ep1.txt`。
  实际落到 `source/episode_1.txt`，分配的集 ID = **1**，`original_filename` 保留上传名。
- 源文（1 场、2 句台词/画外音，约 10s）：

```text
第1场 咖啡店·窗边 日 内

午后，靠窗的座位。林夏把手机扣在桌上，端起咖啡杯搅了搅。

林夏：这杯咖啡，等你很久了。

她放下杯子，把一个小盒子推到桌子对面。

画外音：有些话，还是当面说。
```

### 10.2 实际调用序列（工具名 / 参数 / 返回 / 耗时）

| # | 计划动作 | 实际工具 | 关键参数 | 返回 / 产物 | 实测耗时 |
|---|---|---|---|---|---|
| 1 | 建项目 | `create_project` | 见 10.1 | `project.json`，`generation_mode=reference_video` | <1s |
| 2 | 目标时长 | `patch_project` | `settings.episode_target_duration=12` | 写入成功 | <1s |
| 3 | 投源文 | `upload_source` | `role=episode, source_kind=screenplay` | `episode_id=1`，`source/episode_1.txt` | <1s |
| 4 | 查计划 | `get_workflow_plan` | `{project}` | `next_action=prepare_script_plan`，`preprocessor=split-reference-video-units` | <1s |
| 5 | `prepare_script_plan` | **`generate_script_plan`**（直接调，无独立 dispatch 工具） | `episode_id=1, instructions="本集只有一场戏，请拆成 2–3 个视频单元，每个单元 4–6 秒，合计 10–15 秒。作者台词与画外音逐字保留。"` | batch `8dd9374d…` → `script_plan_reference_units.json`，**2 个 unit × 5s = 10s** | **36s** |
| 6 | `confirm_script_plan` | `confirm_script_review` | `episode_id=1` | 正式脚本 `scripts/episode_1.json`，gate=confirmed | **9.2s** |
| 7 | `author_prompts` | `generate_episode_script` | `episode_id=1` | 两个 unit 正文补出「景别/构图/运镜/画面内容」 | **25s** |
| 8 | `generate_asset_sheets` | `generate_assets` | `episode_id=1` | `characters/林夏.png`、`scenes/咖啡店.png`、`props/小盒子.png` | **15m26s**（3 张并发） |
| 9 | `generate_videos`（E1U01） | `generate_videos` | `script=episode_1.json, target={scope:"selected",ids:["E1U01"]}` | `reference_videos/E1U01.mp4`（8.5MB，5.167s） | **18m40s** |
| 10 | 看片 | `inspect_video_units` | `unit_ids=["E1U01"], frames=4` | `status=ok`，1 个镜头，无 BLACK/FREEZE/CUT | 数秒 |
| 11 | `generate_videos`（E1U02） | `generate_videos` / Web 端点 | 同上 `ids=["E1U02"]`；第三次由 team-lead 经 Web API 提交 | **第 3 次成功**：`reference_videos/E1U02.mp4`（10.4MB，5.167s） | 第 1/2 次失败；第 3 次 **17m43s** |
| 12 | `create_edit_timeline` | **`create_timeline`**（不是 `create_edit_timeline`） | `from=script, episode=1, name="完整版"` | `tl-a6166e59`，rev 1，10.333s，2 clips ready，issues=[] | 0.4s |

**关键对应关系**：计划动作 **`create_edit_timeline` 对应 MCP 工具 `create_timeline`**；计划动作 `prepare_script_plan` 对应 **`generate_script_plan`**；计划动作 `author_prompts` 对应 **`generate_episode_script`**。别去找同名工具。

`script_plan` 实际内容（`drafts/episode_1/script_plan_reference_units.json`）：

```json
{"units":[
 {"unit_id":"E1U01","duration_seconds":5,
  "text":"@[咖啡店] 靠窗的座位，@[林夏] 把手机扣在桌面上，端起咖啡杯用勺子搅了搅。@[林夏]{这杯咖啡，等你很久了。}"},
 {"unit_id":"E1U02","duration_seconds":5,
  "text":"@[咖啡店] 靠窗的座位，@[林夏] 放下咖啡杯，拿出一个 @[小盒子] 推到桌子对面。{有些话，还是当面说。}"}],
 "new_assets":[
  {"type":"character","name":"林夏","decision":"register"},
  {"type":"scene","name":"咖啡店","decision":"register"},
  {"type":"prop","name":"小盒子","decision":"register"},
  {"type":"prop","name":"手机","decision":"skip"},
  {"type":"prop","name":"咖啡杯","decision":"skip"}]}
```

- `new_assets` 的 `register` 项在 `confirm_script_review` 时随正式脚本登记；`skip` 项的 `@[称呼]` 退为纯文本（本轮 `手机/咖啡杯` 未被 `@` 引用，无影响）。
- 正文里 `@[角色]{台词}`、`{画外音}` 的写法原样落到正式脚本；`generate_episode_script` 只扩写画面描述，**不改台词**。

### 10.3 花费（真实计费记录，`api_calls` 表）

| 类型 | 模型 | 次数 | tokens / 时长 | 实际花费 |
|---|---|---|---|---|
| 文本（拆分） | `qwen3.7-max` | 1 | in 2,796 / out 2,689 | **¥0.130356** |
| 文本（扩写） | `qwen3.7-max` | 1 | in 2,199 / out 1,977 | **¥0.097560** |
| 图片 | `qwen_image_21_7B`（本地） | 3 | 749s / 835s / 850s | **$0.00** |
| 视频 | `minimax_h3_ref2va_pruned`（本地） | 1（E1U01） | 18m40s | **$0.00** |

**本轮云端花费 ≈ ¥0.23**（只有两次文本调用）。图片/视频走本地 WanGP，按端点报价 `request_cost.amount=0.0 USD`。
文本拆分的耗时主要不在 token 数，而在输出长度（约 36s）；扩写 25s。

### 10.4 踩坑与失败原文（按影响排序）

**① 本地 WanGP shim「跑完一个 job 就重启，重启后旧 job_id 全 404」——本轮唯一真正的坑。**

- 现象：`generate_videos` 返回 batch 正常，ArcReel 任务状态 `running`，但几分钟后轮询开始 `404`；最终任务失败，错误码：
  `resume_expired_detail: {"detail": "resume job <job_id> expired or not found on provider custom-1"}`。
- 证据（E1U02）：
  - 第 1 次：14:53:20 提交，job `88b9098a5bc24431bcc34ce892860fc5`；前面排着 pickup-lady 的 E1S02（14:50:56 开始）。E1S02 15:29:34 完成、shim 重启；15:49:06 ArcReel 判 `resume_expired` 失败。
  - 第 2 次：15:51:20 提交，job `43b1ef21964b448f871c2cbbfe5262c3`；前面排着 pickup-lady 的 E1S03（15:49:24 开始）。E1S03 16:09:11 完成、shim 在 16:09–16:11 重启；16:11:45 再次 `resume_expired` 失败。
  - 16:11:49 shim 重启后的新进程起来；此时提交的任务如果在别的 job 后面，仍会重复同样的结局。
- 第 3 次（成功）：16:29:04 提交（**独占空窗口**，shim 刚于 16:29 重启、队列为空、pipeline-dev 已暂停），job `042c2e54f1a24f708d398ee766b3fb2a`；
  16:46:47 成功，**耗时 17m43s**，产出 `reference_videos/E1U02.mp4`（10.4MB，5.167s）。
- **结论：本地 shim 不支持排队。** 若要在共享 GPU 上跑参考生视频，必须**独占窗口**：确认 ArcReel 里没有 `media_type=video` 的 running/queued 任务、且 shim 刚重启完成，再提交；一次只提交一个 unit，跑完再提交下一个。
- 另：本轮观测到 ArcReel 容器在 16:24 左右重启过一次，`restart_recovery` 正常接管了两条视频 resume（随后仍按 `resume_expired` 失败）。重启原因未查，但恢复机制本身工作正常。

**② ArcReel 的 `tasks` 表会把多个视频任务同时标成 `running`，但 shim 实际串行。**
`custom_provider.video_max_workers=1` 只限制 provider 内并发；ArcReel 仍会将两个视频任务都置为 running 并各自轮询。
判断“GPU 上真的在跑哪个”要看 shim 的 `GET /videos/{job_id}` 返回 `running/queued`，或看容器日志里的 `任务完成`/`provider_job_id`。

**③ `mcp.py` + PowerShell 的 JSON 引号坑。**
Windows PowerShell 5.1 调用原生 exe 时会吞掉参数里的双引号，`python mcp.py tool '{"a":"b"}'` 会报
`JSONDecodeError: Expecting property name enclosed in double quotes`。
解决：把 JSON 参数写进临时文件，用 `json.load` 读（本轮用的 `<WORK_ROOT>\_team_refvideo_call.py`），或全程只用单引号构造 Python dict。
**这不是 skill 的 bug，是 shell 传参问题。**

**④ 生成耗时（RTX 4060 8GB，本地 WanGP，和别的项目共享 GPU 时）。**
- 资产图：单张 **12.5–14 分钟**；3 张并发总共 15m26s（期间还有 pickup-lady 的 2 张图在跑）。
- 5s 参考生视频：**18m40s**（同期有另一个视频任务在跑）。若独占，预期会更快，但本轮没有拿到独占样本。
- 文本：拆分 36s、扩写 25s。
- 因此「单集 2 个 unit」的墙钟时间约 **1.5–2 小时**（含排队）；批量前务必按此估时。

**⑤ 时长档位与打包。**
`episode_target_duration=12` 只让模型把本集拆成 2×5s=10s，并不保证正好 12s；
`reference_unit_durations.with_references`/`without_references` 在本环境都是 `[4..15]`，5s 合法。
真正提交时 `request_duration=5`、`planned_duration=5`，没有触发跨档确认（`confirmed_request_durations` 未使用）。

**⑥ 最终提示词里的 `@` 记号会被后端改写。**
真实提交给 shim 的 `prompt` 里，`@[林夏]` 变成 `<林夏>@图片1`、`@[林夏]{台词}` 变成 `<林夏>说 {台词}`；
`reference_images` 按正文首现顺序传入（E1U01 是 2 张：林夏、咖啡店）。调试提示词时要按这个形态看，不要拿 `@[...]` 原文去对。

**⑦ `inspect_video_units` 的联系表是 MCP image content block。**
`mcp.py` 只打印 text 内容，看不到图；本轮改用 `ffmpeg` 从 `E1U01.mp4` 抽第 2 秒的帧做人工核对（画面：咖啡店窗边、林夏、拿铁，竖屏构图正常）。
若用支持图片的 MCP 客户端，可直接看联系表。

**⑧ 状态读取的时序差。**
`generate_assets` 的 batch 已 `done=true` 时，DB `tasks` 表里 `prop/小盒子` 仍可能显示 `running`；
以 `get_generation_batch` 的 `done`/`generation_result` 为准，DB 状态只作辅助。
`script_plan` 在确认后显示 `stale` 是正常的（正式脚本已成为真相源），不代表失败。

### 10.5 与旧文档不一致 / 需要补的点

| # | 旧文档说法 | 实测 |
|---|---|---|
| 1 | §八「本地 Ref2VA 权重/端点未复核」 | ✅ 已核实：`custom_endpoint id=3`「WanGP MiniMax H3 Ref2VA (Local)」，`model_type=minimax_h3_ref2va_pruned`，5s 竖屏出片成功 |
| 2 | §三「`prepare_script_plan` 不是可直接调用的 MCP 工具」 | ✅ 对；实际由主 Agent 直接调 **`generate_script_plan`**，没有单独的 dispatch 工具 |
| 3 | §三「`generate_script_plan` 是这个工具名，不是计划动作名」 | ✅ 完全正确 |
| 4 | §二步骤表 `edit` 的动作名 `create_edit_timeline` | ⚠️ 这是**计划动作名**；MCP 工具名是 **`create_timeline`**（`from=script`） |
| 5 | §五「有 `episode_target_duration` 时按目标时长打包」 | ✅ 实测：目标 12s → 2×5s=10s，模型按目标量级打包，但不必贴近上限 |
| 6 | §四「`unit_id` 由工具按数组顺序编号」 | ✅ 实测 `E1U01`/`E1U02`，数组顺序即编号顺序 |
| 7 | §四「台词/画外音逐字照搬」 | ✅ 实测：正式脚本与最终提示词里台词一字未改 |
| 8 | 未记载 | ➕ **`generate_videos` 的 `target` 可以按 unit 逐个提交**（`scope=selected`）；在共享 GPU 场景应逐 unit 提交，避免一次入队多个 |
| 9 | 未记载 | ➕ **先查 running 再提交**只能避免“同时两个”，不能避免“排在别人后面被 shim 重启吃掉”；必须等前一个 job 完成且 shim 重启后再提交 |
| 10 | 未记载 | ➕ `upload_source(role=episode)` 的 `filename` 只是 `original_filename`，落盘固定为 `source/episode_{id}.txt` |

### 10.6 推荐 SOP（共享 GPU、本地 WanGP）

1. `create_project`（抄 `smoke-refvid` 的字段；竖屏 9:16；`narration_delivery=post_production`）
2. `upload_source(role=episode, source_kind=screenplay)`：1 场、2–3 个 unit、总共 10–15s
3. `generate_script_plan(episode_id, instructions="拆成 2–3 个 unit，每 unit 4–6s")` → 读 `drafts/episode_N/script_plan_reference_units.json`
4. `confirm_script_review(episode_id)` → `scripts/episode_N.json`
5. `generate_episode_script(episode_id)` → 视觉层扩写
6. `generate_assets(episode_id)` → 等 `done=true`（3 张图约 13–15 分钟）
7. **独占窗口检查**：`tasks` 里无 `media_type=video` 的 running/queued；shim 刚重启（`GET /` 返回 401/200 而非连接拒绝）
8. `generate_videos(script="episode_N.json", target={scope:"selected", ids:["E1U01"]})` → 轮询 `get_generation_batch`
9. 成功后 `inspect_video_units` 验画面；再提交下一个 unit
10. 全部 unit 出片后 `create_timeline(from="script", episode=N, name="完整版")` → 进入 edit-video

### 10.7 第三次尝试结果（E1U02，成功）

第三次尝试在 `team-lead` 协调 pipeline-dev **暂停所有视频提交**后、shim 重启完成的空窗口进行。
提交方式是 **ArcReel Web API**（`POST /api/v1/projects/refvid-test/reference-videos/episodes/1/units/E1U02/generate`，由 team-lead 发起），
不是 MCP；这也说明“Web 端点与 MCP 工具走同一条生成链路”。

| 项 | 值 |
|---|---|
| 提交时间 | 16:29:04 |
| task_id | `79e220871c7945bab51732b765245793` |
| provider job_id | `042c2e54f1a24f708d398ee766b3fb2a` |
| 完成时间 | 16:46:47 |
| 耗时 | **17m43s**（独占 GPU；对比 E1U01 与另一任务共享时 18m40s，差别不大） |
| 产物 | `reference_videos/E1U02.mp4`，10.4MB，5.167s |
| 画面 | 抽帧核对：同一角色（白上衣、项链）、同一咖啡店、粉色礼盒；与 E1U01 人物/场景一致 |
| 质检 | `inspect_video_units`：`status=ok`，1 shot，无 BLACK/FREEZE/CUT |

### 10.8 剪辑时间线（edit 步骤）

`create_timeline` 实际参数 `{"from":"script","episode":1,"name":"完整版"}`，返回：

```json
{"timeline":{"id":"tl-a6166e59","name":"完整版","episode":1},
 "revision":1,"latest_revision":1,"duration":10.333,
 "clips":[
  {"id":"c1","unit_id":"E1U01","status":"ready","start":0.0,"duration":5.167,"source_volume":1.0},
  {"id":"c2","unit_id":"E1U02","status":"ready","start":5.167,"duration":5.167,"source_volume":0.3,
   "narration":{"start":5.167,"end":null}}],
 "bgm":[],"issues":[]}
```

- `source_volume`：E1U01（台词单位）1.0；E1U02（画外音单位）0.3 —— 与 `create_timeline` 文档一致。
- `issues=[]`，两个 clip 均 `ready`。
- 至此 workflow 的 `video`、`edit` 均为 `completed`；整条 `drama + reference_video` 链路跑通。
