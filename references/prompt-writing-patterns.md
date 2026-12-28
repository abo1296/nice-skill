# 提示词写法：官方模板 × 39 风格卡 × 12 维词库 × 全量语料（2026-10-18 合并版）

> **这份文件回答四件事：**
> 1. ArcReel **官方模板**到底要求 `image_prompt` / `video_prompt` 怎么写（源码级，不是猜）；
> 2. 39 张风格卡能借什么、不能借什么；
> 3. 12 维 / 185 标签怎么转写成画面描述；
> 4. 21,168 条真实语料的统计与句式，哪些能吸收、哪些是噪声。
>
> **合并来源**（四份研究 + 一份全量统计，均已交叉核对）：
> `cards-digest.md`（39 卡逐张）、`taxonomy-coverage.md`（185 标签双向 diff）、
> `corpus-playbook.md`（312 条抽样）、`arcreel-templates-digest.md`（151/151 个官方模板）、
> `corpus-full-stats.md`（21,168 条 100% 扫描）。
> vendor 原文只读，未修改；本文所有数字均标注口径。

---

## 0. 先看结论（TL;DR）

1. **`image_prompt.scene` 是静态单帧。** 任何“先……然后……”的动作链都属于 `video_prompt.action`。
2. **scene 至少写三层**：主体（姿态/表情/服装）、环境（陈设/材质/相对位置）、光线或氛围之一；光线与氛围的**细节**分别放 `composition.lighting` / `composition.ambiance`。
3. **先写物理事实，再谈形容词。** 材质 + 表面状态、光源方向 + 质感 + 色温、前/中/后景，是语料里最稳定的三件事。
4. **全量语料（21,168 条）关键覆盖率**：材质 **76.3%**、光线 **80.1%**、空间 **76.7%**、镜头 **73.6%**、皮肤 **69.7%**、空气 **29.9%**。前四项应视为默认项。
5. **负向清单进 `Avoid:`，不进正文。** 全量语料 16.6% 含 negative/Avoid；这是通行写法。
6. **风格不写进 scene。** 风格与画幅走独立 style 块；scene 里重复风格词＝自相矛盾。
7. **资产用 `@[登记名]`，场景逐 unit 引用；未登记物件直接写名。**
8. **语料同质化很高**（归一化重复 885 条、SimHash 近似对 39,125 对）。学它的**物理词汇和句子骨架**，不要全量逐条读，更不要抄参数/质量词/平台噪声。

> 一句话：**画面是被物理事实说服的，不是被形容词说服的。**

---

## 一、口径统一（合并时发现的数字冲突与处理）

四份研究用了不同样本，数字不完全一致。**以全量扫描为准**，抽样只用于句式与定性结论。

| 指标 | 旧版（33 条抽样） | 312 条抽样 | **全量 21,168 条（权威）** | 处理 |
|---|---:|---:|---:|---|
| 长度中位（字符） | 969 | 842 | **1,232** | 引用全量；抽样中位只说明“短样本多” |
| 长度 p90（字符） | — | 3,318 | **3,631** | 引用全量 |
| 材质/表面 | 70% | — | **76.3%** | 引用全量 |
| 光线 | 85% | — | **80.1%** | 引用全量 |
| 空间/位置 | 58% | — | **76.7%** | 引用全量 |
| 皮肤/面部 | 64% | — | **69.7%** | 引用全量 |
| 空气/天气 | 48% | — | **29.9%** | 引用全量；旧口径把“背景/景深”算进了空气 |
| 镜头/构图 | 55% | — | **73.6%** | 引用全量 |
| 情绪可见信号 | 45% | — | **67.2%** | 关键词集不同；**只作趋势，不作硬指标** |

**其他口径说明：**

- `visual-taxonomy.md` 实际 **391 行**，不是旧简报的 296 行；多出的是「二-B 真实尺度」。
- 185 标签 = 18+13+25+16+14+15+14+15+21+12+15+7，逐维与 JSON 双向 diff **零缺失、零多余**。
- 95 条别名是 **95 个标签条目**，展开后 **472 个别名串**；5 个否定词展开后 **38 个别名串**。
- 39 张卡计数正确：人像 7 + 建筑 3 + 风景城市 3 + 科幻 4 + 插画 5 + 版画纸艺 4 + 产品 7 + 海报 3 + 抽象 3。`food-drink.md` 是 **0 卡路由表**，不是漏拷。
- 官方模板 **151/151 全部读完**（text 15、style 36、storyboard 3、asset 1、reference_video 1、partials 95）。

---

## 二、ArcReel 官方硬规范（源码级结论）

### 2.1 两段式职责：内容契约 ≠ 视觉生产

| 阶段 | 只负责 | **禁止** |
|---|---|---|
| `script_plan` | 分镜边界、`scene_id`、时长、逐字口播、出场资产、`source_text`、`new_assets` | 不写景别/构图/运镜扩写 |
| `prompt_authoring` | 只补 `image_prompt` / `video_prompt` | **不增删分镜、不改台词、不改时长、不改资产** |

> 防漂移的核心设计：非视觉字段不进 prompt_authoring 的 LLM 输出，后端按 ID 合并；不给 LLM 写的字段就没有漂移可校验。

### 2.2 `image_prompt` 的结构

```json
{
  "image_prompt": {
    "scene": "静态单帧的连贯叙述句",
    "composition": {
      "shot_type": "Medium Shot",
      "lighting": "具体光源/方向/色温",
      "ambiance": "可观察的环境效果"
    }
  }
}
```

**四层描述维度**（`scene` 内至少三层）：

1. **主体**：姿态 / 表情 / 服装。
2. **环境**：陈设 / 物件 / 材质 / 相对位置。
3. **光线**：只一笔带过；细节交给 `composition.lighting`。
4. **氛围**：只写可见信号（雾、雨、尘埃）；细节交给 `composition.ambiance`。

**官方硬规则：**

- 写成**连贯叙述句**，不是关键词堆叠。
- **只保留一个时空**；回忆/闪回必须改写成此刻可见的载体（神态、手中物件、环境痕迹）。
- 已登记资产用 `@[登记名]`；未登记物件直接写名，不加 `@[]`。
- 画面元素必须贴合风格块（赛博朋克下不出现榻榻米；水墨下不出现霓虹屏）。
- 商品保真优先：不得改变或臆造 logo、文字、配色、材质、比例、结构；参考图自带的文字/Logo 必须原样保留。

**官方正例（四层齐全）：**

> 「@[林清]坐在窗边木桌前，左手撑着下巴，目光落在桌上一封拆开的信纸上；桌面摊着信封与一只褪色的怀表。半边脸笼在右侧落地窗逆光的蓝灰色阴影里，雨丝拍在木格窗棂，玻璃凝着细小水珠。」

**官方反例：**

