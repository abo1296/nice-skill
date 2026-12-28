# 桥接层：外部 skill → ArcReel

> **为什么有这份文件**：`分镜大师` / `分镜导演` / `scriptwrite` 以及 vendor 里的那几个技能，产出格式**都不是 ArcReel 的格式**。
> 以前只能靠"人肉翻译"，现在通读了 ArcReel 源码（见 `arcreel-internals.md`），知道**每个设计该往哪个字段灌**了 —— 这份文件就是那张映射表。
>
> **核心结论**：**光把设计写进源文没用**（`scene_description` 是非保真字段，会被 ArcReel 的 LLM 重写）。设计的落地只有三条路：**注入 `instructions`** / **事后 `patch_episode_script`** / **改模板规范**。

---

## 一、ArcReel 的 13 个注入点

| # | 层级 | 注入点 | 字段 / 机制 | 谁写 | 能灌什么 |
|---|---|---|---|---|---|
| ① | 项目 | `style` | REST `PATCH /projects/{name}` | 用户 | 36 个内置模板 或自编文本（**必须含「真人」强锚词**） |
| ② | 项目 | `overview.*` | `patch_project` | Agent | `synopsis`/`genre`/`theme`/`world_setting` —— **注入每个生成提示词** |
| ③ | 项目 | 资产 `description` | `patch_project` | Agent | 角色/场景/道具外观 |
| ④ | 项目 | `voice_style` / `character_voice_binding` | `patch_project` | Agent | 音色质感 / 绑定方式 |
| ⑤ | **全局** | **`instructions`** | **3 个生成工具** | Agent | **附加指令，≤4000 字符** ← 见下节 |
| ⑥ | 全局 | `protected: false` 的模板 | `deploy/local-patches/` | 本机改动 | **直接改写作规范本身** |
| ⑦ | 分镜 | `scene_description`（源文） | 剧本 | 编剧 | 进 script_plan，**会被 LLM 重写** ⚠️ |
| ⑧ | 分镜 | `image_prompt.scene` / `.composition.{shot_type,lighting,ambiance}` | `patch_episode_script` | Agent | **最终画面提示词** |
| ⑨ | 分镜 | `video_prompt.{action,camera_motion,ambiance_audio}` | `patch_episode_script` | Agent | **最终视频提示词** |
| ⑩ | 分镜 | `characters_in_scene` / `scenes` / `props` | `patch_episode_script` | Agent | **参考图绑定**（`@[]` 必须同时写这里） |
| ⑪ | 分镜 | `duration_seconds` | `patch_episode_script` | Agent | 镜头时长（受模型档位约束） |
| ⑫ | 时间线 | `edit_timeline` 12 种操作 | `scripts/apply_timeline.py` | Agent | **转场**/定格/音量/配乐 |
| ⑬ | 骨架 | `shared/*.md` 写作规范 | `deploy/local-patches/` | 本机改动 | **改所有环节的规则** |

### ✅ 已落地的本机改动（`deploy/local-patches/`）

| 日期 | 文件 | 改了什么 | 解决了什么 |
|---|---|---|---|
| 2026-10-15 | `reference_image_numbering.py` | `PREVIOUS_STORYBOARD_REFERENCE_DESCRIPTION`：`"只参考构图与色调"` → `"作为上一镜的直接延续：构图与色调保持一致，且人物位置、姿态、朝向、光源方向须与上一镜吻合"` | **上一分镜图原先被明令「不要参考内容」** —— 人物位置/姿态/光向全靠自由发挥，是"每镜都对、连起来看不懂"的技术性根因 |
| 2026-10-15 | `generate-storyboard_SKILL.md` | ArcReel 自带 skill 文档同步改口径（3 处） | 代码改了、文档没改 → 下一个读 skill 的 agent 被误导 |
| 2026-10-15 | `declarative_image_backend.py` | `IMAGE_POLL_TIMEOUT_SECONDS` 1800 → 7200 | shim 单线程，并发第 5 个要等 35 分钟，必超时 |

生效方式：**新增挂载要 `docker compose up -d`；改已有挂载的文件只需 `docker restart`**。
验证方式：`get_prompt_preview`（只读、不花钱、与执行路径同一渲染出口，逐字等于实际发出的提示词）。

---

## 二、⭐ 注入点⑤：`instructions` 怎么用

### 2.1 三个入口（工具 + 参数）

| 工具 | 该灌什么 | 为什么 |
|---|---|---|
| `plan_episodes` | 分集策略（如「按章节对齐切分」） | 定集边界 |
| **`generate_script_plan`** | **叙事纪律**：分镜切分粒度、台词归属、节奏 | 它产出 `source_text`/`utterances`/`segment_break` |
| **`generate_episode_script`** | **视觉纪律**：镜头设计、表演、运镜 | **它写出 `image_prompt` / `video_prompt`** ← 导演层主要灌这里 |

### 2.2 硬约束（已实测，2026-10-15）

