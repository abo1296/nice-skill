# ArcReel 引擎内部原理

> **这份文件讲「引擎怎么运转」，`arcreel-contract.md` 讲「怎么写出它能读进去的剧本」。**
> 全部内容来自**通读** ArcReel 源码得出：97 份 ADR、`GLOSSARY.md`、`PRODUCT.md`、15 个顶层提示词模板 + 95 个 partial、`lib/` 全包结构、以及全部硬编码阈值。
> 每节都标了出处，方便回查。**改 ArcReel 或排查疑难时先读这份。**

---

## 一、它是什么（自我定义）

**`PRODUCT.md`**：把内容分析、资产管理、分镜、媒体生成、费用追踪与导出组织成一条**可审核、可中断恢复**的视频生产流水线。

**五条产品原则**（原文，可直接引用）：

1. **审核优先于自动** —— 自动化产出默认可见、可修改、可单独重做
2. **代价先于执行** —— 消耗额度的操作在提交前呈现影响范围与预计费用
3. **服务端判定即状态** —— 进度/阻断/产物状态一律来自服务端权威判定，**界面不另行按文件存在性推断**
4. **术语一致优先于文案表现力**
5. **单人可完成**

> ⚠️ **第 3 条是理解一切的钥匙**：`get_workflow_plan` 是唯一权威。**不要靠 `ls` 看文件在不在来推断状态。**

**版本**：0.33.0（2026-10-08）。AGPL-3.0 + 附加条款。

---

## 二、两段式流水线（ADR 0041 / 0080）

```
源文（小说 / 成品剧本 / 商品素材）
  ↓ ①source_overview      项目级，只跑一次 → {synopsis, genre, theme, world_setting}
  ↓ ②style_analysis       上传风格参考图时跑 → 英文 style_description
  ↓ ③分集规划 episode_plan
  ↓ ④【script_plan】定「内容契约」：分镜边界 / 时长 / 台词 / 出场资产 / 原文锚
  ↓ ⑤【内容确认 gate】←── 用户显式确认（阻塞式）
  ↓ ⑥【prompt_authoring】补「视觉层」：image_prompt / video_prompt
  ↓ ⑦资产图 → ⑧分镜图 → ⑨视频 → ⑩剪辑时间线 → 成片
```

**为什么分两段**（ADR 0041 原文）：
> `script_plan` = 内容；`prompt_authoring` = 视觉，后者对前者的口播/原文内容**透传、不再重识别**。

**透传靠工程手段保真**：prompt_authoring 的输出 schema 只含 `scene_id` + 视觉字段，后端按 `scene_id`（**非列表顺序**）合并回并校验唯一 + 全覆盖 —— 「从工程上杜绝非视觉字段经 Structured Outputs 漂移」。

**ADR 0080（取代 0041 部分）**：
> **提示词编写完成后正式脚本是该集唯一的内容真相**，脚本规划是一次性输入，内容确认那一刻退出。
> 该集已有正式脚本时**确认就是覆盖**：旧分镜全部视为移除、**用户手改的提示词一并丢弃**。

**四个分叉轴**（组合决定走哪个模板）：`content_mode`（drama / narration / ad）× `generation_mode`（storyboard / reference_video）× `source_kind`（novel / screenplay）× `ad_duration_tier`

---

## 三、提示词模板系统（ADR 0077）

### 3.1 结构

```
lib/prompts/prompt_templates/
├── engine.py            Jinja2 SandboxedEnvironment + YAML frontmatter
├── builtin.py           注册表
└── templates/
    ├── text/            15 个顶层模板（= UI 上「设置→提示词模板」那 14 项）
    ├── style/           36 个风格模板（无槽位，正文就是 style 文本）
    ├── storyboard/      分镜图/视频/宫格的组装模板
    ├── asset/           资产图组装模板
    ├── reference_video/ 参考生视频组装模板
    └── partials/        95 个片段（shared/ + text/ + storyboard/ + asset/ + reference_video/）
```

### 3.2 引擎硬约束（违反直接 `TemplateError`）

