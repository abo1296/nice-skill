# 动作说明书（每一步具体怎么做）

> **唯一状态机是 ArcReel `get_workflow_plan`。**
> 项目做到哪一步、这一步能不能做、下一步做什么、哪些单元要动——全看它：
>
> ```bash
> python scripts/workflow_status.py --project <项目名> --episode-id <N>
> ```
>
> 它会落盘 `build/workflow_plan.json`，并打印 `status.operations` / `steps[].state` /
> `next_action` / `requested_ids` / `blockers`。**`blockers` 非空就停，别绕过。**
>
> 本文只回答「计划把下一步指到这个动作时，具体怎么做」。
> **它不是执行顺序**；顺序、跳过、回退都由计划决定。每做一步前后重查一次。
>
> `run_gates.py` 是体检工具，只检查产物质量，不代表流程顺序。
>
> 本地明确不做的动作（云端写剧本 / 云端 TTS）写进 `build/workflow_skips.json`。
> `step` 对应计划 `steps[].id`，`action` 对应动作名（用于拦截 `next_action`）：
>
> ```json
> {"skipped": [
>   {"step": "script_plan_content", "action": "generate_script_plan",
>    "reason": "云端文本红线：本地 compile_script_plan.py 编译"},
>   {"step": "final_script", "action": "generate_episode_script",
>    "reason": "云端文本红线：本地 compile_prompts.py 编译"},
>   {"step": "audio", "action": "generate_narration_audio",
>    "reason": "云端 TTS 付费：本地 IndexTTS"}
> ]}
> ```
>
> `workflow_status.py` 会把命中项标成「本地替代」并打印原因，不伪装完成；
> 如果计划建议的 `next_action` 正好是 skips 里的动作，会直接警告「不要执行」。

---

## 动作 0：先查计划

```bash
python scripts/workflow_status.py --project <项目名> --episode-id <N>
```

读三样东西：

1. `status.operations`：哪个 AI 操作现在是 `admitted`，哪个是 `refused`（带原因）；
2. `steps[].state`：每步是 completed / ready / pending / skipped；`requested_ids` 是要动的单元；
3. `next_action`：建议的下一步（type / args / requested_ids / requires_confirmation）。

计划说 `storyboard ready` 就去出分镜；说 `video pending` 且分镜没齐就等；
`blockers` 非空（比如缺源集、结构冲突）先解决它，不要靠重跑碰运气。

---

## 动作：读参考片（有参考视频时）

```bash
python scripts/analyze_reference_video.py --video <ref.mp4> --out build/case_<名字>
```

产出：`case_analysis.json` / `shots.csv` / `contact_sheet.jpg`
记录：**时长 / 镜头数 / 中位单镜 / 每 100 秒镜头数 / 无脸镜头占比**。

→ 这组数字是「节奏配方」密度的依据，不是让你照抄。

---

## 动作：项目决策（用户拍板，不可逆项先定）

| 项 | 说明 |
|---|---|
| `content_mode` | drama / narration / ad，建后不可改 |
| `generation_mode` | storyboard / reference_video，建后不可改 |
| `aspect_ratio` | 9:16 / 16:9 / 1:1，改要全部资产重做 |
| 项目名 | 不可改 |
| `grid_storyboard` | 默认 false；建后 MCP 改不了 |
| `narration_delivery` | 有无旁白 |
| `rhythm_preset` | fast / standard / drama，**决定节奏配方档位** |

这些字段的合法性与当前状态由 ArcReel project.json / workflow plan 判定，
本地 `check_project_profile.py` 只补查它不管的：`style` 为空、宫格未豁免。

闸门：`check_project_profile.py --stage plan`

---

## 动作：创作访谈（写故事包之前）

> 规则见 [`creative-interview.md`](creative-interview.md)。

项目决策（`content_mode` / 画幅 / `rhythm_preset`）定完，先做三组访谈，再写故事包：

1. **故事与人物**：范围、用途、必留与禁改、人物、时空、时长（先问「硬限制还是目标」）。
2. **摄影与美术**：镜头稳定度、长镜 vs 剪辑、观察距离、色调、主光与质感。
3. **声音与制作**：对白、旁白、音乐、环境音、已有资产、生成入口、内容边界。