- **最长 4000 字符** —— `server/text_generation.py:124 MAX_INSTRUCTIONS_LEN = 4000`，超了直接报错
- **注入位置：提示词最末尾** —— 模板 `templates/text/drama_prompt_authoring.md:74` 是
  `{% if instructions %}{{ partial("shared/additional_instructions") }}{% endif %}`，
  而 `partials/shared/additional_instructions.md` 正文就是 `# 附加指令\n{{ instructions }}`
- **逐字注入** —— 实测 `ins in rendered == True`，不做转义、不折叠空行
- **空 / 空白 / None 视同未传** —— `{% if %}` 门挡掉，整个分节不渲染
- **遵循强度由正文表达** —— 需要强约束就在正文里写明「必须」「不得」
- **每条生成链路各有一个 instructions 槽** —— `drama_prompt_authoring` / `drama_script_plan` /
  `narration_*` / `ad_*` / `episode_plan` / `draft_repair` 都有，**灌错模板＝灌错工具**
- ⚠️ **经 MCP 工具调用时不落盘** —— 持久化只走 Web UI 的 REST 路由
  （`server/services/project/episode_instructions.py`），存成集条目上的
  `prompt_authoring_instructions` / `script_plan_instructions` 并在 UI 里预填。
  **Agent 每批调用都要自己重新带上。**

#### 免费验证法（不花 token、不写项目）

`generate_episode_script` 的 `dry_run=true` 只在**有待编写条目**时返回提示词；条目都写完时先被
`no_pending_authoring` / `prompt_overwrite_required` 挡下。要空跑验证注入，直接用 ArcReel 自己的引擎：

```bash
docker cp _probe.py deploy-arcreel-1:/tmp/ && docker cp _ins.txt deploy-arcreel-1:/tmp/
docker exec -w /app deploy-arcreel-1 /app/.venv/bin/python /tmp/_probe.py
```

```python
from pathlib import Path
from lib.prompts.prompt_templates.engine import PromptTemplates
pt = PromptTemplates(Path("/app/lib/prompts/prompt_templates/templates"))
slots = dict(target_language="中文",
             project_overview={"synopsis": "-", "genre": "-", "theme": "-", "world_setting": "-"},
             style="-", style_description="-", aspect_ratio="9:16", aspect_ratio_label="竖屏构图",
             assets={"characters": [], "scenes": [], "props": []},
             scenes_content="-", episode=1, instructions=None)
a = pt.render("text/drama_prompt_authoring", **slots)
b = pt.render("text/drama_prompt_authoring", **{**slots, "instructions": ins})
assert ins in b          # 逐字注入
```

实测基线：不带 = 3091 字符、无「附加指令」；带 = 5126 字符、增量 2035 = 2026（正文）+ 9（`# 附加指令\n\n`）。

⚠️ **解释器陷阱**：容器里必须用 `/app/.venv/bin/python`，`/usr/local/bin/python` 缺 `arcreel_market_core`。

### 2.3 可复制的模板

#### 模板 A · 表演纪律 → `generate_episode_script`

> 来源：vendor `emotion-performance-director`（减法式微表情）
> 解决的问题：**AI 生视频最大的翻车点是"面瘫"** —— 模型默认给一张漂亮但静止的脸

```
【表演纪律】每个分镜的 image_prompt.scene 必须写出至少两个可观察的身体维度。
只写身体事实，禁止写情绪形容词（害怕/愤怒/震惊），禁止写导演术语（表演出绝望感）。

五个维度（至少取两个）：
· 眼睛：视线落点（看屏幕/看对方的嘴/看地面/看门）、瞳孔缩紧或放大、眨不眨眼、有没有泛红
· 呼吸：胸口起伏、鼻翼张开、停一拍（最有力）、屏息、长呼气、短促吸气
· 手：小幅明确动作（指尖在桌沿敲两下停住、手指从键盘抬起悬停、攥拳、指甲压进掌心、指节泛白）
· 姿态：重心前倾或后仰、肩膀塌下或绷紧、脖颈前伸、后退半步、身体侧转
· 节拍：同一动作快慢不同意思完全不同（"笑了一下又赶紧收回去"）

写法示例：
· 不写「他很害怕」→ 写「瞳孔缩紧，肩膀僵住，右脚向门口退了半步，攥拳时指甲压进掌心」
· 不写「她在犹豫」→ 写「手抬起又放下，指尖在桌沿敲了两下停住，眼睛先看门又看手机」
· 不写「他松了一口气」→ 写「肩膀塌下来，一直绷着的下颌线松开，长长呼出一口气」

两条硬规则：
一镜只承载一个主要动作（可含起—停—收三小拍），不要把"先做A再做B再做C"写进同一镜。
远景不写微表情，近景才写；情绪烈度跨镜必须递进，不允许从 3 分直接跳到 9 分。

倾听纪律（v3.6.119 收 tygg）：倾听者可在听到关键内容、察觉语气或看见对方行动时自然回应，不统一等待整句说完；听者反应与说话并行，不抢台词，也不逐句机械点头。
```

#### 模板 B · 运镜与构图 → `generate_episode_script`

> 来源：vendor `cinematic-camera-script` + ArcReel 的枚举定义
> 解决的问题：模型默认全 `Static` / `Medium Shot`