| 约束 | 原文 |
|---|---|
| 槽位必须精确匹配 | 声明了没传→报错；传了没声明→报错；**声明了正文没用→加载就报错**（`未使用槽位`） |
| 条件只能判断槽位真假 | `条件仅允许槽位真值判断`、`不允许比较`、`条件不得判断轴值` |
| 循环只能在 `lists/` | `循环只允许在 lists/ 列表片段中展开列表槽位` |
| 片段名必须是字面量 | 且必须以 `shared/` 或 `{template_id}/` 开头 |
| 空变体塌缩 | 块级引用渲染为空时**整行连同换行一起消失**（所以 25 个资产变体里大量空文件不留空行） |
| 换行归一 | `连续三个及以上换行塌缩为两个`、片段文件不带前导空行也不带尾换行 |

### 3.3 ⭐ `instructions` 插槽 —— 贯穿 12 个模板

```jinja
{% if instructions %}{{ partial("shared/additional_instructions") }}{% endif %}
```

**可以往任何环节注入附加指令**（剧本规划 / 提示词编写 / 广告脚本 / 分集规划…）。**不用改代码。**

出现处：`draft_repair`、`ad_storyboard_script`、`reference_video_script_plan`、`drama_prompt_authoring`、`drama_script_plan`、`narration_prompt_authoring`、`ad_reference_video_script`、`episode_plan`、`ad_storyboard_prompt_authoring`、`reference_video_prompt_authoring`、`ad_reference_video_prompt_authoring`、`narration_script_plan`

### 3.4 ⭐ `protected` 标记 —— 哪些动得了

| 状态 | 文件 | 含义 |
|---|---|---|
| **`protected: true`** | `additional_instructions`、`media_style`、`overview_block`、`text_style`、`writing_syntax`、`lists/asset_appearance_blocks`、`lists/asset_name_blocks`、`lists/asset_registry_blocks` | 系统托管 |
| `protected: false` | **其余全部**（含 `drama_prompt_authoring`、**36 个风格模板**） | **可覆盖** → 走 `deploy/local-patches/` |

**覆盖机制**：`deploy/local-patches/<file>` + `docker-compose.yml` 加一行挂载 → **`docker compose up -d` 重建容器**。
（新增挂载必须重建；改**已挂载**的文件只需 `docker restart`。）

---

## 四、⭐ 风格模板系统（36 个，此前完全没吃透）

**机制**（ADR 0023）：`resolve_template_prompt(id)` 渲染出整段画风 prompt → **展开写进项目 `style` 字段（快照）**。
**模版升级不传导老项目。**

- 目录：`templates/style/{序号}_{category}_{slug}.md`，`category ∈ {live, anim}`
- **正文就一行**，那就是 style 文本。`protected: false`（全部可改）
- 项目 `style_template_id` 存的是去掉 `style/` 和序号前缀的 id

### 实拍类（live_*，18 个）

| id | 标题 | 正文 |
|---|---|---|
| `live_cinematic_ancient` | 精品古装 | 精品古装真人短剧风格，专业打光，高质量电视剧质感 |
| `live_zhang_yimou` | 张艺谋 | 参考张艺谋电影风格，极致用色，强烈构图，仪式感叙事 |
| `live_ancient_xianxia` | 古装仙侠 | 精品古装仙侠真人电视剧临江仙风格，美白滤镜… |
| **`live_premium_drama`** | 精品短剧 | **真人电视剧风格，精品短剧画风，大师级构图** ← ⭐ 短剧默认，**强锚"真人"** |
| `live_cinema` | 院线电影 | 参考院线电影，真人电影风格，达芬奇专业调色，大师级构图，电影色调 |
| `live_spartan` | 斯巴达史诗 | 斯巴达勇士风格，角斗士风格，史诗级大片质感，戏剧性的光线，浓重的明暗对比 |
| `live_bladerunner` | 银翼杀手 | 银翼杀手2049风格，极简野蛮主义赛博朋克，只用一种颜色来统治画面… |
| `live_got` | 权力的游戏 | 参考权力的游戏电视剧画风，**冷色史诗写实**，中世纪权谋氛围，粗粝真实质感，**低饱和电影调色** |
| `live_breaking_bad` | 绝命毒师 | 参考绝命毒师电视剧画风，犯罪题材美学，南美风格滤镜，真实质感滤镜 |
| `live_kdrama` | 韩剧偶像 | 韩剧偶像剧风格，干净高级的商业影像，柔光美颜，偶像剧式浪漫氛围 |
| `live_kurosawa` | 黑泽明 | 黑泽明风格，高对比黑白质感，强烈自然元素，动态构图，戏剧化光影，人性史诗感 |
| **`live_nolan`** | 诺兰 | **诺兰风格，IMAX大画幅质感，冷蓝灰色调，极其锐利的画面，深沉严肃的氛围，精密的光线控制** ← ⭐ 高对比冷硬 |
| `live_tarantino` | 昆汀 | 昆汀风格，高对比度，暴力美学，大胆的构图 |
| `live_lynch` | 大卫林奇 | 大卫林奇风格，在看似平淡无奇的日常表象下，隐藏着极度诡异、荒诞、令人毛骨悚然的超现实梦魇 |
| `live_anderson` | 韦斯安德森 | 韦斯安德森风格，糖果色马卡龙配色 |
| `live_wong` | 王家卫 | 王家卫风格，慵懒暧昧的氛围，颗粒感胶片，东方都市孤独美学 |
| `live_shaw` | 邵氏武侠 | 参考港式武侠电视剧风格，邵氏电影风格，电影感 |
| `live_cyberpunk` | 真人赛博朋克 | 参考真人赛博朋克电影，电影质感，极致高清画质 |