- 默认在**聊天正文**给问题 + 三个短候选，允许混合/自由描述/委托；不调用系统选择框。
- 已知的不重问；无人物/无声音等不适用项写明依据。
- 结果回填 `build/creative_intent.md`（含「访谈记录」表），画幅/模式等仍归 `project_profile.json`。
- 每轮 4–6 题；用户答完一轮再进下一轮，不一次甩出全表。

闸门：无。这是创作输入，不是质量检查。但**关键项仍为 `open` 时不写故事包**，除非用户明确委托。

## 动作：故事包

> 写之前先读 [`director-screenwriting-playbook.md`](director-screenwriting-playbook.md) §一：
> 场景价值卡（欲望/障碍/鸿沟/策略变化/结尾价值）+ 对白行动图（每句台词在做什么）。

`build/story_package.json`：logline / 主题正反命题 / 8 个节拍（每拍有价值变化）/ 设置回收台账。

闸门：`audit_story.py --story build/story_package.json --target <秒>`

---

## 动作：节奏配方（硬闸门，写台词之前）

**这是唯一决定镜头数的一层。**

1. 从参考片的每 100 秒镜头数，或按 `目标镜数 ≈ 参考镜数 × 目标时长 / 参考时长` 定目标。
2. 写 `build/rhythm_plan.json`：每个 shot 有 `shot_id / beat_id / type / duration_seconds / speaker / line / action`。
   - `type` 只能 `speaker / reaction / insert`
   - 按档位配比（fast：4:3:3，每 10 秒至少 1 反应 + 1 插入）
   - 台词在这里就拆到 **≤14 字/句、≤20 字/镜**
3. 跑闸门：

```bash
python scripts/audit_rhythm_plan.py --rhythm build/rhythm_plan.json --preset <项目 rhythm_preset>
```

**0 FAIL 才往下走。** 它会直接指出「哪 10 秒缺反应镜」「哪镜太长」「哪句太长」。

> 格式与三档参数：`references/rhythm-plan.md`

---

## 动作：场次账本（由配方派生，不另手写）

```bash
python scripts/rhythm_to_scene_ledger.py --rhythm build/rhythm_plan.json \
    --out build/scene_ledger.json
```

每镜一场。缺 `location` / `characters` 会在输出里点名，导演层补。

---

## 动作：镜头账本

```bash
python scripts/plan_shots.py --ledger build/scene_ledger.json \
    --rhythm-plan build/rhythm_plan.json \
    --min-generation-seconds 4 --out build/shot_ledger.json
```

镜头数和成片时长以配方为准；脚本**先重跑一遍配方审计**，配方不过就不写账本，再只校验台词装不装得下（≤6.5 字/秒）。

**两种时长，不许混用**：

| 字段 | 含义 | 用在哪 |
|---|---|---|
| `duration_seconds` | **成片目标**（fast 档 2–4s） | 审片、剪辑裁切、跨层总时长 |
| `generation_duration_seconds` | **生成素材时长**（本地 H3 最短 4s） | `script_plan.duration_seconds` 下发生成 |

`--min-generation-seconds` 按模型实际下限传：先 `python scripts/arcreel_tools.py caps --project <项目名>`，取 `duration_constraints.allowed` 的第一个值，不要全局写死。成片 2 秒、素材 4 秒是**同一镜的两种口径**，剪辑时用 `set_trim` 裁回 2 秒；`audit_pipeline_counts` 会核对脚本里的生成时长与账本一致。编译时用 `compile_script_plan.py --shot-ledger build/shot_ledger.json`（或 `compile_with_recipes.py --shot-ledger ...`）读取生成时长，否则拒绝编译。

同一步生成剪辑计划（不碰媒体）：

```bash
python scripts/build_cut_plan.py --shot-ledger build/shot_ledger.json \
    --out-cut-map build/cut_map.json
# 时间线建好后补设计稿：
python scripts/build_cut_plan.py --shot-ledger build/shot_ledger.json \
    --timeline <tl-id> --out-cut-map build/cut_map.json \
    --out-design build/timeline_design.json
```

`cut_map` 是交付闸门 `episode_cut` / `episode_cut_media` 的必填输入；设计稿直接交给 `apply_timeline.py`。
**注意**：这里生成的 cut_map 只用于「生成前计划版」自检。成片交付前必须改用
`timeline_to_cut_map.py` 从官方剪辑时间线生成（时间线会改 trim/顺序，本地账本不会知道）。

