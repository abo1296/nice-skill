# 生产画像（production_profile）v3.6.46

> **第二维：archetype 管「输入怎么来」，production_profile 管「这是哪一种片」。**
> 依据：LibTV 40 个公开案例、四类各 10 个的工作流对照（见 `lib-tv-40-case-study.md`）；另有 50 个广度样本在 `lib-tv-corpus/`。
> 这一维不是硬分类，而是**观测性默认值 + 可执行带宽**：用来选节奏、定提示词预算、判断参考图/音频/宫格是否该出现。

---

## 一、为什么要加这一维

现有 `project-archetypes.md` 只回答「有没有完整剧本 / 是不是参考视频 / 是不是宫格流」。同样叫 `script_driven`，短剧和古风风格片的节奏完全不同：

- 短剧：中位 12s/镜，参考图 1–8 张，常有旁白/对白，提示词约 1600 字。
- 古风风格片：中位 5s/镜，参考图 0–1 张，几乎无音频节点，提示词约 880 字。

如果只按 archetype 走，古风会被写成 12s 长镜 + 大量台词，短剧会被压成 5s 氛围片。`production_profile` 就是补这一层。

---

## 二、与 archetype 正交

| 维度 | 回答的问题 | 取值 | 决定什么 |
|---|---|---|---|
| `archetype` | 输入是什么、必产什么 | `script_driven` / `asset_driven` / `reference_video` / `audio_driven` / `grid_3d` | SOP 分支、必产 artifacts、能不能跳过故事包/镜头账本 |
| `production_profile` | 这是哪一种片、节奏与资源策略 | `short_drama` / `commercial_tvc` / `animation` / `period_style` | 时长档位、提示词带宽、参考图范围、音频/宫格/脚本表策略 |

**两者可以自由组合**，但要满足 archetype 的必产。示例：

| 项目 | archetype | production_profile | 说明 |
|---|---|---|---|
| 都市复仇短剧 | `script_driven` | `short_drama` | 典型：完整剧本 + 12s 左右镜头 + 旁白 |
| 产品 TVC | `script_driven` 或 `asset_driven` | `commercial_tvc` | 产品图/卖点镜为主，可有短台词 |
| 3D 角色短片 | `grid_3d` 或 `asset_driven` | `animation` | 角色/场景资产 + draft→final + 放大 |
| 中式美学氛围片 | `asset_driven` | `period_style` | 单图反复生成，5s 短镜，无音频节点 |
| 古风剧情短剧 | `script_driven` | `short_drama` 或 `period_style` | 有剧情走 short_drama；纯视觉走 period_style |

> 不确定时先问用户「这是剧情片、广告、动画还是风格片？」不要默认。

---

## 三、四个画像

### 3.1 数值表

| profile | 中文 | 时长 min–max | rate | buffer | pause | action_unit | 典型中位 | 提示词带宽 | 参考图 | 音频 | 宫格 | 脚本表 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `short_drama` | 短剧 | 5–15s | 4.0 | 1.0 | 0.4 | 2.5 | 12s | 900–2400 字 | 1–8 | 常见 | 可选 | 非主流 |
| `commercial_tvc` | 广告 TVC | 3–12s | 4.5 | 0.8 | 0.3 | 2.0 | 9.5s | 450–1400 字 | 1–4 | 常见 | 可选 | 非主流 |
| `animation` | 动画 | 5–15s | 3.0 | 1.0 | 0.5 | 3.0 | 10–15s | 900–2400 字 | 2–8 | 常见 | 可选 | 非主流 |
| `period_style` | 古风/风格片 | 3–8s | 3.5 | 0.8 | 0.4 | 2.0 | 5s | 450–1400 字 | 0–1 | 不预期 | 不预期 | 不预期 |

说明：
- `rate` 是台词字/秒的规划值，`buffer` 是首尾余量，`pause` 是标点停顿，`action_unit` 是一个动作拍的秒数。**单镜容量参考**；v3.6.103 起镜数由 `rhythm_plan.json` 决定，不再用画像档位倒推。
- 时长上限不超过本地模型 15s 硬顶；`animation` 在 LibTV 上中位 17.5s，是因为它们用了 20–30s 模型，本地不跟进。
- 表中「提示词带宽」是 LibTV **完整渲染 prompt**（含 Style / Reference_Images / Scene / Composition / Avoid）的字符数。
  本 skill 的 `audit_production_profile.py` 用 `image_prompt.scene + video_prompt.action` 近似，按约 0.4–0.6 缩放：
  `short_drama` / `animation` **350–1200**，`commercial_tvc` / `period_style` **250–900**。两组带宽都在脚本里注明。
