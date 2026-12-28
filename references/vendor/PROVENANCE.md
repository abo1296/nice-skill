# 外来技能收录台账

> **为什么有这个目录**：本 skill 的「通用手艺层」（编剧 / 表演 / 导演评估 / 摄影 / 运镜 / 平台语法）**不自己写**，一律收录行业里已验证的技能原文。
> 自己闭门造车会漏掉整层东西 —— 实测教训：EP1 格式全对、画面精美，用户一句「故事情节接不上」全盘打回。
>
> **收录原则**：**原样收录**，不改写、不精简。只加本文件说明来源与用途。
> 这样上游更新时可以**整体替换**；一旦改写就对不上了。

---

## 一、收录清单

| 目录 | 技能名 | 版本 | 下载量 | 许可证 | 在本 skill 里管什么 |
|---|---|---|---|---|---|
| `screenwriting-pro/` | 编剧技能（十年资深编剧方法论） | 2.4.0 | 885 | **MIT**（原文声明） | **编剧层**：主题/结构/情绪/戏剧性/人物引擎/对白行动/表演设计/剧本医生/coverage |
| `richaro-scriptwriter-0715/` | 0715 编剧（`260715-richaro-scriptwriter`） | — | 4815 | 未声明 | **编剧层补充**：故事引擎、制作稿写法、`check_script.py`。⚠️ 原设计是 **70–90 集长剧**，与本项目单集 90 秒–3 分钟**体量不符**，只取诊断与检查表，**不要套用它的分集卡台账与富文本标记**（ArcReel 会剥离 `【】` 排版符号） |
| `emotion-performance-director/` | 人物情绪表演导演 | 1.0.0 | 707 | 未声明 | **表演层**：减法式微表情、双轨表演、波浪式失守、语义节拍 |
| `director-screenwriter-master/` | 导演编剧大师 | 1.0.4 | 2432 | 未声明 | **评估层**：短剧全量评估体系 V12.3、硬闸门、合规分级、连载风险引擎、导演思维与风格 |
| `cinematic-camera-script/` | 电影感运镜脚本生成器 | 1.0.1 | 738 | 未声明 | **运镜/卡点层**：运镜库、构图、BGM 同步卡点、AI 提示词模板 |
| `ai-video-industrial-gen/` | AI电影级短视频总导演 | 4.0.5 | 9305 | 未声明 | **平台语法层**：各 AI 视频模型平台语法 + `video_audit.py` 可执行校验 |
| `top-photography-master/` | 全球顶级摄影大师 | — | 4034 | 未声明 | **摄影层**：布光、焦段、跨风格影像体系 |
| `ffmpeg-skill/` | ffmpeg-skill（kajisho5） | **2.8.6** | GitHub ★1948 | **MIT** | **成片质检 / 声音处理层**：42 个脚本，`check/probe/look/loudness/silence/fit/caption/export/render` 等。**本地运行、纯 Python 标准库、无 API Key、不上传素材** ← 见下节 |
| `sfx-downloader/` | 音效下载器 | 1.0.0 | 754 | 未声明 | **音效素材供给**：从 sounds-mp3 / poppop / mixkit 搜免费商用音效，返直链。⚠️ **只有 2KB / 1 个文件**，是一份**抓取配方**（选择器 + 直链规律），不是工具集 —— 但配方本身是对的、可执行，且**免费商用无需署名** |
| `ai-image-qc/` | AI生图质检诊断 | 1.3.0 | 89（★16） | 未声明 | **⭐ 图像参数质检**：`main.py` 纯参数计算（无 LLM），7+1 维（色温比/亮度/饱和度 OKLCH/对比度/天空·地面占比/地平线/视觉重心）+ 60-30-10 配色 + 102 场景标准比对 + **修复建议**。**唯一能自动抓「跨镜色温/亮度漂移」的工具** |
| ~~`seedance-video-director/`~~ | Seedance视频导演 | 1.0.3 | 170（★45） | 未声明 | ❌ **已删除**（2026-10-15）。独有部分已摘进 `references/shoot-baseline.md` §一；其余与 `v52/` 重复或与 ArcReel 冲突 —— 见下 §一-B |
| ~~`vvge-shotlist/`~~ | VV哥一站式分镜脚本 | 1.0.3 | 186（★27） | 未声明 | ❌ **已删除**（2026-10-15）。独有部分已摘进 `references/shoot-baseline.md` §二/§三/§四；爆点钩子等与 `v52/scene-rhythm.md` 重复 |
| `ancient-costume-guide/` | 古风人物角色图生成指南 | 1.0.0 | 128（★14） | 未声明 | **朝代考据**：唐/宋/明/清四朝服饰库 + 锁脸三要素 + 批量公式 + 红线。⚠️ **只有 2.9KB，薄但真**（非空壳，无付费话术） |
| `drama-skills/` | 短剧/漫剧创作 skill 合集（zenstory-ai） | commit `dafe80e` | GitHub | **MIT** | **连续性锁 + 参考板 + 入出点 + 交付校验**（2026-10-17 收）：只取 4 个 skill 的 14 个文件（assets / image-prompts / edit / write）。查重结论见 §一-C。**2026-10-22 再吸收 v0.9.2 三条规则（改写落地，未新增整文件）**：身份 vs 变体（`asset-card-style.md §六-C`）、H3 说话人绑定（`reference-video-mode.md §八-B.7`）、地点锚点方位（`shot-continuity.md §2.1`） |
| `toonflow/` | Toonflow-app 短剧/漫剧工具（HBAI-Ltd） | commit `d2e94ac` | GitHub ★17998 | **MIT** | **口型纪律 + 过肩镜细节**（2026-10-17 收）：只取 2 个提示词工艺文件（imagePromptCraft / videoPromptCraft）。查重结论见 §一-D |
| `shuohao-skills/` | AI 短剧 skill 合集（eternityspring） | commit `d28a9c5` | GitHub ★4680 | **Apache-2.0** | **站位层 + 镜头认领节拍 + 门失败统计**（2026-10-17 收）：只取 2 个 skill 的 5 个方法论文件（staging / storyboard）。查重结论见 §一-E |

