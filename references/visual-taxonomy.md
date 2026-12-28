# 视觉词表 `oip-visual-v2` —— 写画面描述的 12 个维度

> **这份文件是什么**：把作者公开数据集 `open-image-prompts` 的**封闭分类体系**（12 维度 / **185 标签**）
> 收进 skill，并在每一维上标出**它该落到 ArcReel 的哪一列** —— 后半截是我们加的（外部词表 → ArcReel 契约的翻译）。
>
> **来源**：<https://github.com/NanmiCoder/open-image-prompts>（`NanmiCoder/open-image-prompts`）
> **版本**：`taxonomy_version = oip-visual-v2` · `dataset_version = 2026-10-16-0906`
> **规模**：21,168 源提示 / 35,900 图 / 2,075 视频 / 42,334 翻译 / 248,046 提示词标签 / **185 分类标签**
> **许可**：taxonomy、标签、翻译为 **CC BY 4.0**（可收录，须注明出处）；源提示词与源图**归各自作者**，未 relicense。
> 本目录副本：`taxonomy/oip-visual-v2.json`（词表）· `taxonomy/oip-visual-v2-intent.json`（意图解析）· `taxonomy/public-corpus.json`（计数清单）

---

## ⚠️ 三条铁律（先读这段，否则收进来反而有害）

### 铁律一：**索引词 ≠ 提示词**（最重要）

词表是**给检索用的索引**，**不是能抄进提示词的词**。反例就在表里：

| 标签 | 中文 | 问题 |
|---|---|---|
| `visual_style:cinematic` | **电影感** | 正是 v5.2 定义的**模型噪声**，也是踩坑 #29 / #33 的原凶 |
| `composition:negative-space` | 留白 | ArcReel 分镜里说「留白」无信息量，要写"主体偏左、右侧 1/3 空" |
| `mood:elegant` / `luxurious` | 优雅 / 奢华 | 空泛形容词，`check_contract.py` 的空泛词黑名单会报 |

✅ **正确用法**：拿这些词去 `oip.py search` **找参考**；写提示词时**把它翻成可观察事实**。
（`cinematic` → 「低照度高对比、主光单一方向、浅景深」）

### 铁律二：标签是**检索入口**，不是**画面内容**

检索时**必须用词表里的标签词**，否则解析不出来 —— 踩坑 #30 实测：输入「宋代香道 香炉」→ `must_tags = []`，命中 6 条全无关；
换成标签词「突出手部 极近特写 侧光 暖色调 静物」→ **6/6 命中**。

### 铁律三：`min/max` 是**粒度标准**（"提示词该写多细"的量化答案）

每维都有 `min`–`max`：**至少给几个标签、最多给几个**。这就是"一条画面描述该覆盖几维、每维几个点"的行业口径。
低于 `min` = 写得太粗（模型自由发挥）；超过 `max` = 塞太满（互相打架）。

### ⚠️ 跨维重名：检索/锁定必须带维度前缀

有 4 组标签同名不同维：

| 标签 | 出现在 |
|---|---|
| `black-and-white` | `visual_style` / `color_palette` |
| `graphic-design` | `subject_type` / `visual_style` |
| `abstract` | `subject_type` / `visual_style` |
| `editorial` | `visual_style` / `usage` |

只写标签名会有歧义，必须写 `维度:标签`（如 `color_palette:black-and-white`）。
另有一条别名命中多个标签的预期行为（如 `fashion editorial` 同时命中 `subject_type:fashion-person`、`visual_style:editorial`、`visual_style:fashion`），检索时不要惊讶于“过标”。

---

## 怎么用（SOP ② 的一步）

写画面描述**之前**，照下面 12 维逐维过一遍，**每维填够 `min` 个、不超 `max` 个**：

```
对照本表选定每维的词 → 拿这些词去 oip.py search 找参考 → 只取画面元素、
不抄它的提示词文本 → 转写成 ArcReel 的中文可观察事实 → 填进画面描述 / style / Avoid
```

