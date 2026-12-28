# img-gen-taste 风格卡（39 张）—— 外来原文，未改一字

> **来源**：本机已安装的 skill `img-gen-taste`（`D:\智能体\skills\img-gen-taste\`）的 `references/`，**原样拷贝**。
> 上游数据：[`NanmiCoder/open-image-prompts`](https://github.com/NanmiCoder/open-image-prompts)（`oip-visual-v2` 语料，
> `dataset_version 2026-10-16-0906`）。**蒸馏自 21,168 条提示词 / 35,900 张成品图**。
> **拷贝日期**：2026-10-16。**副本会漂移** —— 上游更新了这边不会自动跟，权威仍是 `D:\智能体\skills\img-gen-taste\`。
>
> ⚠️ **为什么不直接读上游**：nice-skill 要自包含（换机器能跑），不能依赖 `D:\智能体\skills\` 下别的东西还在。
> 卡是**资料**（要读的内容），所以收副本；而 `img-gen-taste/SKILL.md` + `img-gen-prompts/scripts/oip.py` 是**活工具**，只引用、不拷贝。

---

## ⚠️ 三条使用边界（不读会误用）

**① 卡的 `template` 是英文 Midjourney / SD 风格提示词，不能直接喂 ArcReel。**
首尾全是形容词堆（`premium` / `cinematic` / `elegant`），**正是 ArcReel 定义的模型噪声** —— 实测踩坑 #29：
抄 `img-gen-prompts` 的提示词文本 → ArcReel 的空泛词黑名单**直接报错**。
✅ **只取中间段的物理元素**：陈设 / 材质 / 光源方向 / 色板 / 构图数值。
（例：`broad soft window-like side light` → 转写成「一扇大窗的柔光从左前方打来」）

**② `validation_status: corpus-reviewed / generation-pending` ≠ 验证过效果好。**
它的意思是：**语料里有这个视觉语法的证据**，但**没跑过生成盲测**。
`experimental-corpus-reviewed` 更弱（单来源簇），**只能当明示的备选**，不能当主方向。

**③ 题材是摄影 / 广告 / 插画，不是影视短剧。**
这 39 张是**静态单图的美术方向**（海报、产品图、人像棚拍…），没有镜头运动、没有跨镜连续性、没有表演。
✅ **当"视觉语法参考"用**（构图怎么组织、光怎么写、材质怎么描述）；
❌ **不要当"选风格模板"用** —— 选风格走 `shoot-baseline.md` §三/§六。

---

## 怎么读（两层用法）

| 场景 | 做法 |
|---|---|
| **选方向**（`img-gen-taste` 的探索阶段） | 挑 **2–3 张明显不同**的卡 + 各一句取舍，**摆给用户选**，别自己定 |
| **写提示词**（committed 阶段） | 选 1 张主卡 → 按它的 `boundaries` 分清**可替换**与**必须保持** → 转写成 ArcReel 中文画面描述 |

⭐ **卡的正确用法是"塑形不造内容"**（上游原话）：
> 卡只塑形**构图、材质、光、色板、情绪**，**不得偷偷加故事内容、地点、道具、装饰隐喻**。

这条已折进 `shoot-baseline.md` §六 ①（「只说了什么」）。

---

## 每张卡的字段结构（8 个）

```
id / name_zh+name_en
trigger           什么时候用
not_for           ⛔ 什么时候别用        ← 我们吸收成 §六 ②
visual_dna        视觉 DNA（核心是什么）
composition_light_color_material   构图光色材质（⭐ 带数值）
boundaries        可替换 vs 必须保持      ← 吸收成 §六 ④
anti_patterns     ⛔ 会毁掉它的错误       ← 吸收成 §六 ③
template          英文提示词模板（⚠️ 见边界①）
references        真实参考（tweet_id）
```

## 39 张卡索引（按题材分 10 个文件）

### `product-advertising.md` —— 产品广告（7 张）｜ 文件最大，最有参考价值
| id | 中文名 |
|---|---|
| `product-elemental-dark-luxury` | 暗黑元素奢侈品 |
| `product-white-gallery-high-key` | 白色画廊高键产品 |
| `product-kinetic-splash` | 动态液体爆破 |
| `product-as-world-surrealism` | 产品即世界 |
| `product-exploded-identity` | 爆炸结构与切面剧场 |
| `product-midnight-automotive` | 午夜高性能汽车 |
| `product-precision-macro` | 微距机械与贵金属 |

### `portrait-photography.md` —— 人像 / 时尚 / 生活方式（7 张）｜ ⭐ **与影视最像，优先读**
| id | 中文名 |
|---|---|
| `portrait-quiet-luxury-studio` | 安静奢华柔光棚拍 |
| `portrait-graphic-hard-shadow` | 硬影几何时尚 |
| `portrait-skin-first-beauty` | 皮肤优先美妆近景 |
| `portrait-neon-rain-cinematic` | 雨夜霓虹电影人像 |
| `portrait-analog-golden-lifestyle` | Portra 金色日常 |
| `portrait-direct-flash-after-hours` | 直闪夜生活快照 |
| `portrait-monochrome-sculptural` | 黑白雕塑式编辑人像 |

### `illustration-storytelling.md` —— 插画 / 叙事 / 漫画（5 张）
| id | 中文名 |
|---|---|
| `cozy-watercolor-storybook` | 温暖水彩绘本 |
| `cinematic-anime-night-city` | 电影感动漫夜城 |
| `notion-editorial-line-art` | Notion 式编辑线稿 |
| `sixties-pop-comic` | 六十年代波普漫画 |
| `handcrafted-clay-character` | 手作黏土角色 |

### `print-paint-craft.md` —— 版画 / 纸艺 / 水墨（4 张）
| id | 中文名 |
|---|---|
| `limited-ink-risograph-editorial` | 限色孔版印刷编辑图 |
| `layered-papercraft-diorama` | 分层纸雕场景 |
| `minimalist-ink-wash-negative-space` | 极简水墨留白 |
| `expressive-representational-impasto` | 表现性具象厚涂 |

### `sci-fi-fantasy.md` —— 科幻 / 奇幻 / 游戏（4 张）
| id | 中文名 |
|---|---|
| `dark-techno-mythic-cathedral` | 黑暗科技神话圣殿 |
| `floating-isometric-game-world` | 悬浮等距游戏世界 |
| `cozy-retro-pixel-game-assets` | 温馨复古像素游戏资产 |
| `cyberpunk-rain-noir-city` | 赛博朋克雨夜黑色都市 |

### `architecture-interior.md` —— 建筑 / 室内（3 张）
| id | 中文名 |
|---|---|
| `organic-modern-courtyard-cafe` | 有机现代庭院咖啡空间 |
| `cinematic-amber-luxury-interior` | 琥珀电影感奢华室内 |
| `retro-futurist-seaside-resort` | 复古未来海滨度假空间 |

### `landscape-city.md` —— 风景 / 城市（3 张）
| id | 中文名 |
|---|---|
| `landscape-golden-hour-wilderness` | 荒野黄金时刻电影风景 |
| `city-retro-neon-rain` | 雨夜复古霓虹城市 |
| `city-tilt-shift-miniature` | 移轴微缩城市 |

### `poster-cover.md` —— 海报 / 封面（3 张）
| id | 中文名 |
|---|---|
| `retro-city-travel-poster` | 复古城市旅行海报 |
| `monochrome-editorial-city-poster` | 黑白编辑式城市海报 |
| `monumental-3d-word-poster` | 纪念碑式三维大字海报 |

### `graphic-abstract.md` —— 抽象 / 3D / 网页主视觉（3 张）
| id | 中文名 |
|---|---|
| `deconstructed-editorial-collage` | 解构编辑拼贴 |
| `psychedelic-abstract-cover` | 迷幻抽象封面 |
| `faceted-metallic-neo-cubism` | 切面金属新立体主义 |

### `food-drink.md` —— ⚠️ **不是卡，是路由表**（0 张）
上游明确说明：**食物语料没蒸馏出独立卡**（已被产品广告 / 人物生活方式覆盖），
该文件只告诉你按目标转去读哪张卡。**别以为漏拷了。**

---

## 与我们 9 种影视风格的对照（**不是一一对应**）

| 我们的风格（`shoot-baseline.md` §三） | 最接近的卡 |
|---|---|
| 超写实真人 | `portrait-*` 全部 7 张 |
| 2D手绘 / 动画 | `cinematic-anime-night-city`、`sixties-pop-comic`、`notion-editorial-line-art` |
| 水墨风 | `minimalist-ink-wash-negative-space` |
| 3A游戏CG | `dark-techno-mythic-cathedral`、`cyberpunk-rain-noir-city`、`floating-isometric-game-world` |
| 定格动画 | `handcrafted-clay-character`、`layered-papercraft-diorama` |
| 胶片电影 | `portrait-analog-golden-lifestyle`、`landscape-golden-hour-wilderness`、`city-retro-neon-rain` |
| 伪纪录片 | （无对应 —— 卡库偏"精修"，缺记录感） |
| MV视觉 | `psychedelic-abstract-cover`、`faceted-metallic-neo-cubism`、`deconstructed-editorial-collage` |

⚠️ **选风格仍以 §三 的互斥词表 + §六 四问为准**，本对照只用于**找参考**。