> **2026-10-19 方法吸收（未落 vendor 目录）**：`jtydhr88/screenwriting-skills`（**MIT**，GitHub ★1708，commit `51115f1`）——
> **已 clone 到 `W:\学习\_research\screenwriting-skills` 并逐字读完** 5 个模块的 `SKILL.md` +
> 全部 `reference*.md`（story-structure / truby-anatomy / scene-craft / dialogue / series-engine-bible），
> **压缩成 90–180 秒短剧版**，落到 `references/story-engine.md` v2 与 `references/script-doctor.md`；
> **未复制其 40KB SKILL.md 原文**。第一轮按 README 摘要落地漏了设计原则/幽灵/中段五组件/力量平衡/陆军手法，
> 2026-10-19 全文通读后已补回（v3.6.34）。
> 同批参考（同样只取方法）：`Vi7QY/screenwriter-skill`（短剧铁律/审稿三步/六把刀）、
> `adoria111/emma-screenwriting-skills`（期待链/逐集钩子）、
> `zhlmi/screenplay-review-checklist`（对抗式审稿）、
> `nssy1125-lab/AI-dialogue-scene-script`（对白执行/失流/话轮）。

**来源 1（SkillHub）**：`https://lightmake.site`。下载时间 2026-10-15。
**下载方式**：`curl -L "https://lightmake.site/api/v1/download?slug=<slug>"`
**来源 2（GitHub）**：`ffmpeg-skill` 不在 SkillHub 上架，从上游直取。
**来源 3（虾评）**：`https://xiaping.coze.com`。下载时间 2026-10-15，5 个共花 8 虾米。
**下载方式**：`curl -H "Authorization: Bearer $XIAPING_KEY" ".../api/skills/<id>/download"` → 取 `download_url` 再下。
⚠️ **试用版免费、正式版 2 虾米/次；同一技能买过再下不重复扣。** 凭证与账号状态见 memory `reference_xiaping_api`。

---

## 一-B、⭐ 虾评五份的重合诊断（2026-10-15）

**背景**：用户要求「诊断下会不会跟之前的 skill 重合了」。逐节比对现有 8 个 vendor + `v52/` 导演决策层 + 自写 references 后，**结论是五份里只有两份值得整份收，两份只值得收其中几节，一份不收** —— 比我最初看市场描述时的判断要紧得多。