- 「林清陷入了多年前那个绝望的雨夜，画面基调：忧郁。光影设定：冷调。」→ 两个时空 + 抽象标签。
- 「林清坐在窗边发呆。」→ 不足三层。

### 2.3 `composition` 三字段

| 字段 | 必须写成 | 禁止写成 |
|---|---|---|
| `shot_type` | 9 值枚举内选一个 | 自造词 |
| `lighting` | 具体光源 + 方向 + 色温（可加浅景深/逆光/丁达尔/颗粒） | 「光影神秘」「氛围唯美」 |
| `ambiance` | 可观察环境效果（薄雾、尘埃在光柱里翻飞、雨丝） | 抽象情绪词 |

**`ShotType` 9 值**：Extreme Close-up / Close-up / Medium Close-up / Medium Shot / Medium Long Shot / Long Shot / Extreme Long Shot / Over-the-shoulder / Point-of-view。

### 2.4 `video_prompt` 的结构

```json
{
  "video_prompt": {
    "action": "该分镜时长内的运动与变化",
    "camera_motion": "Static",
    "ambiance_audio": "画内环境音",
    "dialogue": [{"speaker": "角色名", "line": "台词"}]
  }
}
```

**`action` 三层写法：**

1. 主体动作：肢体 / 手势 / 表情过渡。
2. 物件互动：摩挲信纸、推门带起气流。
3. 环境动态：衣摆、尘埃、雨势、光影移动。

**硬规则：**

- 只写运动与变化，**不复述首帧静态内容**。
- 镜头运动只由 `camera_motion` 承载。
- 动词必须物理可观察：伸手 / 转身 / 摩挲 / 收紧。
- **禁内心动词**：陷入 / 回忆 / 意识到 / 决定。
- **禁任务触发祈使词**：增加 / 删除 / 去掉 / 修改 / 替换 / 改成 / 延长 / 续写。
- 禁修辞式动作：「像蝴蝶般飞舞」。
- 动作量与时长匹配：5 秒≈一个连贯动作 + 一个细节互动；8 秒≈一次动作过渡（抬头—对视—开口）；更长＝单一低缓主线 + 递增段数，不叠加并行动作。

**`CameraMotion` 16 值**：Static / Pan Left / Pan Right / Tilt Up / Tilt Down / Zoom In / Zoom Out / Push In / Pull Out / Truck Left / Truck Right / Pedestal Up / Pedestal Down / Orbit / Tracking Shot / Shake。

**`ambiance_audio`**：只写画内音（环境声、脚步、物体声响）；**不写 BGM、配乐、画外音、旁白**。

**`dialogue`**：仅出镜人物开口时填；字段是 `speaker` + **`line`**；旁白不要重复进 dialogue。

### 2.5 风格、负向、附加指令

**风格块（两个注入点）：**

```text
文本阶段：
<style>
风格：{{ style }}
描述：{{ style_description }}
画面比例：9:16（竖屏构图）
</style>

生成阶段：
Style: {{ style }}
Visual style: {{ style_description }}
```

**负向块（永远单独追加在末尾）：**

```text
图片：Avoid: 水印、多余文字、Logo
视频：Avoid: BGM、文字字幕、水印、Logo
多角色同框追加：外形着装完全一致的分身或双胞胎
```

**`instructions` 插槽：** 末尾 `# 附加指令`，只追加不替换，`protected: true`；临时要求放这里，**不改核心契约**。

### 2.6 关键契约速查

- 分镜 ID：`E{集号}S{两位序号}`，允许 `E1S01_1`；参考视频 unit：`E{集号}U{序号}`。
- `utterances`：`dialogue` 必须有 `speaker`；`voiceover` 必须 `speaker=null`；`text` 逐字保留。
- `new_assets.decision`：`register / merge / derivative / skip`；衍生角色用 `derivative`（target=本体，asset_name=衍生名），正文写 `@[本体/衍生]`。
- `segment_break`：地点/时间/场景切换后的第一镜为 `true`。
- 时长：先按语速算口播秒数下界，再取模型支持档位；口播是单向下界；超最长档就拆，不删台词。
- 结构由 response_schema 强制（`extra="forbid"`）；提示词只解释“怎么把内容写好”。

### 2.7 生产画像的提示词带宽（v3.6.46）

四种生产画像的提示词长度与参考图策略不同（依据 LibTV 40 案例）：

| profile | 完整渲染 prompt（LibTV 观测） | 本 skill `scene+action` 带宽 | 参考图 | 备注 |
|---|---|---|---|---|
| `short_drama` | 900–2400 字 | 350–1200 字 | 1–8 | 动作链与情绪转折要写足 |
| `commercial_tvc` | 450–1400 字 | 250–900 字 | 1–4 | 产品/材质/卖点优先，少写剧情 |
| `animation` | 900–2400 字 | 350–1200 字 | 2–8 | 角色/动作/镜头关系要写清 |
| `period_style` | 450–1400 字 | 250–900 字 | 0–1 | 风格词密度高，动作链短 |

规则：
- 带宽是**观测性默认值**，不是硬限制；`audit_production_profile.py` 只报 WARN。
- 不要为了“更长”堆空泛形容词；长度应来自**动作/光线/材质/参考关系**的具体信息。
- **显式时间码不是通用要求**：40 个案例里只有 1 个动画案例 ≥50% 的提示词写 `0–4s`。本 skill 只在“内部时间线 ≥2 拍”的动作镜强制时间码，静态/氛围镜不强制。
- 参考图数量由画像决定；短剧/动画 0 参考是高风险，古风 0–1 是常态。

详见 [`production-profiles.md`](production-profiles.md)。

---

## 三、与官方模板的差距清单（P0 / P1 / P2）

> 这是对 `ep1-导演生产稿.md` / `script_plan.json` / `prompts.json` 的逐项对照。
> **P0 必须改，P1 应当改，P2 有余力再改。**

### P0 — 会直接导致产物偏离官方契约

| # | 差距 | 官方做法 | 改法 |
|---|---|---|---|
| P0-1 | `scene` 写成动作序列 | scene 是静态单帧，动态归 action | 只留姿态/表情/服装 + 环境 + 一笔光/氛围；「道闸落下、轿车驶出、抬手抹雨、肩膀塌下去」全移到 `video_prompt.action` |
| P0-2 | 风格块与画幅没进产物 | `text_style` / `media_style` 注入 | 每个 image/video 产物前注入 `风格/描述/画面比例 9:16` |
| P0-3 | 资产引用体系不完整 | `@[登记名]` + 引用字段 + 场景逐 unit 引用 + `new_assets` | 建登记表；手机、场景等已登记资产补 `@`；未登记物件直接写名 |
| P0-4 | 视频侧没有 `Avoid` | 末尾固定 `Avoid: BGM、文字字幕、水印、Logo` | 每条 video_prompt 追加 |
| P0-5 | `segment_break` 与场景切换不一致 | 切换后第一镜为 true | 按实际地点/时间跳转重标 |