```
【运镜与构图纪律】

shot_type 只能取以下 9 个值之一，不得自造、不得写中文：
Extreme Close-up / Close-up / Medium Close-up / Medium Shot /
Medium Long Shot / Long Shot / Extreme Long Shot / Over-the-shoulder / Point-of-view

camera_motion 只能取以下 16 个值之一，不得自造、不得写中文：
Static / Pan Left / Pan Right / Tilt Up / Tilt Down / Zoom In / Zoom Out /
Push In / Pull Out / Truck Left / Truck Right / Pedestal Up / Pedestal Down /
Orbit / Tracking Shot / Shake

选值依据情绪：
· 紧张猜疑 → 慢推 Push In（延迟满足）
· 恐惧突袭 → Shake
· 悲伤孤独 → 拉远 Pull Out
· 亲密/爱   → 缓推 Push In + Close-up
· 爆发/爽点 → 快推 Push In 后骤停
· 权力威压 → 仰角 + 缓推
· 开场建立 → Medium Shot 或更远
· 刻意的静止 → Static ← ⚠️ **见下方【何时故意不动】**

三条硬规则：
一、camera_motion 一个分镜只取一个值，不叠加。
二、action 只写主体与环境的运动，**镜头运动一律交给 camera_motion**，不要写进 action。
三、composition.lighting 必须写具体光源+方向+色温（如「左侧窗户透入的暖黄色晨光（约 3500K）」），
    可附摄影质感术语（浅景深/逆光剪影/丁达尔光柱/轮廓光勾边/35mm 胶片颗粒）；
    composition.ambiance 只写可观察的环境效果（薄雾弥漫/尘埃在光柱里翻飞）。
    禁止「光影神秘」「氛围唯美」「电影感」这类抽象词。

【何时故意不动 —— Static 是决策，不是省事】⚠️ 2026-10-16 补

开头那句「解决的问题：模型默认全 `Static`」意味着：**你不说，模型也可能给你 Static**。
但那是**默认**，不是**设计** —— 设计稿里若有「全片零移动 / 固定机位」这类决定，
**必须走这里显式声明**，否则它只是碰巧对了，下一镜模型可能自己动起来。
**能说出理由才准用**：

· **器物／手工艺／静物题材** —— 器物与手是画面里唯一的动体；镜头不动，观众才看得清「慢」
· **动作不可打断** —— 人物在做一件被打断就废掉的事（点火／落笔／合眼／接住），镜头一动就散
· **制造节奏方差** —— 全片只留一处运镜、其余全 Static，**方差本身就是节奏**
  （对应 v5.2 §6.A：走表要能指出最长镜／最短镜的编号与理由）
· **尾镜定格** —— 让观众把最后一眼看完

⛔ **反例（不许拿 Static 充数）**：该有情绪变化的地方不动；连续多镜全 Static 且说不出理由；
把「模型默认就是 Static」当成自己的设计。**说不出理由的静止 = 没做运镜决策。**

⚠️ **落地路径**：这条属于**全片级**约束，源文里写不进（`scene_description` 非保真会被重写）——
走**注入点⑤**，在调 `generate_episode_script` 时随【模板 B】带进 `instructions`（**每批都要重复带**）。

【色温按叙事段落取值】不要每镜随手编一个 K 值——整集按段落走一条曲线：
· 钩子·冷开场（先给结局/悬念空境） 5000–5500K 冷灰
· 钩子·日常违和（暖调日常开场）     4200–4500K 暖黄
· 铺垫段（羁绊最深、最暖）          3500–3800K 暖橙
· 引爆·转折瞬间                     5000–5500K 冷灰 ← 暖色消失＝价值翻转的视觉信号
· 引爆·余韵/闪回                    3000–3500K 黄昏暖
非写实风格（动画/漫剧）用色板偏移描述替代 K 值，情绪逻辑相同。
**同一场戏内色温必须恒定**，跨场才允许换档——这条与【模板 E】的光源一致互为校验。
```

#### 模板 C · 叙事与切分纪律 → `generate_script_plan`

> 来源：vendor `screenwriting-pro` + ArcReel 的切分机制
> 解决的问题：分镜切太碎/太粗、台词归属丢、场次被切碎

```
【叙事与切分纪律】

切分粒度：每个分镜必须是一个独立的视觉画面、可在指定时长内完成。
禁止在一个分镜内安排多个动作或画面切换。
时长必须落在模型支持的档位内；有台词的镜头，时长不得低于台词念完所需秒数（语速约 5 字/秒）。

场次边界：沿用剧本自带的场次，不要重新切碎作者的场次。
segment_break 只在"地点变了 / 时间变了 / 场景切换了"时标 true。

台词归属：每句台词的 speaker 必须出现在该分镜的 characters_in_scene 里，否则会被整条丢弃。
泛指群演不进 characters_in_scene（但说话人照填原文称呼）。
内心独白写成台词挂角色名下，不要写成"旁白"。

口型纪律（2026-10-17 收 Toonflow videoPromptCraft）：
· 普通对白只有说话者对口型。
· 内心独白（OS）/ 画外音（VO）/ 旁白（narration_vo）时，画面人物**不随声音张嘴**；
  听者反应镜不把说话人转移过去。

叙事纪律（来自麦基）：
· 每场戏必须发生价值转折（从 X 变到 -X）；没有转折的场次应当删除或合并
· 删除后不改变人物选择或局势的场次，优先删掉
· 主角不能靠巧合获胜；关键胜负要来自选择/能力/代价/已铺设的规则
· 爽点之后必须产生新代价，不要单向抬升

多人受伤纪律（v3.6.119 收 tygg）：多人受击按各自位置与受力独立响应，旁人不因同一攻击无故同步倒下；倒地者没有明确的新事件不得重新加入行动；群体/范围作用以剧情明确写出为前提。
```