### 动画类（anim_*，18 个）

`anim_3d_cg` / `anim_cn_3d`（国风3D）/ `anim_kyoto` / `anim_arcane`（双城之战）/ `anim_us_3d` / `anim_ink_wushan`（雾山五行）/ `anim_ink_papercut` / `anim_felt`（羊毛毡）/ `anim_clay` / `anim_jp_horror` / `anim_kr_webtoon` / `anim_zzz` / **`anim_ghibli`（吉卜力·宫崎骏）** / `anim_demon_slayer` / `anim_cyberpunk` / `anim_bloodborne` / `anim_itojunji` / `anim_90s_retro`

### ⚠️⚠️⚠️ 这一节是本文件最重要的一条

**实测教训（2026-10-15）：**

- 「一碗粥」项目 `style` = **「真人电视剧风格，精品短剧画风，大师级构图」** = **`live_premium_drama` 的正文** → 角色图**照片级写实** ✅
- 「断供」项目我**没用模板**，自己编了「高对比冷硬社会派**写实影像**，低饱和冷灰调，硬光强阴影…」 → 角色图渲成 **2D 卡通设定图** ❌

**根因**：角色 sheet 的模板正文通篇是「资产图 / 3 列 3 行网格 / 三视图 / 纯白背景」这类**设计稿词汇**，模型据此倾向"角色设定图"。**「写实影像」压不住它，必须有「真人」这种强锚词。**

**硬规则**：
> **`style` 字段优先选 `live_*` 内置模板，不要自己编。**
> 自己编时，**必须包含「真人」或「真人实拍」**这类强锚词，否则人物会渲成插画。

**怎么设**：Web UI「项目设置 → 风格 → 更换」选模板；或 REST `PATCH /api/v1/projects/{name}` 传 `style`/`style_template_id`。
⚠️ **`style_template_id` 与 `style` 是两个字段**：UI 按 `style_template_id` 显示缩略图，**真正进提示词的是 `style` 文本**。
（所以会出现"UI 显示吉卜力、实际生成用另一段文本"的不一致 —— 只改一个字段就会这样。）

---

## 五、⭐ 分镜切分机制（`drama_script_plan`）

**没有字数/动作数的量化公式。** 实际判据：

| 判据 | 原文 |
|---|---|
| **粒度单位** | `每个分镜应为一个独立的视觉画面、可在指定时长内完成；避免在一个分镜内安排多个动作或画面切换` |
| **时长档位** | `duration_seconds` 必须落在模型 `supported_durations` 内 |
| **口播下界（唯一量化）** | `先估算该场 utterances 念完约需的秒数（语速约 5 字/秒），取不低于这个秒数的最接近档位…不删减台词` |
| **切分边界** | screenplay：`沿用剧本自带的场次 / 场景切换…不要重新切碎作者的场次`；novel：自行判断时空跳转 |

> **`N` 不预先规定**，由「原文叙事单元 × 一个画面一个动作 × 口播时长下界」共同决定。

**`source_text` 允许为空是设计**：
> `逐字摘录本分镜对应的原文片段，尽量与原文一致、宁缺毋造（无把握可留空）`

⚠️ **这就是「旁白为什么不在 source_text 里」的官方答案** —— 它只是**追溯锚**，旁白的正式归宿是 `utterances`。
所以 `fill_utterances.py` 靠「文本出现在 source_text 里」归属，**遇到旁白必然匹配不上**，需要按位置推断补。