⚠️ 与 `img-gen-prompts` 检索的血缘关系：**本表是检索的输入**，那份 skill 是检索的**执行器**。
两者是同一个数据集的**两面**（词表 / 记录），不是两套体系。

---

## 一、`subject_type` 主体 ｜ 18 个 ｜ **必填 1–3 个**

> **→ 落到**：画面描述的**主体句**；资产图的 `description`

| 标签 | 中文 | | 标签 | 中文 |
|---|---|---|---|---|
| `portrait` | 人物肖像 | | `food-drink` | 食物与饮品 |
| `beauty-closeup` | 美妆特写 | | `still-life` | 静物 |
| `fashion-person` | 时尚人物 | | `architecture-interior` | 建筑或室内 |
| `couple` | 情侣 | | `landscape-nature` | 风景或自然 |
| `group` | 群像 | | `city-street` | 城市或街道 |
| `character` | 角色 | | `animal` | 动物 |
| `product` | 产品 | | `graphic-design` | 平面设计 |
| `vehicle` | 交通工具 | | `ui-screen` | 界面或屏幕 |
| | | | `diagram-document` | 图表或文档 |
| | | | `abstract` | 抽象 |

## 二、`human_attributes` 可见人物特征 ｜ 13 个 ｜ 0–3 个

> **→ 落到**：`visual-design.md` §三 服化道连续性（**跨镜必须一致**的外观状态）

长发 `long-hair` · 短发 `short-hair` · 卷发 `curly-hair` · 面部胡须 `facial-hair` · 眼镜 `glasses` ·
太阳镜 `sunglasses` · 头饰或帽子 `headwear` · 妆容 `makeup` · 珠宝配饰 `jewelry` · 可见纹身 `tattoo-visible` ·
赛博义体特征 `cybernetic-feature` · 面具 `mask` · **突出手部 `hands-prominent`**

⚠️ `hands-prominent` 是**检索时最有效的词之一**（实测命中率高）—— 手部是 AI 生成的重灾区，写分镜时值得主动查参考。

## 三、`visual_style` 视觉风格 ｜ 25 个 ｜ **必填 1–2 个**

> **→ 落到**：ArcReel 的 **`style` 字段**（自动注入每一条分镜图提示词第一行）。见 `visual-design.md` §一
> ⛔ **禁止直接抄标签名**（铁律一）—— 必须转写成「质感→题材调性→主色→光线→景深→质感细节」六格

摄影 `photography` · 编辑摄影 `editorial` · 时尚摄影 `fashion` · 生活方式 `lifestyle` · 产品摄影 `product-photography` ·
**电影感 `cinematic`⛔** · 胶片或复古 `film-vintage` · 黑白 `black-and-white` · 插画 `illustration` ·
数字绘画 `digital-painting` · 动漫或漫画 `anime-manga` · 美漫 `comic` · 线稿 `line-art` · 水彩 `watercolor` ·
油画 `oil-painting` · 3D 渲染 `3d-render` · 黏土渲染 `clay-render` · 游戏美术 `game-art` ·
平面设计 `graphic-design` · 像素艺术 `pixel-art` · 拼贴 `collage` · 超现实 `surreal` · 复古 `retro` ·
极简 `minimal` · 抽象 `abstract`

⭐ **与我们 9 种影视风格的对照**（`shoot-baseline.md` §三）：
`photography`≈超写实真人 · `anime-manga`/`illustration`≈2D手绘 · `watercolor`≈水墨（近似）·
`3d-render`/`game-art`≈3A游戏CG · `clay-render`≈定格动画 · `film-vintage`≈胶片电影。
**两套不是一一对应**，选风格仍以 §三 的互斥词表为准，本表只用来**检索参考**。

## 四、`composition` 构图 ｜ 16 个 ｜ **必填 1–3 个**

> **→ 落到**：画面描述 + `skill-bridge.md` **模板 B**（运镜与构图）