#### 模板 E · 首帧纪律 + 跨镜连续 → `generate_episode_script`

> 解决的问题：**画面衔接**。这是"14 个镜头每镜都合格、连起来看不懂/看着乱"的**技术性根因**。
>
> 两个来源：
> - `script_models.py:132` 定义 `image_prompt.scene` 是「画面**静态**描述；动态内容由 `video_prompt.action` 承载」—— 但**没有任何规则说这一静态帧该画动作的哪一刻**
> - `reference_image_numbering.py:35` 的 `PREVIOUS_STORYBOARD_REFERENCE_DESCRIPTION = "只参考构图与色调"` —— ArcReel **主动告诉模型不要参考上一镜的内容**，于是人物位置/动作状态/光的方向全靠自由发挥

```
【首帧纪律】image_prompt.scene 描述的那一帧，必须是本镜动作「即将发生前」的状态，
不是动作完成之后的状态。这一帧是视频的首帧——画成"已完成"，视频就没有动作可演。

错 → 对：
· 「他双手捧着碗」   → 「他的右手停在半空，指尖离碗沿还有半尺，手腕前倾」
· 「她已经站在门口」 → 「她的重心已经前移，脚后跟刚离开地面」
· 「父亲坐在沙发上」 → 「父亲正弯腰往下坐，一只手撑着扶手，膝盖半屈」
· 「他把钱收进抽屉」 → 「他捏着信封悬在打开的抽屉上方，手腕正要往下放」

判断法：把这一帧拿给人看，问"接下来会发生什么"——应该能看出答案。
（唯一例外：segment_break 标记的场景切换点，首帧可以是静态建立镜头。）

【跨镜连续】同一场戏内的相邻分镜必须咬合，四条都要满足：
一、人物在画面中的左右位置、朝向、身体姿态 —— 与上一镜结束时一致
    上一镜人在画面左侧三分之一，这一镜不能跳到右侧。
二、光源方向与色温 —— 与上一镜一致
    整场戏共用一个光源+方向+色温，不要每镜换一个。
三、运动方向连续 —— 上一镜向左横移出画，这一镜须从右入画；
    上一镜是推近，这一镜不要突然变拉远。
四、景别不要无故跳变 —— 大特写后不要直接接大远景，中间给一个过渡景别。

【怎么做到：空间基准法】光喊「保持一致」没用，必须给坐标基准。同一场戏先定 2–3 个
固定参照物，每个都写清它在画面里的绝对位置与外观（如「画面中心偏右的木质折叠桌」
「紧贴桌角右侧的红色塑料凳」），本场所有分镜都复用这组参照物。
人物位置**禁止写「前/中/后」这类模糊说法**，必须物理绑定到参照物上：
「老张坐在【木质折叠桌】后方，面朝画面左侧」——换镜时改的是机位，不是这组关系。
多人并排时以**摄影机视角的左/右**为准，并锁定座次顺序与相互距离。
过肩镜须写明**谁是前景肩背、谁在焦点位置**；双人对话写清双方各自相对位置与朝向
（如「A 位于左前、3/4 正面朝右看向 B；B 位于右后、面朝左」），不写含糊的「双人对话」
让模型自行交换身份。
（跨场切换时这组基准作废，重新定——这正是 segment_break 的语义。）

禁止项：同一场戏内出现方向相反的横移、突然翻转的光源方向、人物左右跳位、
以及「前中后」这类没有参照物的位置描述。
```

#### 模板 D · 节奏纪律 → `generate_script_plan`

> 解决的问题：整集匀速、没有起伏、开篇拖、结尾软

```
【节奏纪律】整集节奏必须有起伏，禁止匀速。
· 每 30 秒必须有一次快↔慢的切换
· 高潮处用最短镜头 + 硬切，高潮后给一个长镜回落
· 开篇承担钩子职能：从冲突/异常/决定/后果切入，不要介绍性远景
· 末镜停在情绪极致瞬间，倾向 Close-up / Extreme Close-up
```

---

#### 模板 F · 视觉规格（来自风格卡）→ `generate_episode_script` ⭐ 2026-10-16 新增