### P1 — 影响可控性与可审阅性

| # | 差距 | 改法 |
|---|---|---|
| P1-1 | `composition` 与 `scene` 大量重复 | scene 只留一笔，完整光源/方向/色温/氛围效果放 `composition.*` |
| P1-2 | 出镜台词全被压成 voiceover | 出镜开口 → `utterances.kind=dialogue` + speaker；只有叙述者 → voiceover |
| P1-3 | `source_text` 是场次摘要 | 从原文逐字截取；无把握留空，不用摘要冒充 |
| P1-4 | 衍生角色没按 `derivative` 建模 | `@[本体/衍生]` + `decision=derivative` + `target` / `asset_name` |
| P1-5 | 没有 schema / 枚举校验 | 最低校验：ID 对齐、枚举、时长档位、utterance 约束、`@` 名存在、action/scene 非空 |
| P1-6 | 全部固定 12 秒 | 先算口播下界，再取模型档位；12 秒若无档位就改 |
| P1-7 | 没有 `instructions` 独立层 | 项目硬规则进核心；本次临时要求放末尾 `# 附加指令` |

### P2 — 质量与可维护性

| # | 问题 | 改法 |
|---|---|---|
| P2-1 | scene 里写测量式外观参数（身高 1.68m、距离 12m） | 改用 `shot_type` + 「人物约占画面 1/3 高度」 + 构图语言 |
| P2-2 | 负向词塞在 scene 尾部 | 统一进 `Avoid:` |
| P2-3 | 风格色词混进 scene | 交给 style 块；scene 只写可见元素 |
| P2-4 | 核心契约散落在正文 | 抽成 protected 片段/固定节，改一处不漏另一处 |
| P2-5 | 动作量对 12 秒偏少、副词不可观察 | 按“时长—动作段数”补足；「稳定地拉开」→「拉开」 |
| P2-6 | 没有输出形状约束 | 若改 LLM 生成：开头写只输出 JSON、条数、顺序、禁止派生字段 |

### 我们做对、应保留的部分

- JSON 键名英文、自然语言值中文。
- `shot_type` / `camera_motion` 都在官方枚举内。
- `ambiance_audio` 只写画内音。
- 动作以物理动词为主。
- 已有 CHARACTER ANCHORS / SCENE ANCHORS / CONTINUITY LOCKS / RELATION CHAIN 的思路正确，只需结构化。
- 「首帧 / 中段 / 尾帧」是官方没有的额外资产，值得保留；但中段/尾帧要从 scene 移到 action。
- 画幅 9:16 已明确，只差进入每个产物。

---

## 四、12 维 / 185 标签转写（写 scene 前逐维过）

> 12 维是词表全集；**逐镜实际声明 9 个适用维度**：光线 / 构图 / 镜头 / 色彩 / 氛围 / 场景 / 主体 / 人物特征 + GLOBAL 质量标记。
> `visual_style` 归项目 `style`；`workflow` / `usage` 不是画面内容。

| # | 维度 | 标签数 | min–max | 落到 ArcReel 哪里 | 转写方式 / 硬规则 |
|---|---|---:|---|---|---|
| 1 | `subject_type` 主体 | 18 | **1–3（必填）** | scene 主体句；资产 `description` | 中文标签名可直接用 |
| 2 | `human_attributes` 可见人物特征 | 13 | 0–3 | `visual-design.md` §三 服化道连续性 | 可直接用；**跨镜必须一致** |
| 3 | `visual_style` 视觉风格 | 25 | **1–2（必填）** | `style` 字段 | ⛔ 禁止写进 scene；按六格写：质感→题材调性→主色→光线→景深→细节 |
| 4 | `composition` 构图 | 16 | **1–3（必填）** | scene + 模板 B | 基本直译；**景别/机位/组织每组最多 1 个**；留白必须写量 |
| 5 | `camera_lens` 相机与镜头 | 14 | 0–3 | scene（焦段/景深/运动） | 可直写焦段数值（85mm >「唯美」）；**唯一允许摄影术语的层** |
| 6 | `lighting` 光线 | 15 | 0–3 | `composition.lighting` + 光线连续性 | **必须转写**；方向 + 色温缺一不可；一场戏一个主光方向 |
| 7 | `color_palette` 色彩 | 14 | 0–2 | `visual-design.md` §二 色彩脚本 | 写具体色名与占比，不写术语 |
| 8 | `mood` 氛围 | 15 | 0–2 | `shoot-baseline.md` §二 色温情绪曲线 | **必须转成可见信号**（见 §五） |
| 9 | `scene` 场景 | 21 | 0–2 | 场次标题 + 空间锚点卡 | 基本直译 |
| 10 | `workflow` 生成工作流 | 12 | 0–3 | **ArcReel 不用** | 只用于检索过滤 |
| 11 | `usage` 用途 | 15 | 0–2 | 建项目时的题材 | 基本直译 |
| 12 | `quality_flags` 客观标记 | 7 | 0–3 | `Avoid:` + `qc.md` | **反向使用**：不进正文 |

### 4.1 官方四层 ↔ 词库对应

| 官方四层 | 取词维度 |
|---|---|
| 主体（姿态/表情/服装） | `subject_type` · `human_attributes` |
| 环境（陈设/物件） | `scene` · `composition` |
| 光线（光源+方向+色温） | `lighting` · `camera_lens` |
| 氛围（可见信号） | `mood`（必须转写）· `color_palette` |
| 影像质感 | `visual_style` · `camera_lens` |

### 4.2 词库文档 5 处遗漏（照 MD 执行会错，务必按本节）

1. **9 个概念的 must 标签被写成「—」**：`perfume`（product + product-photography）、`city-travel-poster`（city-street + cityscape + poster）、`japanese-garden`（landscape-nature + garden）、`rain-race-car`（vehicle）、`jewelry-product`（product）、`tech-product`（product）、`teal-orange-palette`（complementary）、`child-friendly`（playful）、`whale`（animal）。只有 `tattoo` 真为空。
2. **`childrens-book` 写全**：must = `subject_type:character` + `visual_style:illustration`；should = `mood:playful`；forbidden = `screenshot-ui` + `logo-watermark`。
3. **区分 must / should**：`cyberpunk`、`sneaker` 是 **should（软偏好）**，其余多为 must（硬约束）。
4. **`composition` 每组最多一个**：景别 / 机位 / 组织三组，各自最多选 1 个，不能 `close-up` + `medium-shot` 同时选。
5. **否定词是 many-to-many**：`no text` / `不带文字` / `纯画面` **同时排除** `quality_flags:embedded-text` 和 `typography-heavy`；`no typography` / `不要排版` / `无排版` 只排除 `typography-heavy`。