**口播下界是单向的**：`取不低于这个秒数的最接近档位`、`这是单向下界`、`不删减台词`。
落盘前有机械校验 `_assert_drama_script_plan_durations`，越界 fail-loud。

---

## 六、⭐ 发声归属（ADR 0089，取代 0040 部分）

**一次视频生成的单位，发声归属唯一**：

| 归属 | 由谁承载 |
|---|---|
| 只有台词 | **视频模型原生人声** |
| 只有画外音 | **不进视频提示词**，由 TTS / 后期配音交付 |
| 无人声 | silent |

> **同一单位里台词与画外音并存 = 阻断生成的违约。**
> 落盘时标记需重新规划或进待修复草稿；改好前不能生成。

**实现**：`lib/speech/speech_composition/__init__.py:190`
```python
owners = {entry.owner for entry in utterances}
if owners == {CHARACTER, NARRATOR}: → SpeechProblemCode.MIXED_SPEECH
```
问题码：`mixed_speech` / `needs_replan` / `parse_failed` / `empty_speaker`
动作：`replan_unit` / `fix_input` / `assign_speaker`

⚠️ **报错文案只有 `speech_admission` 几个字母，看不出原因** —— 必须读 `params.speech_admission.problems[].code`。

**旁白交付方式是必填项目配置**：`post_production`（默认，不出配音）/ `use_tts`。
**TTS 项目创建时以全局默认预填音色与语速，此后改全局默认不影响这个项目。**

---

## 七、⭐ `@[名称]` → 「图N」的替换机制

**双重绑定**（`shared/image_prompt_writing_guide.md` 原文）：
> 用 `@[登记名]` 指认，**并把同一名字写进本条目的引用字段**：生成端按参考图顺序把它换成「图N」，未登记或未写进引用字段的名字**只会按原文发送**。

**装配序**（`lib/artifacts/generation_input.py`）：
```
商品（先资产图、再原图；无资产图只用原图）
  → 角色 → 场景 → 道具（各按字段序）
  → 上一分镜图（最后一个 slot）
整条按路径去重、保留首次出现
```

**「上一分镜图」的触发条件**：`index > 0 且当前分镜不是 segment_break`
→ **场景切换点不引用上镜构图**（避免跨场景污染）
→ 声明行写法：`图N为上一分镜图，只参考构图与色调`（它**没有名字**，不能被 `@[]` 指认）

**声明行**由类型分组成句：`图1、图2为角色参考图；图3为上一分镜图，只参考构图与色调。`

**超限先裁后编号**：`编排层须先经 clamp_reference_images 按后端上限裁剪、再编号，声明行才不会指认没发出的图`。

**缺绑的后果**（`storyboard_warn_mention_unbound`，只 warn 不阻断）：
> 分镜 {unit_id} 的画面描述引用了 @[{name}]，但它未登记为资产或不在该分镜的引用字段里：**不会编号为图N，将按名字原样发送**

**阻断级**（这些会拒绝生成）：`reference_asset_unregistered`（未登记）、`reference_asset_missing`（缺资产图）、`asset_original_missing`（原图读不到）、`script_prompt_pending`（提示词待生成）

---

## 八、枚举值（此前查不到）

**`shot_type`（9 值）** —— `lib/script/script_models.py`
```
Extreme Close-up / Close-up / Medium Close-up / Medium Shot / Medium Long Shot
Long Shot / Extreme Long Shot / Over-the-shoulder / Point-of-view
```

**`camera_motion`（16 值）**
```
Static / Pan Left / Pan Right / Tilt Up / Tilt Down / Zoom In / Zoom Out
Push In / Pull Out / Truck Left / Truck Right / Pedestal Up / Pedestal Down
Orbit / Tracking Shot / Shake
```

**漂移归一**：`_`/`-` 折叠为空格、多空格合一、casefold。
**词表外的值不语义映射，降级为默认**（`Medium Shot` / `Static`）并 warn。

**转场（20 种）** —— `lib/edit_timeline/model.py:59`
`dissolve` / `fade_black` / `fade_white` / `push_{left,right,up,down}` / `wipe_{left,right,up,down}` / `circle` / `curtain_{horizontal,vertical}` / `mosaic` / `blur` / `radial` / `gradient_wipe` / `squeeze`
**硬切不在词表里 —— 不设转场就是硬切。**

---