> 来源：[`vendor/img-gen-taste-cards/`](vendor/img-gen-taste-cards/) —— **39 张风格卡**（作者从 21,168 条真实提示词 / 35,900 张成品图里蒸馏出来的视觉语法）
> 解决的问题：模板 A/B/E 管的是**纪律**（怎么写），**不管"这部片子该长什么样"**。风格靠 `style` 字段一句话定，太粗。
> **这一层就是把人家泡过的规格，叠到 ArcReel 自己写提示词的那一步上。**

**机制**：**选 1 张卡 → 按下面骨架填成中文 → 与【模板 A+B+E】一起灌进 `instructions`**

⚠️ **字符预算（硬约束）**：`A+B+E = 3541 / 4000`（v3.6.119 实测）→ **模板 F 必须 ≤ 459 字符**（填完用 `build_instructions.py A B E F --print` 核）。改过模板 A–E 就重新测，别沿用旧数字。
⚠️ **不要抄卡的英文 `template`** —— 那是给 MJ/SD 的形容词堆（踩坑 #29）。**只取它的 6 个字段**：
`trigger`（什么时候用）/ `not_for`（什么时候别用）/ `visual_dna` / `composition_light_color_material` / `boundaries`（可替换 vs 必须保持）/ `anti_patterns`。

**骨架**（把 `<>` 换成卡里的内容，**别自己编卡里没有的**）：

```
【本片视觉规格 · <卡的中文名>】
取景：<机位 + 景别>
色板：<主色几个 + 饱和度 + 禁忌>
光线：<光源数 + 方向 + 软硬 + 色温倾向>
材质：<画面里要写清的 2–3 种表面>
必须保持：<boundaries 里"必须"那半>
⛔ 禁止：<anti_patterns 全部，转成"禁止…"句式>
可替换：<boundaries 里"可替换"那半>
```

**例 1 · `portrait-quiet-luxury-studio`（安静奢华柔光棚拍）** —— 约 200 字符

```
【本片视觉规格 · 安静奢华柔光棚拍】
取景：眼平，中景或全身。
色板：米白／灰褐／炭灰，低饱和，禁止高饱和与撞色。
光线：单一方向的大窗式柔侧光，低反差；禁止多光源、禁止硬光。
材质：羊毛／棉麻／皮革的纹理要写清，皮肤保留自然纹理与毛孔。
必须保持：低噪声、中性色、自然姿态、柔光方向全片一致。
⛔ 禁止：皮肤磨平（塑料感）、姿势僵硬、配饰堆砌、背景纯平无层次、强行奢华布景。
可替换：人物、衣装、单件座椅。
```

**例 2 · `cinematic-anime-night-city`（电影感动漫夜城）** —— 约 210 字符

```
【本片视觉规格 · 电影感动漫夜城】
取景：中景与远景为主，可用俯视。
色板：深蓝／青＋洋红点缀，高对比，禁止粉彩与低饱和。
光线：霓虹为唯一光源（写明颜色与来向），大面积暗部，湿地面反光。
材质：雨、湿地、玻璃反光三样必须出现其一以上。
必须保持：夜／雨基调、霓虹色相、暗部占比、线条干净。
⛔ 禁止：白天光、暖黄室内灯、写实皮肤毛孔、卡通夸张变形、画面填满无留白。
可替换：人物外貌、街道具体招牌、车辆。
```

> ⚠️ **F 是"本片级"约束，不是"本镜级"** —— 它管整集的视觉一致性。逐镜的差异仍靠 `scene_description` 给（见 `arcreel-contract.md` §3.2 官方四层）。
> `instructions` **不持久化** → 每批调用都要重复带上 F。

#### 模板 G · 真实尺度锚点 → `generate_episode_script` / 生产稿 `exec.scale` ⭐ 2026-10-17 新增

> 解决的问题：模型不知道人和楼谁大。只写「中景／全景」而不给真实尺寸，1.55 米的老人会被画得比六层楼还大（pickup-lady S07 实测返工）。
> 这一层是**逐镜级**约束，写进生产稿的 `exec.scale`，由 `compile_prompts.py` 拼进 `image_prompt.scene`；云端路径则随 `instructions` 带入。

```
【真实尺度锚点】凡人物与建筑／车辆／门窗同框，画面描述必须写入以下至少 6 项：

· 人物身高：本片 1.55 m（成年男性约 1.75 m）
· 建筑：单元门高约 2.1 m，住宅层高约 3 m，窗台高约 0.9 m
· 车辆：轿车长约 5 m、高约 1.5 m，后备箱门槛约 0.8 m
· 镜头距离：镜头距主体约 X 米
· 机位：高度约 X 米 ＋ 平视／低机位／仰视
· 焦段：24mm 广角／35mm／50mm／85mm（写明透视效果）
· 人物占画幅高度：远景约 1/5、全景约 1/3、中景约 1/2、近景约 2/3
· 背景占比：楼体／门楼／车辆占画面上方或背景约 X 成
· 比例纪律：人物与建筑按真实尺寸，不压缩、不拉长、不变形

正例：
「中远景，24mm 广角，机位高约 1.5 米、在院门内侧距人物约 8 米；人物全身入画，
身高约 1.55 米，占画面高度约 1/3；前景湿地面占下方 1/3，两侧六层老楼夹出纵深，
楼体占上方 2/3；单元门高约 2.1 米，人物明显矮于门框；人物与建筑按真实比例，无压缩变形。」

反例：
「中景，她提着袋子走来。」→ 没有距离/机位/焦段/占比，模型会把人物画得比楼大。
```