**跨维重名 4 组**：`black-and-white`（visual_style / color_palette）、`graphic-design`（subject_type / visual_style）、`abstract`（subject_type / visual_style）、`editorial`（visual_style / usage）。检索/锁定必须带维度前缀。

**三条铁律：**

- **索引词 ≠ 提示词**：标签只用于检索，写进画面前必须翻译成可观察事实（`cinematic` → 低照度高对比、单一主光、浅景深）。
- **检索必须用词表标签词**：自然语言长句解析不出标签。
- **`min/max` 是粒度标准**：低于 min = 太粗，超过 max = 互相打架。

---

## 五、`mood` 可见信号表（15 个）

| 标签 | ❌ 禁止写 | ✅ 写成可见信号 |
|---|---|---|
| `calm` 平静 | 平静 | 画面无动态、光线稳定、水面无波 |
| `cozy` 温馨 | 温馨 | 暖光 + 织物纹理 + 冒热气的器皿 |
| `joyful` 欢快 | 欢快 | 高饱和色块 + 上扬肢体 + 发梢扬起 |
| `romantic` 浪漫 | 浪漫 | 单一暖光源 + 柔焦 + 边缘高光溢出 |
| `dreamy` 梦幻 | 梦幻 | 薄雾 + 高光溢出 + 轮廓发虚 |
| `mysterious` 神秘 | 神秘 | 大面积暗部 + 一道漏光，主体半身在暗处 |
| `dramatic` 戏剧性 | 戏剧性 | 强对比 + 硬光 + 斜长影子 |
| `melancholic` 忧郁 | 忧郁 | 低照度 + 冷色温 + 视线下垂、肩线下沉 |
| `tense` 紧张 | 紧张 | 空气凝滞无风、指节发白、下颌收紧 |
| `futuristic` 未来感 | 未来感 | 冷色 + 无磨损平整表面 + 自发光边缘 |
| `nostalgic` 怀旧 | 怀旧 | 降饱和 + 暖黄 + 可见颗粒 |
| `playful` 俏皮 | 俏皮 | 轻微歪斜构图 + 不对称摆放 + 亮色点缀 |
| `elegant` 优雅 | 优雅 | 对称或强留白 + 低饱和 + 线条干净 |
| `luxurious` 奢华 | 奢华 | 深色基调 + 金属反光 + 厚重材质 |
| `energetic` 活力 | 活力 | 高饱和 + 运动拖影 + 对角构图 |

> 未列出的情绪按同一逻辑自问：**「这个情绪在画面里看得见的那一件事是什么？」**
> 语料本身在情绪上偏弱（`tears` 1%、micro-expression 0.3%），重生复仇类项目要**主动补**「下颌/指节/呼吸/泪光/喉结/肩线」等可见信号。

### 5.1 光线转写表（15 个）

| 标签 | ✅ 写法 |
|---|---|
| `side-lit` | 光从画面左侧打来 |
| `backlit` | 逆光，主体成剪影，边缘留一线亮 |
| `rim-light` | 轮廓光勾边 |
| `volumetric-light` | 丁达尔光柱 / 尘埃在光柱里翻飞 |
| `soft-light` | 柔光，阴影边缘过渡缓慢 |
| `hard-light` | 硬光，投下边缘清晰的影子 |
| `golden-hour` | 低角度暖阳（约 3000K） |
| `blue-hour` | 天光将尽，整体青蓝（约 8000K） |
| `candlelight` | 单点烛火，暖橙，随呼吸晃动 |
| `low-key` | 大面积暗部，只留一束主光 |
| `high-key` | 高调，几乎无阴影，白上加白 |
| `neon-light` | 霓虹反射（写明颜色） |
| `natural-daylight` | 自然日光（写明方向） |
| `studio-light` | 影棚光（写明灯位） |
| `top-lit` | 顶光，眼窝与颧骨下方压暗 |

### 5.2 镜头转写表

`shallow-depth-of-field` 浅景深背景虚化 · `deep-focus` 前后景都清晰 · `macro` 微距细节充满画面 · `wide-angle` 广角边缘略拉伸 · `telephoto` 长焦压缩空间 · `35mm-film` 35mm 胶片颗粒感 · `85mm-portrait` 85mm 人像焦段感 · `motion-blur` 运动拖影 · `long-exposure` 长曝光拖尾 · `fisheye` 四周强弯 · `tilt-shift` 上下虚中间实 · `orthographic`/`isometric` 无透视 · `50mm-standard` 50mm 标准视角。

### 5.3 真实尺度（二-B）六信号

一段画面描述至少覆盖 4 项：

- [ ] 景别（全身 / 中远景 / 广角远景）
- [ ] 焦段（24–35mm 广角等）
- [ ] 机位高度 + 与主体距离
- [ ] 主体占画面高度比例（如约 1/3）
- [ ] 前景/背景各占画幅比例
- [ ] 参照物真实尺寸（门高约 2.1m，人物明显矮于门框）

> 禁止：只写「中景/全景/广角」而不给机位高度、距离、焦段、占比。

---

## 六、39 张风格卡盘点

> **三条硬边界（先记住）：**
> 1. 卡是**静态单图美术方向**，没有运镜/跨镜连续性/表演；只能当视觉语法参考。
> 2. 英文 `template` **不能直接喂 ArcReel**；首尾形容词堆是噪声，只取中段物理元素。
> 3. 卡只塑形**构图、材质、光、色板、情绪**，**不得加剧情、地点、道具、隐喻**。

图例：**★主力**＝可直接作该镜底卡；**○限定**＝特定场景/需降格；**△参考**＝只借单项物理元素；**✕不用**＝与写实都市竖屏不匹配。