**景别**：极近特写 `extreme-close-up` · 近景特写 `close-up` · 中景 `medium-shot` · 全身构图 `full-body` · 广角远景 `wide-shot`
**机位**：平视 `eye-level` · 仰视 `low-angle` · 俯视 `high-angle` · 航拍视角 `aerial-view` · 俯拍平铺 `overhead-flatlay`
**组织**：居中 `centered` · 三分法 `rule-of-thirds` · 对称 `symmetry` · 留白 `negative-space` · 对角线动势 `dynamic-diagonal` · 多分屏 `multi-panel`

⚠️ **每组最多选 1 个**（JSON 维度原文：*At most one label from each group*）：景别不能同时 `close-up` + `medium-shot`，机位/组织同理。总共 1–3 个＝三组各取一个。

⚠️ `multi-panel` 多分屏 ≈ 我们的**宫格分镜**（踩坑 #26：宫格把分镜图砍到 1/4 分辨率）。

## 五、`camera_lens` 相机与镜头 ｜ 14 个 ｜ 0–3 个

> **→ 落到**：画面描述（焦段 / 景深 / 运动）

浅景深 `shallow-depth-of-field` · 深焦 `deep-focus` · 广角 `wide-angle` · 长焦 `telephoto` · 微距 `macro` ·
鱼眼 `fisheye` · 移轴 `tilt-shift` · 正交视图 `orthographic` · 等距视图 `isometric` · 35mm 胶片 `35mm-film` ·
50mm 标准镜头 `50mm-standard` · **85mm 人像镜头 `85mm-portrait`** · 动态模糊 `motion-blur` · 长曝光 `long-exposure`

⭐ **焦段是最"抗噪声"的一类词** —— `85mm` 比「唯美」有效得多。这是 `visual-design.md` §一「能给数值就给数值」的实例来源。

## 六、`lighting` 光线 ｜ 15 个 ｜ 0–3 个

> **→ 落到**：`composition.lighting` + `visual-design.md` §四 光线连续性（**一场戏只能一个主光方向**）+ `shoot-baseline.md` §二 色温曲线

柔光 `soft-light` · 硬光 `hard-light` · 轮廓光 `rim-light` · 逆光 `backlit` · 侧光 `side-lit` · 顶光 `top-lit` ·
黄金时刻 `golden-hour` · 蓝调时刻 `blue-hour` · 影棚光 `studio-light` · 自然日光 `natural-daylight` ·
霓虹光 `neon-light` · 烛光 `candlelight` · 体积光 `volumetric-light` · 高调光 `high-key` · 低调光 `low-key`

## 七、`color_palette` 色彩 ｜ 14 个 ｜ 0–2 个

> **→ 落到**：`visual-design.md` §二 **色彩脚本**（每场主色/辅色/色温/情绪意图）

单色 `monochrome` · 黑白 `black-and-white` · 暖色调 `warm-tones` · 冷色调 `cool-tones` · 粉彩 `pastel` ·
低饱和 `muted` · 高饱和 `vibrant` · 高对比 `high-contrast` · 大地色 `earthy` · 霓虹色 `neon` ·
互补色 `complementary` · 类似色 `analogous` · 暗调氛围 `dark-moody` · 白色极简 `white-minimal`

## 八、`mood` 氛围 ｜ 15 个 ｜ 0–2 个

> **→ 落到**：`shoot-baseline.md` §二 **色温情绪曲线**（氛围靠色温实现，不靠形容词）

平静 `calm` · 温馨 `cozy` · 欢快 `joyful` · 浪漫 `romantic` · 梦幻 `dreamy` · 神秘 `mysterious` ·
戏剧性 `dramatic` · 忧郁 `melancholic` · 紧张 `tense` · 未来感 `futuristic` · 怀旧 `nostalgic` ·
俏皮 `playful` · 优雅 `elegant` · 奢华 `luxurious` · 活力 `energetic`

## 九、`scene` 场景 ｜ 21 个 ｜ 0–2 个

> **→ 落到**：场次标题 + `shoot-baseline.md` §一 **空间锚点卡**（换场重定）