- 参考图指角色/场景/道具资产图的数量；不含「上一分镜图」。
- 音频指旁白/对白/音频节点；ArcReel 里对应用 `utterances` 与 TTS。
- 脚本表指外部画布的 script 节点；ArcReel 没有这个节点。

### 3.2 `short_drama`（短剧）

**观测**：191 个视频节点/案（中位 164），`image->video` 主链，`image->image` 做分镜变体，`audio->video` 接口播/对白，`video->video` 做延长。7/10 有音频节点，2/10 用宫格，0/10 用脚本表。

**策略**：
- 用 `rhythm_preset=standard`（或按参考片密度）写配方；`short_drama` 画像只作单镜容量参考（中位 12s，动作镜可到 15s）。
- 提示词要给足动作链与情绪转折；参考图 1–8 张，角色/场景/道具都要绑。
- 旁白/对白是主叙事通道之一；信息密度高的题材不要默认关闭 TTS。
- 宫格可选；交付仍按项目偏好，不默认开。

**不要**：为了「像电影」把每镜拉到 15s 以上（本地也做不到）；用 0 参考图拍多角色对话。

### 3.3 `commercial_tvc`（广告 TVC）

**观测**：22 个视频节点/案（中位 18.5），四类里最轻；`image->image`（产品图变体）与 `image->video` 并重；中位 9.5s；参考图中位 1–4；5/10 有音频节点；2/10 用宫格。

**策略**：
- 用 `commercial_tvc` 档位；3–12s，产品特写可以更短。
- 先列「卖点镜清单」：产品外观、功能动作、使用场景、对比/结果、品牌收尾；每镜只承载一个卖点。
- 提示词比短剧短（450–1400 字），重点是产品一致性、材质、光位与镜头运动。
- 产品图/原图优先于角色参考；人物只作使用场景。
- 音频常见，但不是必需；没有旁白时用画面+字幕/音效承担信息。

**不要**：把 TVC 写成完整三幕剧；用大量角色对白稀释产品；给产品加不存在的文字/Logo（模型会乱码）。

### 3.4 `animation`（动画）

**观测**：45 个视频节点/案（中位 25.5）；`image->video` + `image->image` + `video->video` 三链并存；中位 17.5s（LibTV 模型）；参考图中位 2–8；4/10 用放大模型；draft→final 与宫格/角色裂变是特色；1/10 用脚本表。

**策略**：
- 用 `animation` 档位；本地上限 15s，动作镜可以更长，但不要超硬顶。
- 角色三视图/表情/服装变体先出齐，再进视频；`image_chain` 是常规操作。
- 动作/打斗镜用 `draft_final`：先低成本草稿选动作，再出正片（见 `draft-final.md`）。
- 需要放大时，优先后期放大而不是重生成；本地没有放大模型就如实说明。
- 宫格可用于角色亮相/群像，但拆格后仍要逐镜过意图与连续性审计。

**不要**：用真人写实风格模板做二次元角色；把 30s 长镜直接塞进本地 15s 模型；跳过角色一致性锁。

### 3.5 `period_style`（古风/风格片）

**观测**：22.6 个视频节点/案（中位 17.5）；`image->video` 为主；**0/10 有音频节点、0/10 用宫格、0/10 用脚本表**；中位 5s；参考图中位 0.5–1；16:9 为主。

**策略**：
- 用 `period_style` 档位；3–8s，5s 是默认节奏。
- 以「风格词 + 场景/人物参考图」驱动；单图反复生成，靠构图、光色、材质变化。
- 提示词 450–1400 字，风格词密度高；不要塞长动作链与台词。
- 无音频节点是常态；需要旁白时按项目另行决定，不默认加。
- 画面优先于叙事；如果用户要剧情，改用 `short_drama` 或 `script_driven`。

**不要**：给每个镜头写完整三幕动作；默认加 TTS；默认开宫格；把 16:9 数据当成项目默认画幅（画幅仍由用户拍板）。

---

## 四、`workflow_shape` 枚举

写进 `build/project_profile.json` 的可选数组，用来声明「这条片准备怎么生产」：