闸门：

```bash
python scripts/audit_shot_plan.py --ledger build/shot_ledger.json --story build/story_package.json
```

---

## 动作：导演规划

`build/director_plan.json`：每场目的、情绪起止、表演锚点、场间过渡。

闸门：`audit_director_plan.py --plan ... --scene-ledger ...`

---

## 动作：逐镜意图

> 先读 [`director-screenwriting-playbook.md`](director-screenwriting-playbook.md) §二：
> 动作三拍（起势/发力/收势）、特写只拍一张脸、空镜要写动因、双人要有调度。
> `start_pose` 必须不同于 `end_pose`；`why_this_shot` / `change` / `dramatic_question`
> 不得跨镜套模板。

`build/shot_intents.json`：每镜四问 + 衔接字段（轴线/视线/动作/道具/光向）。

闸门：`audit_shot_intent.py --intents ... --story ... --strict-reference --shot-ledger build/shot_ledger.json [--prompts build/prompts.json]`
　　　`audit_continuity.py --intents ...`

（此时提示词可能还没编译；`--prompts` 是可选的参考图/身份交叉检查，编译后再补跑一次。）

---

## 动作：剧本 / 正式脚本

- 先写 `ep1-导演生产稿.md`（总账/锚/走表/逐镜 exec），镜头数、时长以镜头账本为准
- 用 `compile_script_plan.py --shot-ledger build/shot_ledger.json` 生成 `script_plan.json`
- 台词必须是节奏配方里拆好的短句，不允许在这里又拼回长句
- 计划里的 `script_plan_content` 若显示 ready：把本地编译出的 `script_plan.json` 投递上去（文件路径按项目配置），再重查计划
- 对账读服务器版本，不读本地副本：

```bash
python scripts/arcreel_tools.py script --project <项目名> --episode-id N
python scripts/arcreel_tools.py script-plan --project <项目名> --episode-id N
```

- **投递后改台词/提示词走官方原子编辑**，不直写剧本文件：

```bash
# 先拿当前 revision（结果里 revision 字段）
python scripts/arcreel_tools.py script --project <项目名> --episode-id N

# 一批操作（update / insert / move / remove / split），原子提交；revision 冲突会拒绝
python scripts/arcreel_tools.py patch-script --project <项目名> --episode-id N \
    --ops-file build/script_ops.json --script-revision sha256-v1:... --yes
```

  改分集标题用 `patch-meta --field title --value ...`；改源文用
  `edit-source --path source/episode_1.txt --text-file ...`；要停正在跑的批次用
  `cancel-batch --batch-id ...`（都需 `--yes`）。

闸门：`check_production_draft.py` → `check_templates.py` → `audit_recipe_usage.py` → `audit_asset_names.py` → `audit_fidelity.py`

**新项目不许手写 `script_plan.json` / `prompts.json` 绕过生产稿。**

---

## 动作：剧本 + 分镜展示（用户确认门）

> 规则见 [`user-approval-gates.md`](user-approval-gates.md)。

生产稿写好后，**不要只丢文件路径**，在同一次回复里展示：

1. 一句话说这段戏要到哪（终点）；
2. 逐镜走表（镜号 / 时长 / 景别运镜 / 画面一句 / 台词）；
3. 逐镜块（v52 §6.C 全字段）；
4. 一句说明：怎么铺垫、哪里揭示、为什么切。

- 剧本和分镜**同一轮交**，不等用户追问。
- 允许用户对两者一次性反馈；**只认可剧本不等于认可分镜**。
- 记录到 `build/approval_log.json`（用户原话 + 认可范围），不是只写「已交付」。

闸门：用户认可后才编译投递；用户要求改的，只改受影响镜头。

---

## 动作：提示词