> ⭐ **这一层是从外来提示词里读出来的**：OIP 语料里比例合理的图，靠的是
> `full-body` / `wide-angle` / `low-angle` / `4:9 composition` / `background occupies X% of frame` /
> `natural proportions maintained` 这类**取景与占比描述**，不是形容词。转写对照见
> [`visual-taxonomy.md`](visual-taxonomy.md) §二-B。

> ⚠️ **不要只写景别**：`Medium Shot` 只约束画框，不约束人和建筑的相对大小。
> 近景/特写可只写人物占画幅比例；只要画面里出现建筑、车辆、门窗，就必须给真实尺寸。

#### 模板 H · 开场站位 → 生产稿 exec 的 `first_frame` / `scene_anchor` ⭐ 2026-10-17 收 shuohao-skills novel-staging

> 解决的问题：短剧每段视频独立生成，各段自己决定谁坐哪——群戏里第一段桌边多出没名字的宾客、第三段穿主角衣服的人。所以在写逐镜 exec 之前，先把**每场的开场站位**定死，`first_frame` 照抄。
> **和模板 E 的关系**：先排「开场站位」（本模板 H，管开场那一刻谁在哪）→ 写 `first_frame` 时用模板 E 的「空间基准法」把它表达成物理绑定参照物（管跨镜连续）；过肩镜是特例（写明谁前景谁焦点）。三者不打架，先后顺序是 **H → E**。
> 来源：vendor `shuohao-skills/skills/novel-staging/`（Apache-2.0）。

【开场站位纪律】多人场景（≥2 人同框）的 `first_frame` 必须写清：谁开场就在、谁后来才进；每个人在哪件东西的哪一侧、坐还是站、面朝哪；有没有群演。

九条（写 `first_frame` / `scene_anchor` 时逐条过）：

一、**后来才进来的人开场不在**——写「X 不在」或省略；剧本没写某人进场就当他在。
二、**坐/站跟剧本走**——吃饭/开会/喝茶/乘船就坐着；站着要有理由（刚进门/伺候/撑船/被罚站/正要发难）。不为画面好看让坐着的戏站起来。
三、**按身份排位置**——长辈/掌权的坐主位（正对入口、地势最高或最中间）；对立两方隔桌相对或一坐一站；被孤立者坐最末或站着。
四、**给镜头留路**——对话最多的两人之间不隔第三个人；别把所有重要的人排同一侧背对入口。
五、**朝向**——坐的人面朝桌子；坐主位的面朝全场；站的人面朝他开场在看/说话的人。
六、**群演**——剧本没写有别人就是没有，其余座位空着；不为了「热闹」加人（视频模型会把空座位画成有脸的人）。写了满座宾客/旁观人群才给群演人数和位置。
七、**只使用场景里真有的东西**——`scene_anchor` 里没写的家具不要发明；同一侧几人沿侧排开不叠在同一点。
八、**前后几场连着同地点**（一路坐船/一顿饭分几场）——没剧情换位就照上一场位置排，只改朝向坐站。
九、**写清为什么这么排**（谁开场不在/谁坐主位/为什么站着）——不是给模型的，是给自己复核用。

认图概念（多人场景先做）：写站位前，先从场景 anchor 里**认出能站能坐的东西**（桌/凳/床/柜台…），站位只落在这些真有的东西旁；不要写到提示词里有、场景里没有的高台/椅子上去。

---

## 三、各 skill → 注入点映射总表

| skill | 它产出什么 | ArcReel 里对应 | 怎么落地 |
|---|---|---|---|
| **`scriptwrite`**（文学化剧本） | 场景叙事 / 关键画面 / 对白 / 情绪曲线 | 源文 → `scene_description` + `utterances` | 走契约层编译成纯文本投递；`emotional_curve` / `narrative_structure` 灌进模板 C |
| **`分镜大师`**（14 列镜头表） | 景别/角度/机位/构图/光·影调/色彩/运动·运镜/注意中心/时长 | `image_prompt.composition.*` + `video_prompt.camera_motion` + `duration_seconds` | 灌模板 B；**转场列走注入点⑫**（`edit_timeline`） |
| **`分镜导演`**（Seedance 提示词） | 中文视频提示词块 | `video_prompt.action` | 灌模板 B；⚠️ Seedance 专用语法要剥掉 |
| vendor **`emotion-performance-director`** | 情绪表演提示词 | `image_prompt.scene`（无专用表演字段） | 灌模板 A |
| vendor **`cinematic-camera-script`** | 运镜库 / BGM 卡点 | `camera_motion` / `edit_timeline` | 灌模板 B；卡点走注入点⑫ |
| vendor **`screenwriting-pro`** | 结构/人物/对白方法论 | 剧本内容 + `overview` | 灌模板 C；⚠️ **正文格式与 ArcReel 硬冲突，不要照它的格式写** |
| vendor **`top-photography-master`** | 布光/焦段/风格 | `composition.lighting` | 灌模板 B 的第三条 |
| vendor **`ai-video-industrial-gen`** | 各模型平台语法 | — | ❌ **不用** —— ArcReel 自己管供应商适配 |
| **`img-gen-prompts`**（🔗 外部 skill，非本仓） | 真实「提示词 + 成品图」配对参考 | — **不进生成链路** | ⭐ **写画面描述前用**：**学「写作粒度与结构」**（光该写到什么程度、产品镜头怎么组织），**不是找同题材素材**（库内**无题材维度**）。⚠️ 检索意图**必须用词表里的视觉标签词**（题材词会导致 `must_tags: []`）；⚠️ **禁止照抄它的提示词文本**（含 ArcReel 禁用的空泛词）—— 见 §四 |