| 新技能 | 它的主张 | 现有覆盖 | 判定 |
|---|---|---|---|
| **AI短剧导演** | Phase0 需求澄清话术 | `director-screenwriter-master/topic-selection.md`（选题评估量表） | 部分重叠 |
| | Phase1 一致性锚点卡 + `ANCHOR_BIBLE.md` | **ArcReel 的等价物就是资产 `description`**（ⓠ + `arcreel-contract.md`） | ❌ 已被覆盖 |
| | Phase2 时间预算制（10/20/30/25/15 占比） | **`v52/scene-rhythm.md`**（双模板+六铁律+场型速查+机械自检）—— **v52 更工业** | ❌ 被覆盖 |
| | Phase3 `【字幕区域预留】画面底部20%留净` | `arcreel-contract.md §2.5` | ⚠️ **只有这一条是新的**，已摘进 `skill-bridge.md`，**不收整份** |
| | Phase4 后期校验（引导用户逐项打勾） | `qc.md` + `vendor/ffmpeg-skill` + `ai-image-qc` —— **我们的已自动化，它还是问卷** | ❌ 被覆盖且更弱 |
| **Seedance视频导演** | **空间锚点卡**（参照物坐标 + 人物物理绑定 + 确认清单） | `v52/continuity-chain.md §4` 空间方向锁 | ✅ **互补不重复** —— v52 是**规则层**（何时继承/何时断/180° 轴线），它是**产物模板层**（可确认的锚点卡）。**这是它唯一不可替代的部分** |
| | 视听母题轨 | **`v52/concept-design.md §②` 母题工程**：要求「建立→变奏→打破」，**第三次必须与第一次不同** | ❌ **被覆盖且 v52 更强**（它是静态清单，v52 是强制演变） |
| | 双轨节奏 A/B | `v52/scene-rhythm.md` | ❌ 被覆盖 |
| | 潜台词镜头化（铁律7） | `v52/emotion-action.md` + mckee-dialogue | 部分重叠 |
| | 九宫格「图1~图N 全局锁定」 | ArcReel 的 `@[名称]→图N` | ⚠️ **两套不同编号制，会撞** —— 见 `skill-bridge.md` 冲突表 |
| **VV哥一站式分镜脚本** | **色温情绪曲线**（钩子段 5000-5500K / 铺垫段 3500-3800K …） | `v52/visual-grammar.md §4.1` 只给**2-3 档轴**（暖=亲密/冷=疏离） | ✅ **粒度互补** —— 它把 K 值**绑到叙事段落位置**，v52 没有。**直接喂模板 B 的「具体色温」要求** |
| | **风格互斥负面提示词表** | ArcReel 的 `Avoid:` 行 | ✅ 独有 —— 按风格动态生成互斥负面词 |
| | **场景调度图**（俯视/轴测线框，锁人物站位与移动路径） | 与 Seedance 空间锚点卡同源不同形 | ✅ 保留（线框视觉版） |
| | 爆点公式 / 3 秒钩子 | **`v52/scene-rhythm.md` 六铁律#1「黄金三秒」+ 场型表「开场钩子」** | ❌ 被覆盖 |
| | 9 种视觉风格 | `v52/director-styles.md`（24 名导思维）+ `top-photography-master` | 不重叠但**定位含糊**（风格标签 ≠ 名导思维），保留 |
| **AI生图质检诊断** | OKLCH 7+1 维参数 / 102 场景标准 / 修复建议 | `ffmpeg-skill` 只管**视频/音频**，`qc.md` 只管流程 | ✅ **完全独有** —— 图像参数 QC 此前**零覆盖** |
| **古风人物角色图生成指南** | 四朝服饰库 + 锁脸三要素 | 无任何现有文件涉及**朝代考据** | ✅ **独有**（薄） |

### 由此得到的处置

| 技能 | 处置 | 结果 |
|---|---|---|
| `ai-image-qc` | **整份收** | ✅ 在 `vendor/ai-image-qc/`（无重复，是真工具） |
| `ancient-costume-guide` | **整份收** | ✅ 在 `vendor/ancient-costume-guide/`（无重复） |
| `seedance-video-director` | **只摘「空间锚点卡」→ 原文删除** | ❌ vendor 目录已删；摘录在 `references/shoot-baseline.md` §一 |
| `vvge-shotlist` | **只摘「色温曲线 / 互斥负面词 / 调度图」→ 原文删除** | ❌ vendor 目录已删；摘录在 `references/shoot-baseline.md` §二/§三/§四 |
| `AI短剧导演` | **不收** | ❌ 唯一新的一条（字幕底部 20% 净区）摘进 `skill-bridge.md`。**已买过，别再下** |

### ⛔ 为什么后两份是「删原文、留摘录」而不是「收全份、台账注明只用哪节」

最初我的处理是**收全份原文 + 台账写死「只有某几节可用」**（跟 `director-screenwriter-master` 的既有做法一致）。
2026-10-15 用户否掉了这个做法：**「重复的取舍掉吧」**。

**理由站得住**：
- 那两份原文里**重复部分占 85% 以上**（母题轨 / 双轨节奏 / 爆点钩子 / 九宫格编号制 / Seedance 专用语法）。留着就是**第二份真相**，将来版本一分叉没人知道该信哪份。
- 而 `director-screenwriter-master` 那种「收全份」是合理的（95KB 评估体系只有一小部分被用，但剩下的是**同体系内的完整上下文**，不是别处的重复）；这两份**不是**。
- 「留原文以便上游整体替换」这个理由在这里不成立：它们在**虾评**（付费、2 虾米/次、无 git 仓），本来就没法 `git pull` 整替。
- **代价**：重新取全文各需 2 虾米。skill_id 已记在 `shoot-baseline.md` 顶部，随时可重下。

> ⚠️ **两层教训**：
> 1. 我最初按**市场描述**判断这五个「都对症」，逐节比对后**三个是重复的** —— 描述里的「一致性锚点」「节奏设计」听着全新，一查 v52 早就有且更细。
> 2. **「收全份 + 台账注明」是我给自己找的折中，回避了"删"。** 对**真重复**的东西，正确动作是**摘出独有部分后删掉重复原文**，不是留着加注释。**注释挡不住第二份真相。**

### ⭐ `ffmpeg-skill/` 的收录方式（与其余几份不同）