| # | 卡 id | 触发 / 视觉 DNA | 关键物理数值 | 影视用法 |
|---|---|---|---|---|
| 1 | `portrait-quiet-luxury-studio` | 克制可信品牌/职场人像；高级感来自松弛、垂坠、背景色阶 | 眼平；中景/全身；米白/灰褐/炭灰；单侧大窗柔光 | ★主力（人物底卡、正反打） |
| 2 | `portrait-graphic-hard-shadow` | 杂志式平面冲击；人物与硬影共同构成图形 | 单点硬光；1–2 色服装；明确投影；可俯拍 | ○限定（对峙/强情绪定格） |
| 3 | `portrait-skin-first-beauty` | 护肤/美妆/面部特写；眼神 + 皮肤微纹理 + 一个妆点 | 近景–极近景；85mm 感；前侧柔光；眼睛锐利 | ★主力（极特写/眼部插入） |
| 4 | `portrait-neon-rain-cinematic` | 雨夜都市；冷环境光 + 窄洋红边光；湿表面反射 | 近景/中近景；青蓝环境 + 洋红边光；暗部保细节 | ○限定（雨夜，降霓虹） |
| 5 | `portrait-analog-golden-lifestyle` | 咖啡馆/街道/旅行；Portra 暖肤、略冷阴影、细颗粒 | 35mm 或中画幅；三分/轻倾斜；逆光金边 | ★主力（黄金时刻/生活流） |
| 6 | `portrait-direct-flash-after-hours` | 便利店/街边/酒吧；机顶硬闪切出人物 | 28–35mm；眼平/虫眼；硬闪近影；环境曝光 | ○限定（夜戏抓拍） |
| 7 | `portrait-monochrome-sculptural` | 黑白雕塑式；软主光 + 窄边光 + 大负空间 | 黑白/极低饱和；一个软主光；全灰阶 | △参考（单镜实验） |
| 8 | `organic-modern-courtyard-cafe` | 活树为空间锚；微水泥/旧木/河石/藤编；格栅滤光 | 宽眼平；门槛框纵深；材质 50/30/20 | △参考（门槛构图） |
| 9 | `cinematic-amber-luxury-interior` | 奢华由光照材料表达；暖硬侧光拉长影 | 低键；单一暖侧光；红木/黄铜/亚麻 | ○限定（豪宅门内） |
| 10 | `retro-futurist-seaside-resort` | 1960s 度假乐观 + 近未来；拱/铬/海平线 | 方形或 5:4；长轴朝水；最多一两人 | ✕不用（横构图/题材不合） |
| 11 | `landscape-golden-hour-wilderness` | 地形与光讲故事；前景纹理→中景路径→远山 | 三分；前中远三层；单一低角度金光；薄雾 | ○限定（借低角度单侧光） |
| 12 | `city-retro-neon-rain` | 城市是主角；湿路反复反射 1–2 组霓虹 | 街面宽景；青绿/洋红/钨丝暖；深黑保层次 | ○限定（去复古霓虹） |
| 13 | `city-tilt-shift-miniature` | 窄焦平面把真实城市压成微缩模型 | 高机位 3/4；一条连续窄焦带；渐进虚化 | ✕不用 |
| 14 | `dark-techno-mythic-cathedral` | 神圣轴向建筑 + 机械；巨像/光环/微小朝圣者 | 16:9；严格对称；低机位；黑铁/青铜/骨/钴蓝 | ✕不用 |
| 15 | `floating-isometric-game-world` | 自包含岛 + 可读生物群系 + 一个超大标志物 | 30–45° 高角；35° 模板；深焦 + 轻移轴 | ✕不用 |
| 16 | `cozy-retro-pixel-game-assets` | 刻意像素簇；3/4 俯视；统一描边与光向 | 32×32 / 48×48 tile；左上光；16/32-bit | ✕不用 |
| 17 | `cyberpunk-rain-noir-city` | 先可信密集城市再霓虹；雨把招牌变反射 | 街面宽景；湿路占前景；霓虹 2 主色 + 实用白 | △参考（湿路＋分层） |
| 18 | `cozy-watercolor-storybook` | 手感墨线 + 透明水彩 + 米白纸 + 圆润剪影 | 宽定场/中宽；柔日光；一个主动作 + 一个发现 | △参考（极短回忆） |
| 19 | `cinematic-anime-night-city` | 手绘动画角色 + 细节城市；冷环境蓝 vs 暖窗光 | 街面宽/中宽；前景主体 < 一半；一个主色对比 | ✕不用 |
| 20 | `notion-editorial-line-art` | 黑单线 + 轻手绘温度 + 大负空间 | 全身/中景；平视；黑白 + 至多一个低饱和色 | ✕不用 |
| 21 | `sixties-pop-comic` | 粗黑轮廓 + Ben-Day 网点 + 单幅决定性画面 | 平高键光；青/黄/品红/红/黑；一个情绪节拍 | ✕不用 |
| 22 | `handcrafted-clay-character` | 指捏哑光体积 + 细微指纹 + 可信接触 | 居中全身；眼平/轻高角；大柔光；一种主材质 | ✕不用 |
| 23 | `limited-ink-risograph-editorial` | 1–3 专色 + 纸底 + 网点 + 轻微套印偏移 | 暖白非涂布纸；一种主导网点逻辑 | △参考（物料/章节卡） |
| 24 | `layered-papercraft-diorama` | 手切纸层叠出前中后景；切边与投影解释纵深 | 正面浮雕/轻 3/4；明确层数；一束柔方向光 | ✕不用 |
| 25 | `minimalist-ink-wash-negative-space` | 少量笔触 + 大面积留白 + 干湿墨节奏 | 可过半留白；黑墨 + 至多一个矿物色；一个焦点墨块 | △参考（东方隐喻） |
| 26 | `expressive-representational-impasto` | 厚刮刀脊沿形体与运动；大色块先立结构 | 一个主色温 + 1–2 对抗色；最厚在焦平面 | △参考（单镜概念） |
| 27 | `product-elemental-dark-luxury` | 单一英雄物从水/湿石/烟中浮现；一种材质隐喻 | 4:5；产品占 45–60%（模板 55%）；低键 + 单边光 | ○限定（道具特写，不加元素） |
| 28 | `product-white-gallery-high-key` | 白空间靠石材/手部/柔影/切面建立层次 | 居中/三分；白/象牙/浅灰；大柔光 + 细接触影 | ○限定（药盒/证件） |
| 29 | `product-kinetic-splash` | 冻结一个可读动作瞬间；液体沿统一轨迹 | 产品居中；S/环/冠形；配料 2–3；高速硬边 | ✕不用 |
| 30 | `product-as-world-surrealism` | 产品变成唯一超现实隐喻；微缩人物给尺度 | 中心视觉；一个统一光源；一个核心概念 | ✕不用 |
| 31 | `product-exploded-identity` | 零件沿明确工程轴分离；核心件最高对比 | 正交/轻 3/4；一条工程轴；间距均匀 | ✕不用 |
| 32 | `product-midnight-automotive` | 车身轮廓/接地/连续反射/环境尺度 | 低 3/4；车占 55–70%（模板 65%）；轮胎接地 | ○限定（车辆出场） |
| 33 | `product-precision-macro` | 机械精度 + 表面纹理 + 受控反射 | 微距；浅而可信焦平面；侧光显拉丝/切面 | ★主力（药片/卡面/表盘） |
| 34 | `retro-city-travel-poster` | 一个地标剪影 + 大太阳盘 + 限色 + 丝网颗粒 | 竖 2:3 或 3:4；2–4 色；底部标题带 | △参考（物料） |
| 35 | `monochrome-editorial-city-poster` | 强黑白建筑照 + 严格模块网格 + 超大标题区 | 竖页；一张框内照片；深黑/白/灰；≤3 级字体 | △参考（物料） |
| 36 | `monumental-3d-word-poster` | 巨大挤出单词当建筑；人群给尺度 | 16:9；居中眼平；字母占后 2/3；4–8 字母 | ✕不用（不烧字） |
| 37 | `deconstructed-editorial-collage` | 可辨肖像被撕纸/网格/溶解块打断 | 紧凑肖像或三人；≤2 种拼贴机制；暖中性底 | ✕不用（正片） |
| 38 | `psychedelic-abstract-cover` | 一个连续力场（漩涡/流动/曼陀罗） | 方形/竖幅；三主色 + 少量金属；一种运动语法 | ✕不用 |
| 39 | `faceted-metallic-neo-cubism` | 互锁棱面重组主体；暗空孤立雕塑 | 3/4 或侧视；对向硬边光；深紫蓝虚空；大而有意向切面 | ✕不用 |