- **提示词只能由 `compile_prompts.py` 从生产稿编译**，不接受手写 `prompts.json`
- **LibTV 12 列（v3.6.114；v3.6.115 收尾）**：生产稿 exec 写 `ai_prompt_en：<英文 AI 提示词>` 与 `action_en：<英文视频动作>`；编译器有则直接用。两条路径都把 `@[角色]` 转纯名字（渲染成「图N」会诱导分格/黑边），参考图由 `characters_in_scene` 挂；英文路径自动追加英文约束短语。详见 [`libtv-12col.md`](libtv-12col.md)
- **主体绑定**：`image_prompt` 必须按镜头账本的 `type/speaker` 写清本镜主体——speaker 镜先写说话人，reaction 镜先写反应人，insert 镜明确不出现人物；不能把生产稿的通用 `subject` 原样当画面主体
- speaker 镜的 `exec.action` 第一个名字必须是说话人；reaction 镜如果 action 里出现两个人（如「A 把东西推给 B」），在 exec 写 `focus：C1 角色` 明确这一镜拍谁，否则按第一个名字推断
- **画面里出现谁就挂谁**：双人/过肩/背景出现对方时，`characters_in_scene` 必须包含两人并在提示词点名（背影也算）；只有对方真在画外才用单人参考
- **视线/轴线**：双人写「两人相对而立、身体侧向对方、视线落在对方脸上、不看镜头；机位在轴线一侧」；单人写「侧身看向画外对手、不看镜头」
- 同场景相邻两镜的 `image_prompt` 不能逐字相同；主体镜不要复用上一镜的通用「两人对视」描述
- **正向 scene 必须是英文 AI 提示词**（去掉角色名后英文 <12 字母或中文 >8 字 → FAIL）；不写「文字/字幕/招牌/标签/logo/水印」（英文同样不写 `text/sign/label/caption/logo/watermark`）；`video_prompt.action` 不写中文、不内嵌 `Avoid:`（中文动作会被本地 H3 念出来）
- 夜景/暗室写足曝光
- `segment_break` 全 `true`

闸门：`audit_prompt_provenance.py`（来源指纹）、`audit_prompt_subject.py`（主体绑定 / 去重）、`audit_storyboard_design.py`（参考图绑定 / 视线轴线 / 文字诱导）、`audit_fl2va_action.py`（英文动作）、`audit_cut_design.py`（画面意图/剪辑动机不得复读）、`audit_shot_rhythm.py`（成片节奏/台词密度）、`audit_artifacts.py`、`audit_identity_locks.py`、`compile_prompts.py`（内含模板 A/B/E/G + 9 维词库）

---

## 动作：跨层数量对账（硬闸门）

```bash
python scripts/audit_pipeline_counts.py --project <项目目录>
```

以配方为基准，逐层核对 `shot_id`：
**配方 → 场次账本 → 镜头账本 → 逐镜意图 → 正式脚本 → 提示词**

同时核对：生产稿存在、模板 A/B/E/G 通过、提示词有 `compile_prompts` 来源指纹且 hash 未变、主体绑定/去重/文字抑制通过。

少一镜、多一镜、id 对不上、**下游文件缺失或 JSON 损坏、提示词是手写的**都 FAIL。**这一步专治「配方 30 镜、下游 14 镜」的分叉。**

只有 `run_gates.py --mode A` 明确降级时，下游「尚未生成」才记 WARN；损坏的 JSON 在 A 模式也照样 FAIL。

---

## 动作：资产

计划里的 `asset_sheets` 显示 missing 时，先问服务器缺什么（不要靠本地文件猜）：

```bash
python scripts/arcreel_tools.py pending-assets --project <项目名> [--type character]
```

按返回的条目只补缺的（付费生成，必须 `--yes`）：

```bash
python scripts/arcreel_tools.py generate-assets --project <项目名> \
    --type character [--names 老赵,林川] --yes
# 或整集扫缺图资产：
python scripts/arcreel_tools.py generate-assets --project <项目名> --episode-id N --yes
```

- `generate_assets` → `audit_asset_cards.py` → `audit_asset_layout.py` → `audit_pixel_acceptance.py --stage asset`
- `audit_asset_layout.py`：场景/道具图检出多格拼图 = FAIL（H3 会把它当第一帧）；角色多视图默认放行
- 看图签收（pass / fail / waived + note）
- 资产改过之后重查计划：`stale_ids` 会点名哪些下游要重生

---

## 动作：分镜图

- `pre_storyboard_gate.py --intents build/shot_intents.json` → 提交计划 `requested_ids` 里的单元（付费，需 `--yes`）：