影棚 `studio` · 家居室内 `indoor-home` · 咖啡馆或餐厅 `cafe-restaurant` · 办公室或工作区 `office-workspace` ·
零售店 `retail-store` · 街道 `street` · 城市景观 `cityscape` · 小巷 `alleyway` · 屋顶 `rooftop` · 海滩 `beach` ·
森林 `forest` · 山地 `mountain` · 沙漠 `desert` · 花园 `garden` · 水下 `underwater` · 外太空 `outer-space` ·
奇幻世界 `fantasy-world` · 科幻室内 `sci-fi-interior` · 历史场景 `historical-setting` · 运动场景 `sports` · 舞台 `stage`

## 十、`workflow` 生成工作流 ｜ 12 个 ｜ 0–3 个 ｜ ⚠️ **仅提示词（`applies_to: ["prompt"]`）**

> ⛔ **ArcReel 用不上这一维** —— 它自己管生成方式（`generation_mode` / `grid_storyboard` / i2v 还是 r2v）。
> 这一维**只在检索时有用**（过滤出"和我的生成方式相同"的参考）。

文生图 `text-to-image` · 图生图 `image-to-image` · 参考图引导 `reference-guided` · 局部重绘 `inpainting` ·
扩图 `outpainting` · 风格迁移 `style-transfer` · **角色一致性 `character-consistency`** · 产品合成 `product-composite` ·
界面原型 `ui-mockup` · 矢量生成 `vector-generation` · 3D 渲染流程 `3d-rendering` · 照片修复 `photo-restoration`

## 十一、`usage` 用途 ｜ 15 个 ｜ 0–2 个

> **→ 落到**：ⓠ 建项目时的**题材**（`ad` / `drama` / …）

广告活动 `ad-campaign` · 社交媒体内容 `social-post` · 封面设计 `cover-art` · 专辑封面 `album-cover` ·
海报 `poster` · 编辑配图 `editorial` · 头像 `avatar` · 商品详情 `product-listing` · 电商 `ecommerce` ·
品牌视觉 `brand-identity` · 演示文稿 `presentation` · 游戏资产 `game-asset` · 概念设计 `concept-art` ·
网站主视觉 `website-hero` · 印刷设计 `print-design`

## 十二、`quality_flags` 客观标记 ｜ 7 个 ｜ 0–3 个 ｜ ⭐ **这一维是"要避免的"**

> **→ 落到**：`Avoid:` 行（负向）+ `qc.md` 的检查项
> ⚠️ 检索时**要 penalize（降权）**这些标记的记录（`retrieval-contract.md` §3 明确规定）。

画面文字 `embedded-text` · 标志或水印 `logo-watermark` · 多面板布局 `multi-panel-layout` ·
截图或界面 `screenshot-ui` · 文字主导 `typography-heavy` · **可见瑕疵 `visible-artifacts`** · **需要复核 `needs-review`**

⭐ **前 5 个是"画面里出现的东西"，后 2 个是"这条记录本身的质量问题"** ——
检索到带 `needs-review` / `visible-artifacts` 的参考，**不要拿来学**。

---

## 附一、概念映射（13 个）—— 一个词自动展开成一串标签

`oip-visual-v2-intent.json` 的 `concepts`：用户说一个概念词，解析器自动补上关联标签。

| 概念 | 别名（部分） | 硬补 `must` | 软补 `should` | 禁止 `forbidden` |
|---|---|---|---|---|
| `cyberpunk` | cyberpunk / 赛博朋克 | — | 氛围:未来感 + 光线:霓虹光 + 色彩:霓虹色 | — |
| `sneaker` | sneaker / 运动鞋 | — | 主体:产品 + 风格:产品摄影 | — |
| `childrens-book` | children's book / 绘本 | 主体:人物 + 风格:插画 | 氛围:俏皮 | 质量:截图界面 + 质量:Logo水印 |
| `perfume` | perfume / 香水 | 主体:产品 + 风格:产品摄影 | — | — |
| `city-travel-poster` | 城市旅行海报 | 主体:城市街景 + 场景:城市景观 + 用途:海报 | — | — |
| `japanese-garden` | japanese garden / 日式花园 | 主体:自然风景 + 场景:花园 | — | — |
| `rain-race-car` | 高速雨天赛车 | 主体:车辆 | — | — |
| `jewelry-product` | jewelry / 珠宝 | 主体:产品 | — | — |
| `tech-product` | tech product / 电子产品 | 主体:产品 | — | — |
| `teal-orange-palette` | teal-orange / 青橙 / 青色和橙色 | 色彩:互补色 | — | — |
| `child-friendly` | for children / 儿童 / 少儿 | 氛围:俏皮 | — | — |
| `whale` | whale / 鲸鱼 | 主体:动物 | — | — |
| `tattoo` | tattoo / 纹身 | — | — | — |