## 九、资产图与分镜图的组装（`templates/asset/sheet.md` / `storyboard/image.md`）

**资产图固定骨架**：`style → title → description → layout → guard → Avoid`

| type | layout 正文 | style 注入 | guard |
|---|---|---|---|
| `character` | 横版 16:9 三视图，纯白背景：正面/正侧/背面水平排列 | ✅ | 三面板外观完全一致 |
| `character_derivative` | *（空）* | *（空）* | 保持原图三视图版式不变…与原图一致 |
| `scene` | 单张环境全景建立镜头 | ✅ | — |
| `prop` | 单张道具资产图，纯净浅灰背景 | ✅ | — |
| `product` | 单张商品资产图，纯净浅灰背景、均匀棚拍布光 | *（空）* | 忠实真实商品；**去手/模特，但保留包装上的人像图案** |

> ⚠️ 本机把 `character` 的 layout 换成了 **3×3 九宫格**（`deploy/local-patches/layout_character.md`），
> 第 1 行全身三视图 + 后 2 行 6 个中近景头部角度。这是**本机定制，非上游**。

**分镜图骨架**：`Style/Visual style → Reference_Images → Scene/Composition → Avoid`
**分镜视频骨架**：`Voice_Profiles（可选）→ Action → Camera_Motion → Ambiance_Audio → Dialogue（可选）→ Avoid`

**`Avoid` 行**（`split_avoid_lines`）：ComfyUI 有负向节点绑定须单独拆出。
- 图片：`水印、多余文字、Logo`
- 视频：`BGM、文字字幕、水印、Logo`
- **生成端已自动追加，Agent 不要手动写**

---

## 十、产物时效（ADR 0062）

- 产物清单 `.arcreel_artifacts.json` 只登记**身份 + 路径 + 生成依据摘要**，**不存状态**
- 四态 `current / stale / missing / blocked` 在**读取时**比对得出
- **basis 只收正式内容与直接上游产物**：供应商、凭证、模型、分辨率、seed、prompt 渲染器版本**一律不进 basis**（改配置不该把一屋子画面集体判旧）
- **旁白音频例外**：发声参数与旁白正文一同进 basis
- **`stale` 仍可用**（`usable = current ∪ stale`）；不指定 ID 的生成调用**只补 missing**
- ⚠️ **`blocked` 一律 fail loud，不降级成 missing** —— 「把读不出来当作没有，会把一次故障变成一次自动付费」

---

## 十一、⚠️ 硬编码阈值清单（改配置时先来这里查）

| 常量 | 值 | 位置 |
|---|---|---|
| **`IMAGE_POLL_TIMEOUT_SECONDS`** | **1800** | `custom_provider/declarative_image_backend.py:44`、`comfyui/comfyui_image_backend.py:53` |
| `ARTIFACT_DOWNLOAD_MAX_WAIT_SECONDS` | 1800 | `backends/backend_runtime.py:801` |
| `DEFAULT_TASK_WAIT_TIMEOUT_SEC` | 3600 | `generation/generation_queue_client.py:70` |
| `VIDEO_POLL_INTERVAL_SECONDS` | 5.0 | `backends/backend_runtime.py:57` |
| `TASK_WORKER_LEASE_TTL_SEC` / `HEARTBEAT` / `POLL` | 10 / 3 / 1 | `generation/generation_queue.py:343-345` |
| `DEFAULT_MAX_OUTPUT_TOKENS`（文本硬上限） | **64000** | `backends/text_backends/base.py:173` |
| `VIDEO_ARTIFACT_MAX_BYTES` / `IMAGE·AUDIO` | 2 GiB / 256 MiB | `backends/artifact_download_guard.py:33-35` |
| 参考图合计 / 单张上限 | 8 MiB / 4 MiB | `references/reference_compression.py:31-32` |
| 参考音频 | ≤15 MiB，2–10 秒 | `speech/audio_utils.py:18-20` |
| `REFERENCE_UNIT_DURATION_RANGE` | (1, 300) | `script/script_models.py:749` |
| 分镜 `duration_seconds` | ge=1, le=60 | `script/script_models.py:254/532/687` |
| `MIN/MAX_EPISODE_TARGET_DURATION` | 10 / 600 | `episode/episode_target_duration.py:29-30` |
| `DEFAULT_SPEECH_RATE_UPS` / MIN / MAX | 5.0 / 0.001 / 20.0 | `speech/speech_rate.py:25,49,50` |
| `PLANNING_WINDOW_CHARS`（分集窗口） | 50000 | `episode/episode_planner.py:91` |
| `FINAL_CUT_FPS` / `_SHORT_EDGE` | 30 / 1080 | `final_cut/render_plan.py:25,28` |
| `RENDER_LANE_CONCURRENCY` | 1（不可配） | `generation/render_lane.py:12` |
| `DEFAULT_SOURCE_VOLUME` / `VOICEOVER_SOURCE_VOLUME` / `DEFAULT_BGM_VOLUME` | 1.0 / 0.3 / 0.25 | `edit_timeline/model.py:19,22,25` |
| `_DEFAULT_SHOT_TYPE` / `_DEFAULT_CAMERA_MOTION` | Medium Shot / Static | `script/script_models.py:76-77` |
| `CURRENT_PROJECT_SCHEMA_VERSION` | 18 | `project/project_schema.py:7` |
| 字幕基线（竖屏）size / max_line_width / transform_y | 12.0 / 0.82 / −0.75 | `subtitle_style/baseline.py:29` |
| `JIANYING_FONT_PX_PER_SIZE` | 5 | `subtitle_style/baseline.py:12` |