| 项 | 值 |
|---|---|
| 上游 | `https://github.com/kajisho5/ffmpeg-skill` |
| 固定版本 | tag/提交 **`f62e7d0be9e1e442734034fca035852427401c4a`**（2026-10-12） |
| 许可证 | **MIT**（`LICENSE` 原文，Copyright (c) 2026 kajisho5） |
| 收录体积 | 2.4MB / 91 文件 |

**没有整仓收录，刻意丢掉了 23MB 的非功能性内容**（演示视频、README 配图、上游自用的测试与评测、CI 与编辑器配置）：

| 丢掉 | 体积 | 为什么 |
|---|---|---|
| `docs/demos/` | 11.8MB | 演示视频 |
| `assets/` | 3.1MB | README 配图 |
| `tests/` `evals/` | 2.7MB | 上游自用的质量夹具，与我们的用法无关 |
| `demos/` `.github/` `.claude/` `.claude-plugin/` | 0.4MB | 上游开发态配置（ArcReel 仓库 CLAUDE.md 明确说不继承） |

**保留了全部功能性内容**：`SKILL.md` + 45 个 `scripts/*.py` + `references/`(5 份) + `templates/`(10 个平台预设) + `mcp/` `bin/` `examples/` + 三份 `docs/*.md`。
**没有改写任何一个被收录的文件** —— 只是没把演示媒体搬过来。要整仓重取：

```bash
git clone --depth 1 https://github.com/kajisho5/ffmpeg-skill.git
cd ffmpeg-skill && git checkout f62e7d0
```

> 为什么要它：`qc.md` 原先的成片质检是**我手写的一堆零散 ffmpeg 片段**（`ffprobe` 查画幅、`volumedetect` 看音量），这正是「通用手艺层不该自己写」的典型。这份是行业里 ★1948、仍在更新的成熟解法，且**边界纪律极好** —— 原文自己写明「它执行剪辑、不决定剪辑」，把"什么算好"留给调用方。

---

## 一-C、⭐ drama-skills 十四份的重合诊断（2026-10-17）

**背景**：用户问「zenstory-ai/drama-skills 跟 nice-skill 逻辑是不是一样」→ 判定「骨架同构、血肉不同」→ 用户拍板「把这些都收入」。收之前逐文件比对现有 vendor + `v52/` + 自写 references，结论是**三块全收原文 + 落地到自写层**，不是摘录删除。

| 新内容 | 它的主张 | 现有覆盖 | 判定 |
|---|---|---|---|
| `continuity-lock.md` 连续性锁 | 「锁面 = 最小可辨识词组，逐字出现在提示词正文，机械校验器核对」 | `v52/continuity-chain.md`（规则层：何时继承/断/180°轴线）+ `skill-bridge.md` 模板 E（首帧衔接） | ✅ **互补**：v52/E 是「规则与字段」，它给的是「可机械校验的逐字锁 + 反作弊规则（粘词不算 / 负面词不算）」。**独有的是锁面在场校验机制** |
| `character-and-look.md` 身份 vs Look | 身份锚点（跨 Look 稳定）vs Look 可变状态分离；模板槽位不得覆盖身份锚点 | `visual-design.md`（style 字段、服化道光线跨镜连续）+ `shoot-baseline.md` | ✅ **互补**：我们管「ArcReel 资产 description 怎么写」，它给「身份/状态分离 + 排查模板残留（并排找逐字重复句）」的方法 |
| `location-plate.md` / `prop-plate.md` | Location vs View、身份 vs State、文字政策（readable/symbolic/blank/postproduction） | `visual-design.md` + ArcReel asset_sheets | ✅ **互补**：ArcReel 自己生成 asset 图，我们只写 description；它的「文字地图」「中性参照」「文字政策」是写 description 时可用的方法 |
| `cut-craft.md` / `still-cuts.md` 入出点 | 对白试剪起点、删短不补齐、L/J-cut、运镜写法 | `timeline-delivery.md`（转场/节奏/配乐 12 操作）+ `v52/cutting-grammar.md` | ✅ **互补**：我们管「设计落进 edit_timeline」，它给「入出点怎么定 + 静帧段 L/J-cut 语法」 |
| `delivery-verify.md` 交付校验 | 切点亮度差 >20、疑似坏帧、时长 vs 用户要求对账 | `qc.md`（四道闸）+ vendor `ffmpeg-skill`（可执行质检） | ✅ **互补**：qc 是流程闸门，ffmpeg-skill 是工具；它给「逐帧坏帧判据 + 时长对账口径」 |
| `edit-and-revision.md` 定点修改 | Target/Change/Preserve/Continuity impact 四问 | `edit_images`（ArcReel 工具，零覆盖） | ✅ **独有**：补 `edit_images` 的用法空白 |
| `duration_estimate.py` | 写剧本时估算每镜时长 | `duration-mapping.md`（ArcReel 4/6/8 档专属） | ⚠️ **部分重叠**：它是通用估算脚本，我们的是 ArcReel 档位映射。**收原文但落地时以 duration-mapping.md 为准** |

### ⛔ 关键：它的校验脚本不能直接用