> `must` = 硬约束，`should` = 软偏好（`cyberpunk` / `sneaker` 只是 should，别当硬约束用）。
> 只有 `tattoo` 真的没有自动补标签。
>
> ⚠️ **只对检索生效**，不要把这些概念当成 ArcReel 的字段。

## 附二、否定词表（5 条）—— 用户说"不要 X"，解析器自动排除

| 用户措辞（部分） | 排除的标签 |
|---|---|
| no text / without text / 不带文字 / 不要文字 / 无字 / 纯画面 | **同时排除** `quality_flags:embedded-text` **和** `quality_flags:typography-heavy` |
| no typography / 不要排版 / 无排版 | `quality_flags:typography-heavy` |
| no logo / 无水印 | `quality_flags:logo-watermark` |
| no panels / 单幅画面 | `composition:multi-panel` |
| not black and white / 不要黑白 | `visual_style:black-and-white` |

⭐ **只有这 5 条** —— 其余否定要靠 `--tag` 显式锁定，别指望自然语言否定都解析得出来。
⚠️ 否定词是 **many-to-many**：`no text` / `纯画面` 一条会同时排掉「画面内文字」和「重排版」两类，不是 1:1。

## 附三、别名表（95 条）—— 中英双向

完整表在 `taxonomy/oip-visual-v2-intent.json` 的 `label_aliases`。**中文别名已全部内建**
（如「近景特写」→ `composition:close-up`、「雨夜小巷」→ `scene:alleyway`），
所以**中文检索可直接用中文标签名**，不必先翻英文。

> 口径：**95 条 = 95 个标签条目**（不是 95 个字符串）；展开后共 **472 个别名串**。

`mode` 有两种：`must`（硬约束）/ `should`（软偏好）—— 见 `retrieval-contract.md` §2。

---

## 从标签到画面描述（转写规则）⭐

> **这一节是"拉满"的最后一环**：词表收进来了、官方规范也在，但两边没互相指认 —— 本节把它们接起来。

### 骨架用官方四层，词库用本表 12 维

官方 `image_prompt_writing_guide.md` 规定 `image_prompt.scene` 必须是 **主体 → 环境 → 光线 → 氛围** 四层的
**连贯叙述句**（原文与正反例见 [`arcreel-contract.md`](arcreel-contract.md) §3.2）。
**这 12 维不是另一套骨架，是往里填的词库**：

| 官方四层 | 从本表哪几维取词 |
|---|---|
| 主体（姿态/表情/服装） | `subject_type` · `human_attributes` |
| 环境（陈设/物件） | `scene` · `composition`（定取景） |
| 光线（光源+方向+色温） | `lighting` · `camera_lens` |
| 氛围（可见信号） | `mood`（**必须转写**，见下）· `color_palette` |
| （另）影像质感 | `visual_style` · `camera_lens` |

⭐ **两边口径一致**：官方说「至少应覆盖主体/环境/光线/氛围中**三层**」，本表的 `min` 是同一件事。
⚠️ **`quality_flags` 不进正文** —— 它反向进 `Avoid:` 行。

### ⛔ 转写的总铁律

**不要写标签名**（`cinematic` / `low-key` / `elegant`），要写它**指的那个可观察事实**。
下面这批中文写法**就是官方规范里点名认可的**（`image_prompt_writing_guide.md` 原文 + §3.2 正例）。

### 一、`lighting` → `composition.lighting`（15 个，最该转写）