| shape | 含义 | ArcReel 里的证据 |
|---|---|---|
| `image_to_video` | 分镜/资产图直接进视频 | 每镜有 `storyboard_image` 或参考图 |
| `image_chain` | 先做 i2i 变体，再进视频 | 同场景多张变体图/角色衍生 |
| `draft_final` | 先草稿再正片 | `versions.json` 有 draft 版本（见 `draft-final.md`） |
| `audio_driven` | 音频/对口型驱动 | `narration_delivery=use_tts` 或有台词驱动 |
| `grid` | 宫格预演/拆格 | `grid_storyboard=true` 或 `grid_images` 非空 |
| `reference_video` | 参考视频换人/续接 | `artifacts.reference_video` 非空 |
| `script_table` | 外部画布的 script 节点 | ArcReel 没有此节点；只作备注，不要求产物 |
| `text_to_video` | 无参考图纯文生视频 | 无参考图、无分镜图的镜头 |

一致性要求（由 `check_project_profile.py` 校验）：
- `archetype=reference_video` → 必须含 `reference_video`
- `archetype=audio_driven` → 必须含 `audio_driven`
- `archetype=grid_3d` → 必须含 `grid`
- 其余 archetype 不强制 shape；`script_table` 在 ArcReel 项目里只作 WARN。

### 四-B、生产车道默认值（v3.6.47）

`plan_video_lanes.py` 不看画像也能跑，但画像决定「默认更偏向哪条车道」：

| profile | 默认车道偏好 | 变体 | 说明 |
|---|---|---|---|
| `short_drama` | `image_to_video` / 高风险 `multi_version` | 1–2 | 12s 中位；首尾镜与手机/文字道具镜出 2 版 |
| `commercial_tvc` | `image_to_video` / 产品特写 `multi_version` | 1–2 | 9.5s 中位；产品图优先，少参考堆叠 |
| `animation` | `image_chain` / 长镜 `draft_final` | 1 | 参考图 2–8；动作镜先草稿再正片 |
| `period_style` | `image_to_video` | 1 | 5s 中位；不上音频链、不默认宫格 |

> 实际车道仍由 `plan_video_lanes.py` 按参考图数量、单镜时长、风险分决定；
> 画像只是解释「为什么这条片普遍短/长、是否需要多版本」。偏离默认时在
> `build/video_lanes.json` 的 `reason` 里能看出来。

---

## 五、`build/project_profile.json` 示例

```json
{
  "archetype": "script_driven",
  "production_profile": "short_drama",
  "workflow_shape": ["image_to_video", "audio_driven"],
  "aspect_ratio": "9:16",
  "target_duration_seconds": 164,
  "narration_delivery": "use_tts",
  "audio_backend": "dashscope/qwen3-tts-flash",
  "artifacts": {
    "story_package": "build/story_package.json",
    "shot_ledger": "build/shot_ledger.json",
    "production_script": "ep1-导演生产稿.md",
    "visual_refs": null,
    "reference_video": null,
    "audio_track": null,
    "audio_segments": null,
    "grid_images": []
  }
}
```

两个新字段都可选：
- 缺失 → `check_project_profile.py` 报 1 条 WARN，不阻断旧项目。
- 写了 → 必须合法；非法枚举/类型/矛盾一致性直接 FAIL。

---

## 六、可借 / 不可借（从 LibTV 40 案例）

### 可借

1. **画像化节奏**：短剧 12s、广告 9.5s、动画长镜、古风 5s，而不是所有片一个档位。
2. **参考图预算**：短剧/动画多参考（1–8），古风少参考（0–1），广告产品图优先。
3. **提示词长度分层**：剧情/动画长提示词，广告/古风短提示词；不是越长越好。
4. **draft→final**：动画/动作镜先草稿后正片，省钱且可控。
5. **宫格按需**：短剧/广告/动画可选，古风不默认；拆格后仍逐镜审计。
6. **音频按片种**：短剧/广告/动画常见，古风不预期；不要所有项目默认 TTS。

### 不可借

1. **云端模型依赖**：`star-video2.5` / `lib-image-2` / `kling` / `mj` 等不是本机能力；只借策略，不借依赖。
2. **30s 长镜**：本地硬顶 15s；数据里的 20–30s 节点不跟进。
3. **16:9 默认**：数据里 16:9 多，但本项目交付偏好仍按用户拍板；不要改默认画幅。
4. **14 列分镜表 / `{{Mixed N}}` / `{{Image N}}`**：与 ArcReel `@[名称]` 契约冲突，不吸收。
5. **宫格当最终素材**：分辨率只有 1/4，仍只作预演/拆分源。
6. **画面内烧字**：部分案例源视频自带文字，是缺陷不是风格；我们的提示词继续用 `Avoid` 压文字。