### 三-B、2026-10-15 新收四份 → 注入点（**先查重后的结论**）

> ⚠️ 这四份的完整重合诊断见 `vendor/PROVENANCE.md` §一-B。
> **前两份已经把原文删掉了**（重复占比 >85%，独有部分摘进 [`shoot-baseline.md`](shoot-baseline.md)）—— **不是「收全份+注明只用哪节」**。按市场描述整份套用，只会收进第二份真相。

| vendor | **只取这一节** | ArcReel 注入点 | 落地方式 |
|---|---|---|---|
| **`seedance-video-director`** ⛔ | 阶段三 **空间锚点卡**（参照物坐标 + 人物物理绑定 + 确认清单） | 注入点⑤ `instructions` | **已折进【模板 E】的「空间基准法」**；**vendor 原文已删**（重复占比 >85%），完整模板在 [`shoot-baseline.md`](shoot-baseline.md) §一 |
| **`vvge-shotlist`** ⛔ | **色温情绪曲线** | 注入点⑤ / ⑧ `composition.lighting` | **已折进【模板 B】第三条**；**vendor 原文已删**，完整表在 [`shoot-baseline.md`](shoot-baseline.md) §二 |
| | **风格互斥负面提示词表** | 注入点⑧ `image_prompt` 的 `Avoid:` 行 | ⭐ 见 [`shoot-baseline.md`](shoot-baseline.md) §三 —— **治「渲染成别的画风」的系统解法**（比只加「真人」锚词更进一步）。⚠️ **原表是英文 tag 串，落进 `Avoid` 必须转写成中文** |
| | **场景调度图**（俯视/轴测线框） | — | ⚠️ **ArcReel 无对应字段**，只能当**你自己的思考工具**用（先画清空间再写提示词），不产出到项目里。规格见 `shoot-baseline.md` §四 |
| **`ai-image-qc`** | 全部（7+1 维参数 + 102 场景标准 + 修复建议） | **质检层**（不进生成链路） | 见 `qc.md` 第二道闸 —— **自动抓跨镜色温/亮度漂移** |
| **`ancient-costume-guide`** | 四朝服饰库 + 锁脸三要素 | 注入点③ **资产 `description`** | 古装题材写角色描述时查它的朝代条目；Project ⓠ 那一栏 |
| ~~`AI短剧导演`~~ | ~~全部~~ | — | ❌ **未收录**（逐节被 v52 + 现有 vendor 覆盖）。**唯一摘用**：`【字幕区域预留】画面底部 20% 保持简洁，避免复杂纹理` → 已并入模板 B/`arcreel-contract.md` §2.5 的字幕约束 |

---

## 四、⚠️ 各 skill 与 ArcReel 的冲突清单