| 标签 | ✅ 这么写 |
|---|---|
| `side-lit` | 光从画面左侧打来 |
| `backlit` | 逆光，主体成剪影，边缘留一线亮 |
| `rim-light` | **轮廓光勾边** |
| `volumetric-light` | **丁达尔光柱** / 尘埃在光柱里翻飞 |
| `soft-light` | 柔光，阴影边缘过渡缓慢 |
| `hard-light` | 硬光，投下边缘清晰的影子 |
| `golden-hour` | 低角度暖阳（约 3000K） |
| `blue-hour` | 天光将尽，整体青蓝（约 8000K） |
| `candlelight` | 单点烛火，暖橙，随呼吸晃动 |
| `low-key` | 大面积暗部，只留一束主光 |
| `high-key` | 高调，几乎无阴影，白上加白 |
| `neon-light` | 霓虹反射（**写明颜色**） |
| `natural-daylight` | 自然日光（**写明方向**） |
| `studio-light` | 影棚光（**写明灯位**） |
| `top-lit` | 顶光，眼窝与颧骨下方压暗 |

> **方向 + 色温是官方硬要求**，缺一不可。官方正例：「左侧窗户透入的**暖黄色**晨光（**约 3500K**）」。

### 二、`camera_lens` → 官方说的「摄影质感术语」

| 标签 | ✅ 这么写 |
|---|---|
| `shallow-depth-of-field` | **浅景深**，背景虚化 |
| `deep-focus` | 深焦，前后景都清晰 |
| `macro` | 微距，细节充满画面 |
| `wide-angle` | 广角，边缘略有拉伸 |
| `telephoto` | 长焦压缩空间 |
| `35mm-film` | **35mm 胶片颗粒感** |
| `85mm-portrait` | 85mm 人像焦段感 |
| `motion-blur` | 运动拖影 |
| `long-exposure` | 长曝光拖尾 |
| `fisheye` | 鱼眼，四周强弯 |
| `tilt-shift` | 移轴，上下虚中间实 |
| `orthographic` / `isometric` | 正交 / 等距视图（无透视） |
| `50mm-standard` | 50mm 标准视角 |

> ⚠️ 官方**明确允许**在这层附加摄影质感术语（原文点了「浅景深 / 逆光剪影 / 丁达尔光柱 / 轮廓光勾边 / 35mm 胶片颗粒感」）
> —— 所以这一层是**唯一可以带术语**的地方（`scene` 正文里仍然要禁术语）。

### 二-B、`composition` + `camera_lens` → 真实尺度与画面占比（⭐ 2026-10-17 补）

**为什么单独补**：外来提示词（OIP 21k 语料 / 39 张风格卡）看着"比例合理"，不是因为形容词写得好，
而是因为它们**显式写了取景范围、机位高度、焦段、主体与背景各占画面多少**。我们之前的模板只写「中景」，
模型只能自由发挥，于是把 1.55 米的老人画得比六层楼还大。

**从外来提示词里读出来的六类尺度信号**（只取表达方式，不抄英文形容词）：

| 外来写法 | 转写成 ArcReel 的可观察事实 |
|---|---|
| `full-body` / `full body shot` | 全身入画，头顶到鞋底完整；人物占画面高度约 1/3 |
| `wide-shot` / `wide angle` | 广角远景，环境占主导；人物约 1/5–1/3 高，前景大、背景远 |
| `low-angle` / `worm's eye view` | 机位低于人物腰部/贴近地面，向上仰拍；楼体向上收束 |
| `wide-angle` / `24mm` / `35mm` | 写明焦段与透视：24–35mm 广角，前景放大、背景后退 |
| `background occupies 99% of frame` | 写明占比：背景楼体占画面上方约 2/3，人物只占下方 1/3 |
| `natural proportions maintained` | 人物与门/窗/车按真实尺寸，不压缩、不拉长、不变形 |

**写法模板**（一段话至少含 4 项）：