drama-skills 的连续性锁靠 `creator_markdown_check.py` 校验**它自己的五份 Markdown**（视觉设定/剧本/分镜/图片提示词/视频提示词）。nice-skill 的产物是**生产稿 → compile_prompts.py → ArcReel `script_plan` 的 image_prompt/video_prompt**，两套产物结构不同。

**所以「锁面逐字在场」的校验要在 nice-skill 自己的产物层重新落地**（在 `compile_prompts.py` 编译后核对锁面是否出现在产出提示词里），**不能直接调它的脚本**。这是「换了下游，校验也要跟着换」的同一类问题（同 §三 screenwriting-pro 的格式冲突）。

### 落地位置

| 外来原文 | 落地到哪 |
|---|---|
| 连续性锁 + 参考板（assets/image-prompts 9 份） | `visual-design.md` 新节「连续性锁与参考板」 |
| 入出点（edit 的 cut-craft/still-cuts） | `timeline-delivery.md` 新节「入出点取舍」 |
| 交付校验（delivery-verify） | `qc.md` 新节「坏帧与时长对账」 |
| 定点修改（edit-and-revision） | `visual-design.md`（`edit_images` 用法） |
| duration_estimate.py | 原文收着；落地以 `duration-mapping.md` 为准 |

> 重新取全文：`git clone --depth 1 https://github.com/zenstory-ai/drama-skills.git && git checkout dafe80e`

---

## 一-D、⭐ Toonflow-app 的重合诊断（2026-10-17）—— 预判三缺口，逐节比对后只剩一真

**背景**：用户问「Toonflow-app 跟 nice-skill 逻辑是不是一样」→ 判定「它是 app + 内置 skill 体系，提示词工艺层可借鉴」→ 拉下 6 个 knowledge 文件，**初判有 3 条可借鉴**（空间位置 / 首帧凝固态 / 口型）→ 逐节比对 `skill-bridge.md` 后，**两条已被模板 E 覆盖**，只剩一条真缺口。

| 初判可借鉴 | Toonflow 的主张 | 现有覆盖 | 判定 |
|---|---|---|---|
| 空间位置 | 「双人对话不能只写"双人对话"让模型换位；过肩镜写明前景/焦点」 | `skill-bridge.md` 模板 E「空间基准法」：人物位置物理绑定参照物、多人以摄影机左/右为准锁座次 | ⚠️ **大部分已覆盖**；只补「过肩镜前景/焦点」一句 |
| 首帧凝固态 | 「连续动作取起始凝固态，不画结果态」 | `skill-bridge.md` 模板 E「首帧纪律」：image_prompt.scene 必须是动作「即将发生前」的状态（还带错→对例子） | ❌ **已被覆盖，且我们的更细** |
| 口型 | 「OS/内心独白/画外音时画面人物不张嘴」 | `skill-bridge.md` 无口型纪律；`sound-design.md` 管声音四轨但没写「旁白时画面不对口型」 | ✅ **真缺口，收** |

**另外比对后跳过**：`continuity.md`（622B，5 条）≈ `v52/continuity-chain` + 刚收的 drama-skills `continuity-lock`；`assetDesign.md` 的身份/状态分离 ≈ drama-skills `character-and-look`/`prop-and-state`；它的材质痕迹表（9 材质 × 3 状态）边际价值一般（`visual-taxonomy` 材质维度已覆盖大半）。

### ⛔ 同样的坑：模板语法不能照搬

Toonflow 是**节点/画布体系**（`{{ref N}}` 引用、Seedream/Seedance/Wan 模板），`imagePromptCraft`/`videoPromptCraft` 的模板**语法不能照搬**进 ArcReel（我们用 `@[名字]` 锚 + scene 散文）。**只取纪律，转写进 `skill-bridge.md`**。

### 落地位置

| 外来原文 | 落地到哪 |
|---|---|
| 口型纪律（videoPromptCraft） | `skill-bridge.md` 模板 C（台词纪律）加「口型」一条 |
| 过肩镜细节（imagePromptCraft） | `skill-bridge.md` 模板 E「空间基准法」补一句 |

> 重新取全文：`git clone --depth 1 https://github.com/HBAI-Ltd/Toonflow-app.git && git checkout d2e94ac`

---

## 一-E、⭐ shuohao-skills 的重合诊断（2026-10-17）—— 骨架同源、分工互补，收三条真缺口

**背景**：用户问「shuohao-skills 跟 nice-skill 逻辑是不是一样」→ 判定「骨架同源（都是 agent 短剧管线）、分工互补（它管前端策划到分镜，我们管后端生产到成片）」→ 逐节比对后收三条真缺口。