| 冲突 | 说明 | 处理 |
|---|---|---|
| `screenwriting-pro` 的 `format-series.md` | `【场标｜地点｜时间】`/`▲`/`本集人物：`/`角色名：台词` 同行/`【本集完】` —— **6 处硬冲突** | **只取方法论，正文格式一律用 `arcreel-contract.md`** |
| `richaro-0715` 的 `【特写】【运镜】` 富文本标记 | ArcReel 剥离排版符号 | 同上，不要用 |
| `分镜大师` 的**实拍逻辑** | 定场镜头、按秒算时长、轴线连续性 | **不适用 AI 生成** —— 只取景别/运镜/光影的设计语言 |
| `分镜导演` 的 Seedance 专用语法 | `<主体>@图片N` 等 | 剥掉，ArcReel 用 `@[名称]` |
| 任何 skill 的**镜头数量** | 想「这场拆 8 个镜头」 | ❌ **不由你定** —— ArcReel 按「一个画面一个动作 + 口播下界」自己切 |
| 写进 `scene_description` 的设计 | 以为写进源文就生效 | ⚠️ **会被 ArcReel 的 LLM 重写** —— 必须走注入点⑤/⑧/⑨/⑬ |
| **⚠️ 两套「图N」编号制** | Seedance视频导演 / VV哥 的「**图1~图N 全局锁定**」 | **和 ArcReel 的 `@[名称]→图N` 是两回事，会撞** | ArcReel 的「图N」= **参考图列表位次**（由引用字段决定，序：商品→角色→场景→道具→上一分镜图）。vendor 那套是**它自己给素材发的编号**。**一律用 ArcReel 的 `@[名称]`，别把 vendor 的编号抄进提示词** |
| **「字幕区域预留」** | AI短剧导演：画面底部 20% 留净 | ⚠️ **不是 ArcReel 字段**，要写进 `image_prompt.scene` 或 `composition` 才生效 | 摘用写法：`画面底部 20% 区域保持简洁，无复杂纹理与文字` ← 因为字幕是烧进成片的 |
| **`img-gen-prompts` 的提示词文本** | `Ultra realistic cinematic …` / `Hyper detailed, 8K, cinematic realism, no CGI or anime` —— 它是给 Midjourney／SD 的通用英文提示词 | **`cinematic` ＝「电影感」**，正是 ArcReel 定义的**模型噪声**，抄进画面描述会踩 `check_contract.py` 的空泛词黑名单 | ❌ **禁止照抄文本**。**只取中间段的可观察物理元素**（陈设／材质／光源方向／色板），首尾形容词堆一律剥掉。⚠️ 它给的**色板**和**光源方向**最有用 —— 正好喂 [`visual-design.md`](visual-design.md) 的色彩脚本与光线连续性表 |
| **`img-gen-prompts` 的检索意图** | 用**题材词**检索（实测「宋代香道 制香 香炉」） | 库是**视觉标签**体系（`taxonomy/oip-visual-v2.json`，12 维 185 标签，**没有题材维度**）→ 题材词解析不出任何标签（`parsed_intent.must_tags = []`），返回一堆无关条目 | ⛔ **改用视觉标签词**（中文标签名直接用）：「突出手部 极近特写 侧光 暖色调 静物」→ **6/6 命中**。见 SKILL.md SOP ② 与踩坑 #30 |
| **`img-gen-taste` 的英文模板** | 39 张卡每张带一段 `template`（`Quiet-luxury editorial portrait of {SUBJECT} wearing …`）—— 都是给 MJ/SD 的英文串 | 与 `img-gen-prompts` 同病：**首尾形容词堆＝模型噪声**；且**我们是中文喂 ArcReel**，整段英文没有落点 | ❌ **禁止照抄模板**。✅ **只取中间段的物理元素**（材质/光源方向/色板/量化构图），按 [`visual-taxonomy.md`](visual-taxonomy.md) 的**转写表**写成中文可观察事实。⚠️ 卡的正确用法是**塑形不造内容** —— 它只准影响构图/材质/光/色板/情绪，**不得替你加地点、道具、装饰隐喻** |
| **`img-gen-taste` 的 `creative_spec`** | 它要求交一份 12 字段 YAML（`style_card_id` / `invariants` / `avoid` / `aspect_ratio` …）给下游检索器消费 | **我们的下游是 ArcReel，不是那个检索器** —— 中间产物已经是「成品剧本原文」 | ⛔ **不做这一层**。里面真正有用的两栏已另行落地：`invariants` → [`shoot-baseline.md`](shoot-baseline.md) §六 ④「可替换 vs 必须保持」；`avoid` → `Avoid:` 行 + §三 互斥词表 |
| **`img-gen-taste` 的 `validation_status`** | 卡上标 `corpus-reviewed / generation-pending`，容易读成「验证过效果好」 | 它的真意是：**语料里有这个视觉语法的证据**，但**没跑过生成盲测**；`experimental-corpus-reviewed` 更弱（单来源簇） | ⚠️ **当"参考证据"，别当"质量保证"**。`experimental-*` 只能作**明示的备选**，不能当主方向。见 [`vendor/img-gen-taste-cards/README.md`](vendor/img-gen-taste-cards/README.md) 边界② |

---

## 五、标准用法

```
1. 定项目必设项（SKILL.md ⓠ）：style 选 live_* 模板 / world_setting 写足 / 资产描述点名关键特征
2. 编剧层出剧本（vendor screenwriting-pro 的方法论，ArcReel 的格式）
3. 投递 + 规划 → 规划时带【模板 C】【模板 D】作为 instructions
4. 内容确认
5. 提示词编写时带【模板 A】【模板 B】作为 instructions   ← 导演层的设计在这里落地
6. 质检 → 不满意的用 patch_episode_script 直接改（注入点⑧⑨）
7. 剪辑出口 apply_timeline.py（注入点⑫）
```

**`instructions` 不持久化** → 写进项目记忆，每批调用都重复带上。

---

## 六、自检

- [ ] 导演层的设计，是走 `instructions` / `patch_episode_script` / 改模板，**还是只写进了源文**？（后者无效）
- [ ] `instructions` 是否 ≤4000 字符？是否写明了「必须/不得」的强约束？
- [ ] `shot_type` / `camera_motion` 是否落在**合法枚举**内？
- [ ] 有没有照搬某个 skill 的**正文格式**（会被 ArcReel 判成正文）？
- [ ] 转场设计是不是走 `edit_timeline` 而不是写进剧本？（ADR 0090：转场已从脚本移入时间线）