### 6.1 卡的字段与使用方式

每卡八字段：`trigger` / `not_for` / `visual_dna` / `composition_light_color_material`（带数值）/ `boundaries`（可替换 vs 必须保持）/ `anti_patterns` / `template` / 真实参考。

**取卡方法：**

1. 先按**镜头类型**筛（中景/特写/环境/道具/闪回）。
2. 再按**光源动机**筛（窗/门灯/手机屏/路灯/落日）；设计光必须改成场景内可信光源。
3. 只取物理元素：画幅比例、机位、光源方向、色板、材质、接触关系、留白。
4. **画幅不对的卡不能照搬**（方形、5:4、16:9、2:3 → 竖屏要重排）。
5. 卡不含表演与连续性，不能替代人物锚/场景锚/连续性锁。

---

## 七、全量语料统计（21,168 条，100% 扫描）

> 数据源：OIP `prompts.db`；扫描 **21,168 / 21,168**。
> 抽样（312 条 / 199 位作者，10 类目 × 12 类镜头）只用于句式与反模式；**占比以全量为准**。

### 7.1 长度

| min | p25 | median | p75 | p90 | max | mean |
|---:|---:|---:|---:|---:|---:|---:|
| 11 | 615 | **1,232** | 2,295 | 3,631 | 24,998 | 1,754.2 |

- 312 条抽样：中位 842 字符 / 约 116 词；p90 3,318 字符 / 约 410 词。
- **推荐单帧 80–140 英文词**（中位 116 词正好落在区间）；中文 scene 约 **120–220 字**。
- 超过 300 词收益递减；>2,000 字符的样本占 18.9%，很多是合集或分镜表。

### 7.2 物理元素覆盖率（全量）

| 类别 | 命中 | 占比 | 结论 |
|---|---:|---:|---|
| 材质/表面 | 16,148 | **76.3%** | 默认必写 |
| 光线 | 16,956 | **80.1%** | 默认必写 |
| 空间/位置 | 16,235 | **76.7%** | 默认必写 |
| 皮肤/面部 | 14,746 | **69.7%** | 人像近景必写 |
| 镜头/构图 | 15,573 | **73.6%** | 默认必写 |
| 情绪可见信号 | 14,235 | **67.2%** | 写，但语料本身偏弱 |
| 空气/天气 | 6,326 | **29.9%** | 选择性写；用“与光结合”的介质 |

### 7.3 结构噪声（全量）

| 特征 | 条数 | 占比 |
|---|---:|---:|
| 含换行/分段 | 11,764 | 55.6% |
| 含 negative/Avoid | 3,523 | **16.6%** |
| 含 MJ/SD 参数 | 1,450 | **6.8%** |
| 含中文 | 744 | 3.5% |
| 含 hashtag | 2,372 | 11.2% |
| 含 JSON 结构 | 3,002 | 14.2% |
| 含 URL | 3,122 | 14.7% |
| 含 emoji | 3,361 | 15.9% |

**重复检测**：完全相同/空 **482**；归一化后重复 **885**；SimHash 近似对（Hamming ≤3）**39,125**。

> 结论：**语料同质化高**。全量逐条 LLM 读边际收益低；应按标签检索 + 只读 2–3 条代表样本。

### 7.4 抽样反模式占比（312 条，用于识别噪声）

| 反模式 | 占比 | 替代写法 |
|---|---:|---|
| 质量词堆叠（8K/masterpiece/best quality/award-winning/octane/UE/HDR） | **54.5%** | 材质、光比、镜头、景深 |
| MJ 参数（`--ar/--v/--sref/--stylize/--chaos/--niji`） | **12.8%** | 画幅放项目配置 |
| SD 参数/负向块（`Negative Prompt`、`(word:1.4)`、steps/sampler/CFG/seed/LoRA） | **5.4%** | 正向可见描述；负向只留交付约束 |
| URL/hashtag | **25.6%** | 删除 |
| emoji | **14.1%** | 删除 |
| JSON 外壳 | **10.6%** | 自然语言分层块或按下游 schema |
| 多面板/分镜表 | **24.0%** | 拆成逐镜 prompt |
| 画面文字/排版指令 | **31.4%**（39.1% 的图带文字） | 后期合成；prompt 只写 `no text` |
| 身份锁定段 | **10.3%** | 服装/发型/道具/场景锚点 |
| 模板占位符 `[NAME]/[BRAND]/[CITY]` | **7.1%** | 调用层替换或写死 |
| 显式画幅/分辨率 | **56.1%** | 项目层控制 |

### 7.5 语料的四层骨架（按语料规律重写，非原句）

**骨架 A：单句电影镜头（最推荐，60–120 词）**

```text
[景别/机位 + 焦距] of [主体 + 中性外观] [动作/姿态],
[服装/持有物/材质细节],
in [环境 + 前景/中景/背景],
[光源方向 + 质感 + 时间/色温],
[色彩/氛围],
[介质/风格],
single frame, no text, no watermark.
```

**骨架 B：分层块（复杂场景/连续性要求高）**

```text
Subject: ...
Wardrobe / props: ...
Action: ...
Environment: foreground ... / midground ... / background ...
Camera: [景别], [焦距], [机位高度], [景深]
Light: [来源], [方向], [质感], [色温]
Color / mood: ...
Style / medium: ...
```

**骨架 C：锚点式（连续性优先）**

```text
SCENE ANCHOR: [地点 + 3 个可见材质细节]
SUBJECT ANCHOR: [人物 + 发型 + 服装 + 一件可识别道具]
FIRST FRAME: [主体位置 + 朝向 + 动作]
CAMERA: [景别 + 焦距 + 机位高度 + 景深]
LIGHT: [方向 + 质感 + 色温]
```

**骨架 D：物理事件式（产品/食物/运动/道具）**

```text
[主体] [正在发生的物理动作],
[材质/表面/温度/湿度],
[飞溅/碎屑/蒸汽/汗滴/火星 + 冻结瞬间],
[光源 + 方向 + 高光/阴影],
[镜头 + 景深],
[干净背景/留白].
```

### 7.6 句法 6 条硬规则