| 独有东西 | 它的主张 | 现有覆盖 | 判定 |
|---|---|---|---|
| **站位层**（novel-staging） | 分镜前每场先排「开场站位」：认图（场景图认能站能坐的东西、推俯视平面）→ 谁在哪件东西哪侧、坐/站、朝向、群演 → 8 道机械门 → 程序写开场走位句分镜照抄 | 模板 E「空间基准法」只是「写 exec 时人物绑参照物」的**文字纪律**，**没有独立站位阶段、没有俯视平面、没有机械校验** | ✅ **真缺口，收** |
| **镜头认领节拍**（novel-storyboard） | 每个镜头声明覆盖剧本哪几个**连续节拍**、不跨场 → 分镜与剧本可机械对账（每拍恰好认领一次、顺序不乱，剧本改了重跑当场点名失效镜头） | v52 铁律三「全覆盖不截断」是**文字纪律**，没落成「逐节拍机械对账」 | ✅ **真缺口，收** |
| **门失败累积统计** | `.gates.jsonl` 每次记录校验结果，`stats` 回答「哪道门最常响（规则该改）/ 哪道门从没响过（可能是死门）」 | 我们的 check 是「跑一次看结果」，没有累积统计 | ✅ **真缺口，收** |

**9 条站位纪律里最狠的一条**：后来才进来的人开场不在；剧本没写有别人就一个群演都别加——视频模型会把多出来的空座位画成一个个有脸的人。

### ⛔ 同样的坑：JSON/Node 体系不能照搬

shuohao 是 **JSON 产物 + Node 脚本**（staging.json / storyboard.json / .mjs + 可拖拽 HTML 报告），我们是 **md 生产稿 + Python compile**。它的校验门是 `.mjs` 脚本、产物是 JSON schema，**代码和 schema 不能搬**；只取「概念 + 纪律」，转写成我们生产稿 exec 层的字段。

### 落地位置

| 外来原文 | 落地到哪 |
|---|---|
| 站位 9 条纪律 + 认图/俯视概念（staging-pass / read-pass） | `skill-bridge.md` 新增「模板 H · 开场站位」 |
| 镜头认领节拍（storyboard 的 covers 全覆盖对账） | `compile_prompts.py` / 编译层加「SEG 全覆盖对账」机械校验 |
| 门失败累积统计（.gates.jsonl + stats） | check 脚本加轻量门失败记录 + stats 汇总 |

> 重新取全文：`git clone --depth 1 https://github.com/eternityspring/shuohao-skills.git && git checkout d28a9c5`

---

## 一-F、tygg-ai-film-studio v3.2.7（2026-10-31 方法吸收，未落 vendor 目录）

**来源**：用户本地 skill 本机 `tygg-ai-film-studio v3.2.7` 目录（47 个文件：SKILL.md + 38 篇 references + 3 schema + 1 agent yaml + 9 脚本）。**未声明许可证**。

**处理方式**：**逐节比对后只吸方法，不整份收录**。tygg 是完整的另一条生产链（Blender 结构预演 + Seedance 提示词交付），与 ArcReel 直出链不是上下游；整份收会带进 Blender 代理/IK/MCP/性能预算/SceneSpec 等对 ArcReel 完全无关的内容，以及与其 layout 冲突的资产图版式。

**吸收清单（7 条 + 2 句，全部转写进自写层）**：

| tygg 原文 | 落点 | 判定依据 |
|---|---|---|
| `interactive-development.md` 三组访谈 | 新建 `references/creative-interview.md` | nice-skill 原先只有项目决策，没有系统化创作访谈 |
| `production-approval-gates.md` / `user-review-and-prompt-handoff.md` 用户确认门 | 新建 `references/user-approval-gates.md` | 原先只有 `audit_*` 机器闸门，没有「用户看过并认可」的记录层 |
| `directing-story-and-editing.md` §2 视点与揭示次序 | `references/script-doctor.md` §三-B | v52 有题材偏好，但没有「选错了会怎么死」的诊断表 |
| `project-documentation.md` §场次节奏合同 | `references/rhythm-plan.md` §四-B（`pacing_profile` 可选字段） | 定量配方管数量，缺场次级定性合同 |
| `ai-video-and-asset-prompts.md` §大体时间与自然表演 | `references/director-screenwriting-playbook.md` §2.2 上限 | 三拍骨架保留，补「段内不逐秒」；与 `prompt-writing-patterns §8.3` 的段落级时间码不冲突 |
| `directing-story-and-editing.md` §指定风格参照 | `references/director-screenwriting-playbook.md` §2.9 | v52 有导演库，没有「指定具体作品要先研究」的流程 |
| `ai-video-and-asset-prompts.md` 倾听反应时机 | `references/skill-bridge.md` 模板 A | v52 `emotion-action.md` §四只写「反应落在听者脸上」，没写触发时机 |
| `interaction-choreography.md` 多人受击不同步 | `references/skill-bridge.md` 模板 C | v52 `continuity-chain.md` §3 只写「人不能凭空消失」，没写「旁人不因同一攻击同步倒下」 |

**明确未接（31 篇）**——38 篇 references 全部逐篇判过，以下按类别清点：