```bash
python scripts/arcreel_tools.py generate-storyboards --project <项目名> \
    --episode-id N [--unit-ids E1S01,E1S02] --yes
```

- `check_letterbox.py --dir <storyboards>`（上下黑边 >8% = FAIL；暗部纹理误报用 `--waive` 并写原因）
- `audit_pixel_acceptance.py --stage storyboard`

### 局部改图（付费，能重生成就别用）

`edit_images` 是图生图局部编辑（换发色/去杂物/调光线），不改变原 `image_prompt`：

```bash
python scripts/arcreel_tools.py edit-images --project <项目名> \
    --resource-type storyboard --episode-id N \
    --edits-file build/edits.json --yes
# edits.json: [{"id": "E1S01", "instruction": "把外套改成深蓝"}]
```

项目图片供应商不支持 i2i 时官方会逐项 blocked，不会建任务。

### 宫格（仅当项目 `grid_storyboard=true` 且用户明确要）

```bash
python scripts/arcreel_tools.py generate-grid --project <项目名> --episode-id N
# 默认 list_only=true，只预览规划、不入队；确认规划和费用后：
python scripts/arcreel_tools.py generate-grid --project <项目名> --episode-id N --apply --yes
# 用户在宫格面板审阅联合图、明确同意切分后：
python scripts/arcreel_tools.py split-grids --project <项目名> --grid-ids grid_a,grid_b --yes
```

---

## 动作：视频

- `check_video_risks.py` → 高风险先试片 → `run_videos.py`
- **提交前先跑官方预检 + 报价**（不入队、不收费）：

```bash
python scripts/arcreel_tools.py preview-videos --project <项目名> \
    --episode-id N --unit-ids E1S01,E1S02
```

  逐 unit 看 `outcome`（generate / reuse / blocked）、编排时长、申请档位与预计费用；
  有 `blocked` 先修输入，别让整批零任务入队。用户确认后再正式提交，并把返回的
  `confirmed_request_durations` 原样带上（脚本可 `--out` 保存报价）。
- 正式提交（付费，需 `--yes`；把预检返回的 `confirmed_request_durations` 原样带上）：

```bash
python scripts/arcreel_tools.py generate-videos --project <项目名> \
    --episode-id N --unit-ids E1S01,E1S02 \
    --confirmed-durations build/video_quote.json --yes
```

  `--force` 只能配 `--unit-ids`（scene/selected），整集 scope 不允许强制重生。
- **批量前先挑 1 条最能暴露问题的 unit 跑完整链路**（多说话人/最长/参考图最多），验产物内容（转写对白、抽帧看人/文字/黑边），过了再批量；任务成功 ≠ 内容对
- 视频逐条提交，不整批排队（排队时间会算进单条超时）
- 出完先审片（官方联系表，只读）：

```bash
python scripts/review_footage.py --project <项目名> --unit-ids E1S01-E1S08
```

  它会打印每个单元的时长/镜头/CUT/BLACK/FREEZE 与版本候选，联系表路径在报告里；
  BLACK/FREEZE 默认只 WARN（可能是有意黑场/静帧），确认后 `--strict` 才 FAIL。
- `check_letterbox.py --dir <videos>`
- `audit_pixel_acceptance.py --stage video`
- `audit_video_subtitles.py --project ... --scan-fps 2`

> 分镜图、视频两步的黑边检查已接进 `run_gates.py`（`letterbox_storyboard` / `letterbox_video`），只查 versions.json 里的**当前版本**，不扫历史废片。

---

## 动作：剪辑 / 交付（全部走 ArcReel 官方时间线）