1. **一句只承担一个视觉任务**；不要把景别、服装史、心理、品牌故事塞进一句。
2. **具体名词 > 抽象形容词**：`weathered stone gate` > `beautiful gate`；`chipped white paint` > `shabby`。
3. **光线必须带方向或来源**：`window light from camera left`、`low sun behind her`、`overhead fluorescent`。
4. **空间至少两层**：foreground / midground / background 至少写两层。
5. **情绪写可见信号**：`clenched jaw`、`knuckles white`、`chin raised`、`eyes fixed on the other woman`。
6. **风格/介质只留一个主标签**：摄影 / 水彩 / 版画 / 3D 不要混写。

### 7.7 十二类镜头速查

| 镜头 | 核心写法 | 常见坑 |
|---|---|---|
| 特写 | 局部占画面 >50%；85mm/macro；皮肤/材质纹理；背景压成色块 | 特写 + 广角；特写 + 全身动作 |
| 中景 | 腰部以上；50mm；手势 + 服装 + 部分环境；三分线 | 写成半身特写/全身远景；手被裁 |
| 远景 | 主体占比小；24–35mm；三层空间 + 天气/时间事件 + 尺度锚 | 远景 + 85mm 虚化；无尺度锚 |
| 双人 | 左右三分线；朝向/距离/谁看谁；中间负空间 | 两人贴身无空间关系；都看镜头 |
| 群像 | 一个视觉中心；前/中/后三层；服装色/高度差做节奏 | 同一张脸/姿势；人数 >8 |
| 手部 | 手是主体；手指状态 + 指甲/关节/血管 + 接触点 | 手 + 大场景；不写接触点 |
| 雨夜 | 湿地面反射 + 空气雨雾 + 远处霓虹/车灯；背/侧光勾边 | 霓虹堆满无主色；只写 `rainy` |
| 黄昏 | 低角度太阳逆/侧逆光；长影 + 暖冷对比；发丝金边 | 全局橙滤镜；无阴影方向 |
| 室内 | 先定一个主光源；材料 + 2–3 个生活痕迹；机位/透视 | 只写 `cozy`；多光源冲突 |
| 运动 | 冻结受力瞬间；主体清晰 + 背景/肢体动态模糊；汗/尘/水花 | 静态站姿叫运动；全身都清晰 |
| 对峙 | 侧脸/过肩；中间负空间；眼线/下颌/手；硬侧光/逆光；低机位 | 只写 `epic battle`；都看镜头 |
| 静物 | 主体 + 2–4 配物按三角/对角；桌面材质 + 投影；侧光 | 物品太多无主次；平光无体积 |

### 7.8 语料短板（必须主动补）

- **情绪**：`tears` 1%、`micro-expression` 0.3%、`vulnerable/trembling/despair` <1%。重生复仇、隐忍、假笑、崩溃前的镇定，语料几乎不教。
- **镜头运动**：OIP 是生图语料，没有运镜维度；运镜必须走 ArcReel 的 16 值枚举与 vendor 运镜库。
- **画幅**：语料 56.1% 显式写比例；我们放项目层，不写进 prompt。
- **多面板**：24.0% 是分镜板任务；单帧 prompt 必须排除。

---

## 八、可复用模板（直接套，不抄原句）

### 8.1 `image_prompt.scene`（中文，静态单帧）

```text
[主体] @[角色名] + 姿态/视线/手部动作 + 服装材质与细节；
[环境] 地点 + 2–3 件关键物件 + 材质/磨损 + 相对位置（左/右/前/后）；
[光线] 光源 + 方向 + 色温（一笔）；
[氛围] 一个可见介质：雨丝 / 水珠 / 尘埃 / 薄雾 / 落叶 / 反光（一笔）。
```

**约束：**

- 只写**此刻**，不写回忆/闪回/心理活动。
- 不写动作链、不写镜头运动、不写风格词、不写负向词。
- 商品/资产外观从登记描述取材，不自行发明。

### 8.2 `composition` 三字段

```text
shot_type: 9 值枚举之一
lighting: 光源 + 方向 + 色温 + （可选）浅景深/逆光/丁达尔/颗粒
ambiance: 只写环境效果（光斑/反光/阴影/雾/水珠/尘埃），不写光源本身
```

### 8.3 `video_prompt.action`（中文，只写运动）

**内部时间线 ≥2 拍时，按秒写（`compile_prompts.py` 自动生成）：**

```text
0–4s：[主体动作] 抬手，抹掉镜头上的雨；
4–9s：[物件互动] 手指摩挲信纸边缘，纸角被压出折痕；
9–12s：[环境动态] 雨丝斜扫，衣摆被风带起，尘埃在光柱里翻动。
```

**单拍/无时间线时退回整句：**

```text
[主体动作] 抬手，抹雨，肩线下沉；
[物件互动] 手指摩挲信纸边缘，纸角被压出折痕；
[环境动态] 雨丝斜扫，衣摆被风带起，尘埃在光柱里翻动。
```

**禁止：** 复述首帧、镜头运动、内心动词、任务触发祈使词、修辞式动作。
**台词与音效不写进 action**：台词走 `utterances`，音效走 `ambiance_audio`，光线走 `composition.lighting`。
**时间码必须齐全**：内部时间线有几拍，action 就要有几个时间码；缺一拍编译直接拒。

> 来源：LibTV《猫咪vlog，五一游重庆》案例（`/detail/1a7b0b023a30494c8876921347ef9210`）。
> 它的视频节点按 `0-1s / 1-3s / 3-5s` 写动作，但把台词和音效也塞进 prompt —— 那是 LibTV 的字段结构；
> ArcReel 有独立的 `utterances` / `ambiance_audio`，**只吸收时间码，不吸收混写**。

### 8.4 资产与连续性锚

```text
SCENE ANCHOR: 地点 + 3 个可见材质细节（湿沥青 / 锈蚀门轴 / 起皮白漆）
SUBJECT ANCHOR: 人物 + 发型 + 服装 + 一件可识别道具
CONTINUITY LOCK: 服装/道具/场景材质/光位逐字一致
```

> 连续性靠**视觉锚点**，不靠 `preserve identity` 之类的工作流条款。

### 8.5 风格块与 `Avoid`

```text
<style>
风格：<style>
描述：<style_description>
画面比例：9:16（竖屏构图）
</style>

图片：Avoid: 水印、多余文字、Logo
视频：Avoid: BGM、文字字幕、水印、Logo
```

### 8.6 物理事件模板（道具/产品/运动）

```text
[主体] 正在发生的物理动作；
[材质/表面/温度/湿度]；
[飞溅/碎屑/蒸汽/汗滴/火星 + 冻结瞬间]；
[光源 + 方向 + 高光/阴影]；
[镜头 + 景深]；
[干净背景/留白]。
```

---

## 九、自检清单

### 9.1 `image_prompt`