| 类别 | 篇数 | 文件 | 理由 |
|---|---:|---|---|
| Blender/预演专属 | 13 | `previs-visual-contract` / `character-proxy-standard` / `contact-hand-ik` / `scene-blockout-and-camera-motion` / `blocking-and-camera-paths` / `camera-and-action` / `animation-and-performance` / `blender-mcp-setup` / `blender-mcp-execution` / `hyper3d-scene-assets` / `performance-budget` / `fast-validation` / `commercial-architecture-blockout` | ArcReel 链无 Blender 环节 |
| SceneSpec / 资产流程 / 模板 | 13 | `scene-contract` / `offline-handoff-check` / `asset-manifest.schema` / `hardware-profile.schema` / `minimal-scene-spec` / `scene-contract.schema` / `reference-image-driven-assets` / `character-image-assets` / `asset-library` / `production-document-templates` / `revision-and-handoff` / `reference-video-delivery` / `reference-prompt-template` | 与 ArcReel 项目结构 / 资产模型 / 提示词体系冲突或重复 |
| 研究 / 场景设计 | 4 | `research-sources` / `research-evidence-and-reality` / `reality-to-design-quality` / `scene-semantic-detail-library` | v52 / `case-intake` / `visual-taxonomy` 已覆盖 |
| 示例 | 1 | `director-plan-example` | 虚构示例，无可复用规则 |

**另有 3 条冲突项**（不在 38 篇内，来自 SKILL.md 与 agent yaml）：人物设定板「左1/3 + 右2/3」（与 ArcReel 3×3 九宫格冲突）、字符画标识、禁系统选择框 / Fast/Standard/Release 三档验证。

**复核方式**：若上游更新，只需重读 `SKILL.md` + 上表"吸收清单"里的 7 篇原文（`interactive-development` / `project-documentation` / `production-approval-gates` / `user-review-and-prompt-handoff` / `directing-story-and-editing` / `ai-video-and-asset-prompts` / `interaction-choreography`）；其余 31 篇已判定无需再读。

---

## 二、排除的候选（记录理由，避免重复踩）

| 技能 | 下载量 | 为什么不要 |
|---|---|---|
| `post-production`（剪辑后期指南） | 2996 | **免费体验版**，SKILL.md 只有能力介绍与触发词，**零方法论、零模板**，正文直说「无法仅凭本体验版直接产出完整成品」 |
| `screenwriting-lite` | — | `screenwriting-pro` 的免费精简版，已有完整版 |
| `audio-design`（配音音效设计） | 1922 | **同类空壳**：2 文件 2.3KB，正文自述「本页面为免费体验版…不包含完整方法论、操作步骤、模板库」，付费版 **1.2 元/次**。⚠️ 它的 description 写得极对口（角色声音档案/BGM情绪匹配/音效时机表），**只看描述会误收** |
| `short-drama-score-pack`（短剧配乐·情绪床） | 1943 | 内容是真的，但**本质是付费音乐 MCP 的客户端**（`beatra.music.generate` + `model: suno-5.5`，带 `authorize.py`/计费/卸载脚本）→ 每次出曲都计费。**不是免费本地路** |
| `dewan-video-qc`（短视频质检） | 229 | SKILL.md 含金量高（中文平台规格表 + PASS/WARN/FAIL 样例 + 每行附修复命令），**但包体是半个壳** —— 声明的 `scripts/ffrun.py` 与 `vendor/ffmpeg_skill/` **一个文件都没给**。它的正文自己写明底层来自开源 `ffmpeg-skill` → **改为收录上游本体**（见上表）。仅保留它的「中文平台规格表」作参考 |
| `storyboard-9grid`（Storyboard 9Grid） | 812 | **不对口**。ArcReel 的 `generate_grid` 是「多分镜合成一张联合图 + `split_grids` 切回」的**省钱层**，不是「一个分镜展开九拍」的**叙事层** —— 同名不同物。它的九拍结构另有价值（可作 `instructions` 模板 E 的素材），但不值得整份收录 |
| `script-to-storyboard` / `Storyboard Master` 等一批「剧本→分镜表」 | 8006 等 | 与已有 `v52/` 导演决策层 + vendor 编剧层**高度重复**，收录只会制造第二份真相 |
| 虾评「AI短剧导演 · 稳定生成3分钟叙事视频」（★375） | 2728 | **已下载验真后不收** —— 逐节比对发现 Phase0/1/2/4 分别被 `topic-selection.md` / ArcReel 资产 description / `v52/scene-rhythm.md` / 我们的 `qc.md`+`ffmpeg-skill` 覆盖。唯一新的是「字幕底部留 20% 净区」，已摘进 `skill-bridge.md`。**别再买（钱已花过）** |
| 虾评「Seedance视频导演」（★45） | 170 | ✅ **已收**（见上表）—— 只取「空间锚点卡」 |
| 虾评「AI生图质检诊断」（★16） | 89 | ✅ **已收** —— 完全独有 |
| 虾评「古风人物角色图生成指南」（★14） | 128 | ✅ **已收**（薄但真） |
| 虾评「VV哥一站式分镜脚本」（★27） | 186 | ✅ **已收** —— 只取三节 |