> 中远景，24mm 广角，机位高约 1.5 米、在院门内侧距人物约 8 米；人物全身入画，身高约 1.55 米，
> 占画面高度约 1/3；前景湿地面占画面下方 1/3，两侧六层老楼夹出纵深，楼体占画面上方 2/3；
> 单元门高约 2.1 米，人物明显矮于门框；人物与建筑按真实比例，无压缩变形。

**禁止**：只写「中景/全景/广角」而不给机位高度、距离、焦段、人物占画幅比例。

### 三、`mood` → ⚠️ **必须转成可见信号**（最容易写错的一维）

官方对 `composition.ambiance` 的规定是「描述**可观察的环境效果**（如「薄雾弥漫」「尘埃在光柱里翻飞」），
**避免抽象情绪词**」。所以 `mood` 标签**不能直接写**：

| 标签 | ❌ 别这么写 | ✅ 转成可见信号 |
|---|---|---|
| `calm` | 平静 | 画面里没有动态，光线稳定，水面无波 |
| `cozy` | 温馨 | 暖光 + 织物纹理 + 冒热气的器皿 |
| `joyful` | 欢快 | 高饱和色块 + 上扬的肢体 + 发梢扬起 |
| `romantic` | 浪漫 | 单一暖光源 + 柔焦 + 边缘高光溢出 |
| `dreamy` | 梦幻 | 薄雾 + 高光溢出 + 轮廓发虚 |
| `mysterious` | 神秘 | 大面积暗部 + 一道漏光，主体半个身子在暗处 |
| `dramatic` | 戏剧性 | 强对比 + 硬光 + 斜长的影子 |
| `melancholic` | 忧郁 | 低照度 + 冷色温 + 视线下垂、肩线下沉 |
| `tense` | 紧张 | 空气凝滞无风、指节发白、下颌收紧 |
| `futuristic` | 未来感 | 冷色 + 无磨损的平整表面 + 自发光边缘 |
| `nostalgic` | 怀旧 | 降饱和 + 暖黄 + 可见颗粒 |
| `playful` | 俏皮 | 轻微歪斜的构图 + 不对称摆放 + 亮色点缀 |
| `elegant` | 优雅 | 对称或强留白 + 低饱和 + 线条干净 |
| `luxurious` | 奢华 | 深色基调 + 金属反光 + 厚重材质（石材/皮革） |
| `energetic` | 活力 | 高饱和 + 运动拖影 + 对角构图 |

> ⚠️ **这张表是转写示范，不是词典** —— 遇到没列的，按同一逻辑自己转：**问「这个情绪在画面里看得见的那一件事是什么」**。

### 四、`composition` / `color_palette` / `scene` —— **基本直译，不需要转写**

这三个维度的标签名本身就是中文可观察词（「近景特写」「仰视」「暖色调」「雨夜小巷」），直接用。
⚠️ 只有两个例外：
- `negative-space`（留白）→ 要写**量**：「主体偏左，右侧 1/3 空」（见铁律一）
- 多色/互补/类似 → 要写**具体色名与占比**，别写「互补色」这个术语（见 [`visual-design.md`](visual-design.md) §一「能给数值就给数值」）

### 五、`visual_style` → 走 `style` 字段，**不进画面描述**

⛔ 正相反：`style` 是**自动注入**每一条提示词的第一行的，**画面描述里不要再重复风格词**。
写法见 [`visual-design.md`](visual-design.md) §一（六格：质感→题材调性→主色→光线→景深→质感细节）。

---

## 与既有文件的关系（别重复读）

| 想要 | 读哪份 |
|---|---|
| **12 维该想什么、每个标签叫什么** | **本文件** |
| 拿这些词**去查真实参考**（提示词+成品图） | 🔗 `img-gen-prompts`（`oip.py search`） |
| 选风格的**四问 + 互斥词表** | `shoot-baseline.md` §三 / §六 |
| `style` 字段**具体怎么写** | `visual-design.md` §一 |
| 色彩脚本 / 光线连续性 / 服化道 | `visual-design.md` §二/§三/§四 |
| 39 张**风格卡原文** | `vendor/img-gen-taste-cards/` |