- [ ] scene 是**静态单帧**，没有「先…然后…」动作链？
- [ ] 覆盖主体 / 环境 / 光线 / 氛围中至少三层？
- [ ] 只有一个时空，没有回忆/闪回直述？
- [ ] 已登记角色/场景/道具都用 `@[登记名]`？未登记物件直接写名？
- [ ] `shot_type` 在 9 值枚举内？
- [ ] `lighting` 有光源 + 方向 + 色温（或明确摄影质感）？
- [ ] `ambiance` 是可观察效果，不是「唯美/神秘/忧郁」？
- [ ] 没有把 `lighting` / `ambiance` 整句重复进 scene？
- [ ] scene 没有风格色词（冷色调/暖色调/低饱和）？
- [ ] 负向词在 `Avoid:`，不在正文？
- [ ] 商品 logo/文字/配色/材质/比例/结构未被改写？

### 9.2 `video_prompt`

- [ ] `action` 只写运动与变化，不复述首帧？
- [ ] 内部时间线 ≥2 拍时，`action` 每个节拍都有时间码（`0–4s：…；4–9s：…`）？
- [ ] 台词 / 音效 / 光线没有混进 `action`（分别走 utterances / ambiance_audio / lighting）？
- [ ] `action` 没有镜头运动？
- [ ] 动词物理可观察，没有「陷入/回忆/意识到/决定」？
- [ ] 没有「增加/删除/去掉/修改/替换/改成/延长/续写」？
- [ ] 动作量与时长匹配（5s 一个连贯动作 + 一个细节；8s 一次过渡）？
- [ ] `camera_motion` 在 16 值枚举内？
- [ ] `ambiance_audio` 只写画内音？
- [ ] 出镜台词走 `dialogue`（speaker + line），旁白不重复进 dialogue？
- [ ] 末尾有 `Avoid: BGM、文字字幕、水印、Logo`？

### 9.3 `script_plan`

- [ ] `scene_id` 格式 `E{集}S{两位序号}`？
- [ ] `segment_break` 在每次地点/时间/场景切换后第一镜为 true？
- [ ] `duration_seconds` 在模型支持档位内？
- [ ] 口播秒数不超过时长；超过则拆镜或换更长档？
- [ ] `utterances` 的 dialogue 有 speaker、voiceover 无 speaker？
- [ ] `source_text` 是原文逐字摘录？
- [ ] 出场资产名逐字等于登记名？
- [ ] `new_assets` 覆盖所有未登记资产，决策正确？

### 9.4 每条 prompt 的 10 项终检

- [ ] 主体第一眼能看出来？
- [ ] 有一个具体动作或物理瞬间？
- [ ] 至少一个材质 + 表面状态？
- [ ] 环境至少两层空间？
- [ ] 光有来源 + 方向 + 质感？
- [ ] 镜头有景别 + 焦距 + 景深？
- [ ] 情绪用可见信号写？
- [ ] 没有互相矛盾的风格/光线/材质指令？
- [ ] 没有 MJ/SD 参数、质量词、URL、emoji、身份锁定段？
- [ ] 是单帧任务，没有混入 storyboard/panel/多视角？

---

## 十、明确清单：吸收 / 禁止 / 灰色地带

### 10.1 直接吸收（allow-list）

| 吸收项 | 用法 |
|---|---|
| 材质 + 表面状态 | 每个主体至少 1 材质 + 1 表面状态 |
| 光源方向 + 质感 + 时间/色温 | 每条必须写清“光从哪来” |
| 前/中/后景与遮挡 | 每条至少两层 |
| 物理事件冻结 | 产品/食物/运动/手部必须有一个 |
| 镜头三件套 | 景别 + 焦距 + 景深 |
| 皮肤真实感 | 人像近景 1–2 个，不与磨皮同写 |
| 空气介质 | 与光结合：`mist catching the backlight` |
| 分层块/锚点式 | 复杂镜头用锚点，不用散文 |
| 负空间/三分法 | 对峙/双人/海报必须有空间策略 |
| 克制色彩 | 1 主色 + 1 对比色，写色名与占比 |

### 10.2 禁止（deny-list）

- `--ar/--v/--sref/--stylize/--chaos/--niji/--profile/--raw/--hd`
- `Negative Prompt:` 大段、`(word:1.4)`、`steps/sampler/CFG/seed/LoRA`
- `8K/16K/masterpiece/best quality/award-winning/trending on ArtStation/octane/Unreal Engine/HDR/sharp focus`
- `use my uploaded face / preserve exact identity / STRICT IDENTITY LOCK`
- `storyboard sheet / 3×3 panel / diptych / shot 1,2,3`
- `title reading "..." / typography hierarchy / logo / watermark`
- URL、`#AIart`、emoji、`Prompt 👇`
- `[NAME]/[BRAND]/[CITY]` 占位符
- 动漫 tag 流（`1girl, solo, ...`）
- 同一 prompt 多个矛盾风格（摄影 + 油画 + 3D + 动漫）
- 超过 300 词的单帧散文

### 10.3 灰色地带（保留但改造）

| 写法 | 改造 |
|---|---|
| `cinematic` | 最多 1 次，必须配焦距 + 光位 + 景深 |
| `photorealistic` | 用皮肤纹理、自然肤色、柔光衰减支撑 |
| `film grain` | 写 `fine 35mm grain, subtle` |
| `shot on Sony/Canon/Kodak Portra` | 只作色彩 shorthand，不堆机身/胶片 |
| `negative space` | 写清留在哪（左/上/主体周围） |
| `soft light` | 写来源（窗/阴天/柔光箱）和方向 |
| `reference image` | 只说明参考服装/道具，不写身份条款 |

---

## 十一、来源与复现

| 结论 | 来源 |
|---|---|
| 官方两段式 / image / video 规范 | `arcreel-templates-digest.md`（151/151 模板 + `engine.py` + `script_models.py`） |
| 39 卡逐张细节 | `cards-digest.md`；vendor 原文 `references/vendor/img-gen-taste-cards/` |
| 185 标签 / 12 维 / 概念 / 否定词 | `taxonomy-coverage.md`；`references/taxonomy/oip-visual-v2*.json` |
| 语料统计（全量） | `corpus-full-stats.md` / `.json`（21,168 条 100% 扫描） |
| 语料句式与反模式（抽样） | `corpus-playbook.md` / `corpus-samples.json`（312 条，199 位作者） |
| 词库查询 | `python scripts/taxonomy_lookup.py --dims` |
| 官方模板差距的逐项证据 | `arcreel-templates-digest.md` §10 |

**复现语料检索：**

```powershell
$env:OIP_REPO_ROOT='<CLAUDE_CONFIG_DIR>\open-image-prompts'
python '<CLAUDE_CONFIG_DIR>\skills\img-gen-prompts\scripts\oip.py' search --intent "close-up portrait" --limit 3 --tag "composition:close-up"
```

> ⚠️ 只取元素与粒度，不抄原句；原句里 54.5% 带质量词、25.6% 带 URL/hashtag、10.3% 带身份锁定段。