> **虾评的通路**：`https://xiaping.coze.com/api/skills/<id>/download` 必须带 `Authorization: Bearer sk_xxx`（未带一律 403）。
> **凭证已存** memory `reference_xiaping_api`，含**已购买清单**（避免重复扣币）与余额。

---

## 三、收录了但没有全部用上的部分

原样收录意味着会带进一些**与本项目无关**的内容。用的时候注意：

### ⛔ 最要紧的一条：`screenwriting-pro` 的**正文格式与 ArcReel 契约硬冲突**

`screenwriting-pro/references/format-series.md`（剧集正文固定输出格式）与 ArcReel 契约冲突 **6 处**，其中 5 处是硬冲突：

| vendor `format-series.md` | ArcReel 契约 | 后果 |
|---|---|---|
| `第X集《标题》` | 无书名号 | 小 |
| `本集人物：` / `本集时长：` 元信息行 | **不能有** | ❌ 被当正文 → 生成多余分镜 |
| `【集号-场号 场标｜地点｜时间｜人物】` | `第N场 <地点>·<时间>` | ❌ `【】` 被整段剥离 |
| `▲ 动作/表演指示` | **不能有** `▲` | ❌ 排版符号被剥离 |
| `角色名：台词`（同一行） | **说话人独占一行**，台词在下一行 | ❌ 解析不出台词 |
| `【本集完】` | 不能有 | ❌ |

**结论：这一份的正文格式一个字都不要用。** 取它的**结构方法**（三幕 / 分集大纲 / 场景价值转折卡 / 对白行动设计 / 剧本医生），正文格式的**唯一权威是 `references/arcreel-contract.md`**。
同类的还有 `richaro-scriptwriter-0715` 的 `【特写】【运镜】` 富文本标记 —— 同样不要用。

> 这不是 vendor 的错，是 **ArcReel 的提取口径会把一切排版符号剥掉**，标记本身于是变成正文。属于「换了个下游，格式规范就得换」的典型。

### 其余注意

- `screenwriting-pro` 支持长片 / 整季，本项目只做**单集 90 秒–3 分钟**。走 `references/format-routing.md` 判断体量时会落到短片 / 剧集分支。
- `screenwriting-pro` 的 `coverage-pitch.md`（对外提案、卖点包装）本项目用不上。
- `screenwriting-pro` 的 `eval-checklist.md` 是**评估「skill 有没有被正确调用」的评分表**，不是剧本内容标准 —— 别拿它当质检清单用（内容质检走 `director-screenwriter-master` 的评估体系 + `qc.md`）。
- `director-screenwriter-master` 的 `ip-submission.md`（红果 IP 入库投稿材料）本项目用不上。
- `director-screenwriter-master` 的 `eval-system.md` 是 **95KB 的完整评估体系**，包含多平台 Profile、受众分流 Router。本项目只需要其中的**硬闸门 + 合规分级 + 连载风险**部分，**不要整份套用**。
- `ai-video-industrial-gen` 是**商业广告 / 带货 / TVC** 导向，与本项目的**剧情短剧**不是一回事。**只取 `platform-syntax.md`（模型语法）和 `video_audit.py`（校验脚本）**，不要用它的模板体系。
- `top-photography-master` / `cinematic-camera-script` 是**实拍**导向（真实摄影机、真实布光）。用于 AI 生成时**只取语言与概念**（光向、焦段、影调、运镜名），不要照搬实拍执行细节。

---

## 四、与自写文件的分工

**收录外来 → 通用手艺层。自写 → ArcReel 专属层。**

| 层 | 来源 | 理由 |
|---|---|---|
| 编剧 / 表演 / 评估 / 摄影 / 运镜 / 平台语法 | **vendor（外来）** | 通用手艺，行业已有成熟体系，自己写只会更差 |
| `arcreel-contract.md` | 自写 | ArcReel 源码专属，外部没有 |
| `duration-mapping.md` | 自写 | ArcReel 模型档位专属 |
| `timeline-delivery.md` + `scripts/apply_timeline.py` | 自写 | ArcReel `edit_timeline` 专属 |
| `sound-design.md` | 自写 | ArcReel 声音字段专属 |
| `visual-design.md` | 自写 | **ArcReel 落地补充**（`style` 字段注入等），摄影/运镜方法论在 vendor |
| `qc.md` | 自写 | **ArcReel 落地补充**（四道闸 + 止损点纪律），**成片质检与声音处理的可执行部分一律调 vendor `ffmpeg-skill`**，评估方法论在 vendor `director-screenwriter-master` |

> **2026-10-15 修订**：`qc.md` 里原先那些**手写的 ffmpeg 片段**（`ffprobe` 查画幅、`volumedetect` 看音量、`ffmpeg tile` 拼 contact sheet）**已全部换成调 vendor `ffmpeg-skill`**。
> 这正是「通用手艺层不自己写」该有的样子 —— 我写的那些是**零散的、没测过的、不成体系的**；vendor 那份是 42 个带 `--json`/`--dry-run`/`check --platform` 的成熟脚本。