---

## 七、数据来源与局限

- 数据：`<LIBLIB_EXPORT>\batch50\`（`cases_full.json`、`workflow_compare.md`、`workflow_compare.json`、`{uuid}.json`）。
- 40 案例：短剧/广告 TVC/动画/古风各 10 个；分类依据标签 + 描述 + 主要生产形态，跨类案例在对照表中注明。
- 局限：观察性数据，不是因果；不同案例使用不同模型/画幅/时长；提示词长度按全文统计；部分 30s 节点可能不是单镜。因此带宽只做 WARN，不做硬 FAIL。
- ⚠️ **「短剧中位 12s」是 40 个案例的案例级节点中位，不是全量。** 同一批语料：298 案例 n=11614 的节点中位 **6s**；50 案例的 2573 个节点里 **5s 是众数（402 个）**，12s 只有 62 个。不要把 12s 当通用单镜；成片切镜另按 `shot-rhythm.md`。

---

## 七-B、298 案例补充：复制榜为主（v3.6.51）

> 数据：复制画布 Top 200 + 点赞 Top 200 的并集 = **298 个唯一案例**（291 有画布）。
> 明细见 [`lib-tv-298-patterns.md`](lib-tv-298-patterns.md)。

### 对画像的三处修正

1. **asset_driven 是一级能力，不是边缘路径**：298 个里 **88% 是参考图/资产驱动**，只有 8% 是剧本驱动。
   - `asset_driven` 138 + `asset_driven+audio` 124；
   - `script_driven` 15 + `script_driven+audio` 9。
   - 含义：`reference_video` / `image_chain` / 资产卡驱动必须能独立跑，不要默认所有项目都从剧本开始。
2. **长提示词是常态**：视频提示词 n=10538，**中位 794 字，p90 3767 字**。
   - 现有画像带宽（350–1200 字）只是「典型区间」，复杂动作/多角色镜头可以到 2000–4000 字。
   - 但长提示词必须**结构化**（人物/道具/场景分条 + 按秒动作 + 摄影参数），不是堆形容词。
3. **draft / 超分 / 擦除都是工作流环节**：
   - `star-video2.5-draft` 出现 **363 次** → draft→final 是主流，对应 `draft-final.md`。
   - `topaz-video-upscaler` 743 次、`volcano-video-upscaler` 83 次 → 超分是后处理；**本地 ArcReel 没有内置超分，别写成已有能力**。
   - `volcano-subtitle-eraser` 62 次 → 源视频烧字是行业常见缺陷；我们的策略仍是「生成前抑制 + 生成后全帧扫」，擦除只作兜底。

### 复制榜 vs 点赞榜

| | 复制榜 | 点赞榜 |
|---|---|---|
| 头部 | 工具/模板/工作流（STORM 换人模板 copy 964 / like 41） | 完整短片/视觉奇观（《铁兵小队》like 2352 / copy 264） |
| 吸收什么 | 节点结构、参数配方、可复用模板 | 选题、类型、节奏、视觉方向 |

**结论：吸收工作流以复制榜为主，吸收内容方向以点赞榜为辅。**

### 观测值（不是硬限制）

- 视频时长：中位 **6s**，p90 **22s**（含少量长视频/拼接节点）。
- 画幅：案例里 16:9 占绝对多数，9:16 很少——这是**平台分布**，不是我们的交付默认；画幅仍按用户拍板。
- 模型频次：`star-video2.5` 4813、`star-video2` 3828、`kling-v3-omni` 840、`kling-video-o3` 774。
  **全部是云端依赖，只借策略，不借能力。**

## 八、自检

- [ ] `production_profile` 是否显式写出，而不是默认成 `short_drama`？
- [ ] `workflow_shape` 是否与 archetype 一致（reference_video/audio_driven/grid_3d）？
- [ ] 镜数是否由 `rhythm_plan.json` 派生（`plan_shots.py --rhythm-plan`），而不是手改数字？
- [ ] 参考图数量是否在画像范围内；短剧/动画是否为 0 参考？
- [ ] 古风是否误加了 TTS/宫格/脚本表？
- [ ] 是否把云端模型或 30s 长镜当成默认能力？
- [ ] 生成前是否跑过 `audit_production_profile.py`？