**算字幕单行上限**：`em = size × 5 × min(w,h) / 1080`；`usable = w × max_line_width`；`上限 = usable / em`
→ **9:16 1080×1920 = 14.8 个全角字/行**
→ 16:9 1920×1080 = 28.8 字/行

---

## 十二、踩坑痕迹（作者写在规则里的血泪）

| 规则 | 踩过的坑 |
|---|---|
| **`video_prompt` 禁用「增加/删除/去掉/修改/替换/改成/延长/续写」** | 「部分模型**按 prompt 措辞判定任务类型**，带这些词会把参考生视频误判成视频编辑或视频延长，而**误判在异步生成阶段才报错——任务已排队、已计费**」 |
| `同一地点的连续单元逐条重复引用同一个场景资产，不能只在第一个单元写一次` | 模型只写一次 → 相邻单元地点漂移 |
| `画面描述里不得出现游离的 { 或 }` | 花括号被解析器吃掉 |
| `每个 unit 内只能有一种发声归属` | mixed_speech |
| `不要默认选最短档` / `不删减台词` | 曾为凑短时长删台词 |
| `不要生硬插入「下集预告」字样的旁白` | 生成质量补丁 |
| YAML 宽度设成 1000000 | PyYAML 默认 80 列会把提示词折行 |
| `text_parser` 入口去 BOM + NFC 归一 | 「粘贴拼接会把它带到任意行首…同一份正文在编辑器与执行期派生出不同的参考图」 |
| 群演不进 `characters_in_scene` | 泛指群演被误登记成角色 |

---

## 十三、其余要紧规则（散装）

- **改 `image_prompt`/`video_prompt` 不会自动作废旧画面** —— 必须紧接着重新生成
- **生成工具传 `[]` 非法**（≠「全部」）；视频点名重做**必须另传 `force: true`**，否则只补缺
- **集 ID ≠ 第几集**（ADR 0096）：只分配不复用；对用户说播出位置与标题，集 ID 留在工具调用里
- **批量视频准入全有或全无**（ADR 0061）：任一目标有问题 → **一个任务都不入队**；**不要把整批拆成小批先跑一半**
- **产物已在供应商侧生成只是没取回** → 用 `POST /tasks/{id}/retry-download`，**不要重发生成**（会再建付费任务）
- **`task_state == interrupted` 盲目重试可能重复计费**
- **`patch_project` 三分支互斥**：`table/entries`、`settings`、`overview` 三选一
- **`settings` 白名单**：`episode_target_units` / `episode_target_duration` / `source_language` / `brief` / `narration_voice` / `narration_speed` / `character_voice_binding`
- **`overview` 白名单**：`synopsis` / `genre` / `theme` / `world_setting`
- **改 `style` / `aspect_ratio` / 后端** 走 REST `PATCH /api/v1/projects/{name}`
- **工具参数严禁带 `projects/{...}/` 前缀**
- **待修复草稿（`invalid draft`）**：产出违约 → 存 quarantine → `text/draft_repair` 修 → 重新校验 → 才晋升正式文件
- **参考图压缩只动上传副本**，源资产与产出保持全质量
- **剪映导出只面向中国大陆版剪映**，CapCut 兼容性未验证