```bash
# 1) 建时间线（计划里 create_edit_timeline admitted 时）
python scripts/arcreel_tools.py create-timeline --project <项目名> \
    --episode-id N --name "ep1-v1" --yes

# 2) 读最新修订与 issues（blocking 必须先修）
python scripts/arcreel_tools.py timelines --project <项目名>
python scripts/arcreel_tools.py timeline --project <项目名> --timeline <tl-id>

# 2.5) 从官方时间线生成 cut_map（交付闸门 episode_cut_media 的输入；不要用账本另算一本）
python scripts/timeline_to_cut_map.py --project <项目名> --timeline <tl-id> \
    --ledger build/shot_ledger.json --out-cut-map build/cut_map.json

# 3) 改剪辑：一批原子操作（set_trim / set_volume / set_transition / hold / insert / delete / move / BGM）
python scripts/arcreel_tools.py edit-timeline --project <项目名> \
    --timeline <tl-id> --ops-file build/timeline_ops.json --yes

# 4) 出成片（默认不烧字幕；TTS 项目旁白版本按项目配置）
python scripts/arcreel_tools.py render --project <项目名> --timeline <tl-id> --yes

# 5) 要剪映草稿时
python scripts/arcreel_tools.py jianying --project <项目名> --timeline <tl-id> --yes

# 改坏了回滚：先看修订，再 restore
python scripts/arcreel_tools.py revisions --project <项目名> --timeline <tl-id>
python scripts/arcreel_tools.py restore --project <项目名> --timeline <tl-id> --revision 3 --yes
```

- **默认不加 BGM**（用户 2026-10-28 定；要加才问）。要加时先 `arcreel_tools.py bgm` 看项目已上传的 BGM，再在 `edit-timeline` 的 ops 里 `insert_bgm`
- 音频：音色绑定、音频版本、旁白生成以 ArcReel 的 speech composition / audio versions 为准，本地不另建第二本音频契约账
- 用户要「环境音」时，交付前必须**人工试听**确认有一条真的听得见的环境音轨；不能拿 BGM 充数，也不能整条原声静音把环境声一起删掉（这是听感验收，不是文件契约闸门）
- 成片出完：响度归一到 −14 LUFS；抽帧自检无字幕、无黑边、无黑帧

---

## 动作：规划状态机（只在计划卡住时用）

```bash
# 确认 script_plan 进入正式脚本（已有正式脚本时先返回丢失清单；用户同意后带令牌）
python scripts/arcreel_tools.py confirm-review --project <项目名> --episode-id N --yes
python scripts/arcreel_tools.py confirm-review --project <项目名> --episode-id N \
    --overwrite-revision <令牌> --yes

# 草稿生命周期（script_plan / 提示词编写稿）
python scripts/arcreel_tools.py open-draft --project <项目名> --episode-id N \
    --doc-type drama_script_plan --yes
python scripts/arcreel_tools.py patch-draft --project <项目名> --episode-id N \
    --doc-type drama_script_plan --draft-revision <rev> \
    --content-file build/draft.json --yes
python scripts/arcreel_tools.py promote-draft --project <项目名> --episode-id N \
    --doc-type drama_script_plan --draft-revision <rev> --yes
python scripts/arcreel_tools.py discard-draft --project <项目名> --episode-id N \
    --doc-type drama_script_plan --draft-revision <rev> --yes

# stale 分集 script_plan 重建成功后，按计划里的基线记录完成
python scripts/arcreel_tools.py complete-rebuild --project <项目名> --episode-id N \
    --expected-revision <next_action.args 里的值或 null> --yes

# 分集规划重置（危险；先不带 --confirm-consumed 拿受影响清单）
python scripts/arcreel_tools.py reset-planning --project <项目名> --yes
python scripts/arcreel_tools.py reset-planning --project <项目名> \
    --episode-id N --confirm-consumed --yes

# 数据升级失败后重跑
python scripts/arcreel_tools.py retry-migration --project <项目名> --yes
```

**`plan_episodes` 不接**：它调用项目配置的云端文本模型规划分集，属于红线。
分集手工切源文，或按本地流程写 `source/episode_N.txt`。

## 体检（不是流程顺序）

```bash
python scripts/run_gates.py --project <项目目录> --stage all \
    --emit-md build/gate_report.md
```

默认 B：缺任何输入 = FAIL。报告里的缺口表是「检查项 × 状态」，**不是**「SOP 步骤 × 状态」。
它不会告诉你下一步做什么——那是 `workflow_status.py` 的事。

---

## 三条最容易犯的错

1. **先写完整台词，再让 `plan_shots` 倒推镜头数** → 长镜、念稿感。必须先写节奏配方。
2. **只跑审计、不写配方** → 闸门全绿，成片仍不像片子。
3. **配方改了，下游不重建** → 30 镜配方配 14 镜脚本；用跨层对账拦住。
4. **背固定顺序、不看计划** → 抢跑、漏步、两套账。每步先 `workflow_status.py`。
