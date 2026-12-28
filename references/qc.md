# 质检层

> 管**交付前拦住问题**。此前完全没有：出片后才靠肉眼看，发现问题已经烧掉几小时。

**分工（严格遵守）**：

| 部分 | 来源 |
|---|---|
| **怎么量**（探测/拼图/体检/响度/转录） | **vendor `ffmpeg-skill`**（MIT，★1948）—— 通用手艺，不自己写 |
| **什么算过**（硬闸门/合规分级/连载风险） | **vendor `director-screenwriter-master`** 的 `eval-system.md` |
| **在 ArcReel 的哪一步拦**（止损点顺序） | 本文件自写 —— ArcReel 专属 |

> ⛔ **不要再手写 ffmpeg 命令片段。** 本文件 2026-10-15 之前的版本里那些零散片段（`ffprobe` 查画幅 / `volumedetect` 看音量 / `ffmpeg tile` 拼图）**已全部换成调 vendor**。
> 那些是我拼的、没测过、不成体系；vendor 那份是 42 个带 `--json`/`--dry-run`/`--platform` 的成熟脚本。

---

## 一、交付前的四道闸（按顺序）

```
① 剧本质检（投递前）   →  ② 分镜/资产质检（生成后）  →  ③ 成片质检（渲染后）  →  ④ 合规质检（发布前）
```

---

## 二、① 剧本质检（已有，见 SKILL.md ③ 自检）

脚本 `check_contract.py` 查格式：markdown / 钩子行 / 说话人格式 / 引号 / 空泛词 / 搬运 / speaker 白名单。
人工查：场次与台词条数、**故事完整性（②-B 闸门）**。

---

## 三、② 分镜/资产质检（**新增**）

生成完分镜图/资产图后，**在花时间出视频之前**先过。

> **可执行部分不自写** —— 拼图、探测、体检一律调 vendor **`ffmpeg-skill`**（MIT，★1948，本地、无 API Key）。
> 下文 `<FF>` = `references/vendor/ffmpeg-skill/scripts`。

### 跨镜一致性（AI 视频最大的坑）

| 检查 | 怎么看 |
|---|---|
| **脸** | 同一角色在不同分镜里是不是同一个人？（换脸是最常见的崩） |
| **服装** | 同一场戏里衣服变了吗？跨场次换装有理由吗？ |
| **发型/配饰** | 项链、手表、眼镜有没有时有时无？ |
| **光线方向** | 同一场景不同分镜，主光是不是从同一侧来？ |
| **色温** | 同一个场景的色温一致吗？ |
| **道具状态** | 关键道具在应该出现的地方吗？状态对吗？（U盘在兜里还是手里） |

**做法**：把**同一场戏**的分镜图拼成一张 contact sheet（一屏看全）——逐张看会漏，摆在一起差异立刻显形。

⛔ **不要用 `grid.py` 拼静态 PNG** —— 它按输入数必须**正好等于 `cols×rows`**，且静态图时长为 0
会触发 `trim=duration=0.000` → `output verification failed: not written`（**踩坑 #25，实测复现过**）。
`--pad` 也救不了。

**直接用 ffmpeg 拼**（`xstack`，输出用 `-frames:v 1`；竖版分镜图要给 `--cell-height` 同等的显式宽高）：

```bash
# 16 张分镜图拼 4×4（竖版 9:16，格子也用竖版）
python - <<'PY'
import subprocess
ids = ['%02d' % i for i in range(1, 17)]
files = ['storyboards/scene_E1S%s.png' % i for i in ids]
W, H, COLS, ROWS = 270, 480, 4, 4
cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y']
for f in files: cmd += ['-i', f]
parts = ["[%d:v]scale=%d:%d:force_original_aspect_ratio=decrease,"
         "pad=%d:%d:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1[v%d]" % (i, W, H, W, H, i)
         for i in range(len(files))]
layout = '|'.join('%d_%d' % (c*W, r*H) for r in range(ROWS) for c in range(COLS))
parts.append(''.join('[v%d]' % i for i in range(len(files))) +
             'xstack=inputs=%d:layout=%s:fill=black[out]' % (len(files), layout))
cmd += ['-filter_complex', ';'.join(parts), '-map', '[out]', '-frames:v', '1', '_qc_sheet.png']
subprocess.run(cmd, check=True)
PY
```

（少拼几张就改 `ids`；**输入张数必须正好 = COLS×ROWS**，不够就补占位图。）

**然后必须真的看那张 PNG**（Read 工具）—— `ffmpeg-skill` 的规矩：**探测看不出"字幕压在脸上"**，没看图不许说看过了。

### 量化质检：跨镜参数漂移（**肉眼看不出，必须算**）

人眼对"这张和那张色温差多少"几乎无感，但**拼在一起就刺眼**。用 vendor **`ai-image-qc`** 把每张分镜图的参数算出来对比：

```bash
# <QC> = references/vendor/ai-image-qc
python3 <QC>/main.py storyboards/ --batch --style realistic --json
```

每张输出 **7+1 维**：色温比 / 亮度 / 饱和度(OKLCH) / 对比度 / 天空·地面占比 / 地平线 / 视觉重心 + 60-30-10 配色符合度，并对 102 种场景标准给 ✅/⚠️/❌ + **修复建议（提示词加什么、删什么）**。

**实测（「断供」9 张分镜图）**：

| 图 | 色温比 | 亮度 | 对比度 | 饱和度 |
|---|---|---|---|---|
| 1 | 0.944 | 67.3 | 0.972 | 23.9 |
| 2 | 0.975 | 53.3 | 0.995 | 21.1 |
| 3 | **0.073** | 67.2 | 0.992 | 16.6 |
| 4 | **0.101** | 67.5 | 0.994 | 11.0 |
| … | … | … | … | … |
| 8 | **0.004** | **8.8** | 0.994 | 11.7 |

**同一集内色温比从 0.004 跨到 0.975、亮度从 7.6 跨到 121.0。** 其中跨场次的差异是设计使然（老张家暖 / 楼道冷），但**同场次内相邻分镜**的漂移就是缺陷 —— 拿这张表逐个对，不用再看图猜。

⚠️ **它默认用 3D 动画标准**（来自 Pixar/DreamWorks 帧分析）。我们做真人剧时：`--style realistic`，但**需要先有写实标准文件**，否则自动回退动画标准（会输出 `fallback_reason`）。自己造标准：
```bash
python3 <QC>/scripts/generate_realistic_from_local.py --images-dir <有版权的写实照片目录> --references-dir <QC>/references
```
或者：**只取参数绝对值做「同场次内横比」**，不理会它的 ✅/❌ 判定 —— 标准是别人的，**自己内部的相对差异才是你要的**。

### 技术质检

```bash
python3 <FF>/probe.py storyboards/scene_E1S01.png --json   # 尺寸/格式，别凭文件名猜
```

- 画幅对不对？（**别用图像库读 mp4**，用 `probe.py`）
- 分镜图有没有畸形手/多指/乱码文字？（**这一项参数算不出，仍要看图**）
- 屏幕文字类镜头——**默认不可信**，实际看是不是渲成了别的东西

---

## 四、③ 成片质检（**新增**）

### 一条命令体检（首选）

```bash
python3 <FF>/check.py 成片.mp4 --platform tiktok
```

逐项出 **PASS / WARN / FAIL**，**每行 FAIL/WARN 都附可直接执行的修复命令**。实测我们自己的成片：

```
usb-secret/.../final_cut.with_narration.burned_subtitles.mp4 — tiktok
  PASS duration      117.03s  (expected <= 600s)
  PASS aspect        9:16     (expected 9:16/1:1)
  PASS resolution    1080x1920 (expected short side >= 1080)
  PASS fps           30       (expected <= 60)
  PASS video codec   h264     (expected h264/hevc)
  PASS audio         aac 2ch 48000Hz  (expected present)
  PASS loudness      -13.0 LUFS (expected -14 ± 2 LUFS)
  FAIL true peak     -0.9 dBTP  (expected <= -1 dBTP)  [judgement]  -> loudness.py --tp -1
  13 checks, 1 failed, 1 warnings
```

> ⚠️ **这次实测直接查出一处真实缺陷**：真峰值 **−0.9 dBTP 超了 −1 上限** → 平台侧会削波。此前从未发现。

⚠️ **中文平台没有内置预设** —— 上游只有 `youtube/shorts/reels/tiktok/x/...`。所以：

| 要投 | 用哪个 |
|---|---|
| 抖音 | `--platform tiktok`（结构等价：9:16 / 短边≥1080 / ≤600s） |
| 视频号 / 小红书 | `--platform custom --aspect 9:16 --lufs -14 --tp -1 --max-duration 300`（小红书画幅可 3:4） |
| 要真加预设 | 改 `scripts/_platforms.py` 的 `PLATFORMS` 表 —— ⚠️ **那是改写 vendor，别做**；宁可走 `custom` |

### 逐帧坏帧与切点检测（2026-10-17 收 drama-skills `delivery-verify.md`）

> 原文在 `vendor/drama-skills/skills/short-drama-edit/references/delivery-verify.md`。`check.py` 查的是**格式行**，这两项查的是**画面内容**——只靠格式体检抓不到。

| 判据 | 定义 |
|---|---|
| **切点亮度差 >20** | 每个切点前后两帧的平均亮度差（0–255），>20 列进「逐帧查看」 |
| **疑似坏帧** | 与前后两帧都明显不同、而前后两帧彼此相近的单帧（常见解码错位、字幕入场一两帧故障） |

**口径**：按当前剪辑单读出每个切点时间戳 → 抽切点前后各一帧比亮度 → >20 的列出来逐帧看。两项都**只指出该看哪里，不阻断交付**；发现有意黑场 / 静默 / 光态变化时按创作意图判断，不因数值异常直接判错。

**执行**：`python scripts/check_badframes.py <成片.mp4> --cuts 3.5,8.2,20.0`（切点时间戳从 `read_timeline` 的 clips 边界算出；2026-10-17 已用 smoke-test 成片实测通过）

### 时长对账：区分「参考」与「硬限制」

| 目标时长的性质 | 处理 |
|---|---|
| 创作参考 | 报实际时长与差异即可 |
| 用户明确的交付限制 | 继续调，或指出缺哪些素材才能满足——**不能自行降为参考值** |

（和下方「还需人工判断的」第一条「时长」是同一件事，这里补上「参考 vs 硬限制」的区分口径。）

### 还需人工判断的（工具给不了）

`check.py` 只报**格式行**是安全的、**判断行**（时长/画幅/fps/响度）改了会动内容。以下是判断项：

- [ ] **时长**：与 `episode_target_duration` 差多少？超了/短了要不要调？（`cut` 会丢素材）
- [ ] **画面字幕零容忍（v3.6.79）**：任何烧入对白/字幕 = FAIL。先跑 `audit_video_subtitles.py --project <项目> --scan-fps 2`；有检出必须改生成写法/重生成，**不许用事后擦除替代**，且必须保留原生对白音轨。
- [ ] **原生对白保留（v3.6.80）**：reference_video 跑 `audit_reference_dialogue.py --project <项目>`；无音轨或 Whisper 对 `dialogue[]` 召回 <50% = FAIL。这条专门防“没字幕但也没说话声”。
- [ ] **开头参考图闪帧（v3.6.82）**：reference_video 跑 `audit_reference_opening.py --project <项目>`；开头 1 秒近白像素峰值 ≥45% = FAIL。H3 偶尔把角色九宫格/资产 sheet 当视频开头，必须重生成，不许当正常片交付。
- [ ] **画面人数 = 出场角色数（v3.6.97）**：跑 `audit_character_count.py --project <项目>`；任意帧人脸数 > 出场角色数 = FAIL（同一角色被复制成两个人）。⚠️ 侧脸/背身会漏检，**必须同时看该 unit 的联络表人工数一遍**；改提示词后尤其要查，别只验声音。
- [ ] **镜头节奏 / 不一镜到底（v3.6.95）**：跑 `audit_shot_rhythm.py --project <项目> --preset fast`；unit 超 5s、单镜超 4.5s、没有反应/插入镜 = FAIL。成片任意连续 10 秒至少要有一次切镜。
- [ ] **台词**：抽 1-2 条 **Whisper 转录**，验证逐字吻合（实测有效）
- [ ] **静音看一遍**：只看画面能看懂吗？（故事完整性最终验证）
- [ ] **连续性**：相邻镜头的动作/光线接得上吗？

```bash
# 看画面（含平台 UI 遮挡区着色）
python3 <FF>/look.py 成片.mp4 --safe tiktok
# 转录核对台词
ffmpeg -i 成片.mp4 -vn -ac 1 -ar 16000 a.wav && whisper a.wav --model small --language Chinese
```

### 交付验收报告（v3.6.84）

脚本 PASS + 上面的人工项都过了，**还不算验收完成**。收工时按 `SKILL.md` ⑧ 的格式交一段带观察证据的报告：

```
## 验收：<一集 / 一镜>
Verdict: PASS | FAIL | BLOCKED | SKIP
Claim: 这一版本该做到什么
Steps:
  ✅/❌/⚠️ 实际做了什么 → 看到了什么（抽帧 / 听音频 / 看时间线）
  🔍 至少一条主动复检（非 happy path）
Findings: 我注意到、但没人提的事
```

- 至少一条 🔍：抽一个非关键镜、看首尾帧、听静音版、1.0x 连续播放，而不是只截一张图。
- **不许部分通过**：N 镜过了 N-1 镜 = FAIL，除非缺的那镜有明确 `waived` 记录。
- 拿不准就 FAIL，附原始证据；`SKIP` 只用于确实没有可观察表面，并写一句原因。

---

## 五、④ 合规质检（**新增，短剧必须**）

**为什么要有**：短剧有内容红线，**踩了可能整片下架、白做几小时**。0715 编剧把"平台风险"列进了开写前诊断，我们之前完全没吸收。

**开写前就要过一遍，不是发布前**：

| 红线 | 说明 |
|---|---|
| **违法内容** | 犯罪手法详写、赌博/毒品教程、规避监管的具体操作 |
| **暴力尺度** | 血腥、虐待、自杀细节 |
| **擦边** | 只写明确成年角色；用氛围/距离/呼吸/眼神呈现，不写露骨内容 |
| **价值观** | 拜金、炫富、以恶制恶无代价、"靠违法致富"的美化 |
| **真实指向** | 影射真实公司/人物、用真实商标 logo |
| **未成年人** | 涉及未成年人的一切敏感情节 |
| **脏话** | 可用但需标注消音处理 |

⚠️ **本集实测就有一处**：剧情核心是"失业青年用窃取的商业机密赚一个亿"——**"用非法获取的信息获利且被美化"本身就是价值观风险**。正确的处理是**在剧情里给出代价**（越赚越危险、有人盯上他），而不是只有爽点。

> 这正是 0715 的"爽点之后必须产生新代价"——**既是戏剧要求，也是合规要求**。

---

## 六、成片级审片 + 声音时间轴（v3.6.40 新增，硬闸门）

> 前面查的是「每一镜对不对」；这两闸查的是「合起来看不看得懂、听不听得清」。

### 6.1 成片级审片 `scripts/audit_episode_cut.py`

```bash
python scripts/audit_episode_cut.py \
  --script-plan build/script_plan.json \
  --story build/story_package.json \
  --ledger build/shot_ledger_story.json \
  [--cut-map build/cut_map.json] [--video 成片.mp4]
```

| 查什么 | 判据 | 不过怎么办 |
|---|---|---|
| 镜头顺序/完整性 | 每镜恰好一次，cut 总长 = 账本 ±2s | 回剪辑单补/删 |
| 首 3 秒 | 开场镜必须有信息点或台词；开场镜 >12s 给 WARN | 换开场镜 |
| 信息节奏 | 任意两处新信息间隔 >15s → WARN，>30s → FAIL | 补信息点或拆镜 |
| 台词容量 | 每镜台词估算 > 镜头时长 → FAIL；>90% → WARN | 加时长或删句 |
| 场次切换 | 换了场景却没标 `segment_break` → WARN | 补标记 |
| 结尾钩子 | 故事包 hook 四字段齐全；最后一镜落在最后节拍 | 重写结尾 |

`cut_map` 格式：`{"shots":[{"shot_id":"E1S01","start":0,"end":9}]}`；不给时按 script_plan 推算。剪辑后**必须给**，并用 `--video` 对成片实测时长。

### 6.2 声音时间轴 `scripts/audit_audio_timing.py`

```bash
python scripts/audit_audio_timing.py \
  --script-plan build/script_plan.json \
  --ledger build/shot_ledger_story.json \
  [--tts-dir <WORK_ROOT>/_voiceout] [--bgm bgm.mp3] \
  [--project-json project.json]
```

| 查什么 | 判据 | 不过怎么办 |
|---|---|---|
| 台词装不装得下 | 估算 > 镜头时长 → FAIL；>90% → WARN | 拆镜/加时长/删句 |
| 实际 TTS | wav 时长 > 镜头 → FAIL；缺文件 → FAIL | 重配 TTS 或补文件 |
| 跨镜断句 | 同一说话人一句话被拆两镜、前句无收尾标点 → WARN | 合并台词或补标点 |
| BGM 覆盖 | BGM 短于全片 → FAIL | 换长曲/循环/补段 |
| 长静默 | 连续 ≥20s 无台词也无信息点 → WARN | 补旁白或删段 |
| 音色绑定 | 说话人不在 `character_voice_binding` → WARN | 登记音色 |

**两个闸的定位**：`audit_episode_cut` 在**剪辑前后都能跑**（先跑计划版，成片后再带 `--video` 复跑）；`audit_audio_timing` 在 **TTS 生成后、渲染前**跑。两闸都是 **FAIL 不许交付**。

---

## 六-B、质检的「止损点」纪律

**每一道闸都是"继续花钱"之前的一站。** 顺序不能颠倒：

- 剧本没过 → **别投递**（省一次全流程）
- 分镜/资产没过 → **别出视频**（省 12 分钟/条）
- 成片没过 → **别交付**
- 合规没过 → **别开写**（省全部）

**实测教训**：这一集是**全部生成完、渲染成片后**才被用户看出"故事接不上"——所有闸门都在事后。

---

## 七、P1：表演节拍 / 视觉多样性 / 角色一致性（v3.6.41 新增）

### 7.1 表演节拍 `audit_performance_beats.py`

```bash
python scripts/audit_performance_beats.py --production ep1-导演生产稿.md
```

| 查什么 | 判据 | 不过怎么办 |
|---|---|---|
| 覆盖 | 第一拍从 0 开始，最后一拍结束于镜头时长 | 补首尾拍 |
| 空档/重叠 | 相邻拍间隔 >0.25s / 重叠 >0.05s → FAIL | 重排时间 |
| 数量 | ≥5s 至少 2 拍，≥10s 至少 3 拍 | 拆动作拍 |
| 可见性 | 每拍必须有物理动作（手/眼/呼吸/道具/空间） | 把情绪词改成动作 |
| 单拍长度 | >5s WARN，>7s FAIL | 拆拍 |
| 对话镜 | 至少要有一拍呼吸/眼神/手部反应 | 加反应拍 |

### 7.2 视觉多样性 `audit_visual_variety.py`

```bash
python scripts/audit_visual_variety.py --prompts build/prompts.json --script-plan build/script_plan.json
```

| 查什么 | 判据 |
|---|---|
| 景别分布 | 单一景别 >55% WARN，>70% FAIL |
| 连续重复 | 同景别连续 3 镜 WARN，4 镜 FAIL |
| 运镜分布 | Static >80% WARN；≥15 镜少于 3 种运镜 WARN |
| 覆盖 | 没有中远景/远景 WARN；特写 <20% 或 >75% WARN |
| 色温 | 同场跨度 >2500K WARN，>4000K FAIL |

### 7.3 角色一致性 `audit_identity_locks.py`

```bash
python scripts/audit_identity_locks.py \
  --project-json <项目>/project.json \
  --script-plan build/script_plan.json --prompts build/prompts.json \
  [--storyboards-dir <项目>/storyboards --sheets-dir <项目>]
```

| 层 | 查什么 | 判据 |
|---|---|---|
| 提示词 | 参考锚 | 出场角色必须有 `@[角色名]`，细节镜（手/袖口/背影）可豁免 |
| 提示词 | 服装锁面 | 每镜至少命中一个从 `project.json` 抽出的「颜色+服装」短语 |
| 提示词 | 多绑 | 不在本镜的角色被 `@[]` 绑定 → WARN（合照/照片例外） |
| 图像 | 人物存在性 | 应有人物但肤色像素 <0.5% → WARN |
| 图像 | 光色漂移 | 同场景分镜与场景资产图直方图偏差 >0.75 → WARN（特写跳过） |

> ⚠️ 图像层不是人脸识别。它只抓「人在不在画面里」「光色漂不漂」；身份由提示词层的参考锚+服装锁面负责。
>
> **reference_video 分支**：本脚本会直接 N/A。@ 锚点与逐句说话人由 `audit_h3_prompt.py` 负责
> （`run_gates` 的 `h3_prompt` 闸门、`run_videos` 提交前都会跑）。**不要因为这里 N/A 就以为已覆盖**——
> 2026-10-22 E1U02 就是这样漏掉 `@[房东]`，房东没有参考图，模型用老陈的脸补位，画面出现两个老陈。

### 7.4 原片音轨卫生（v3.6.43 新增，人工抽查）

**先抽查 1–2 条生成视频的原生音轨，再决定要不要直接插 BGM。**

| 查什么 | 判据 | 不过怎么办 |
|---|---|---|
| 原生 BGM | 视频自带配乐/垫乐 | **静音源轨**或分离人声后再插本地 BGM，否则双层 BGM |
| 原生人声 | 对白被模型念出来 | 与 `utterances` 比对；重复/错读 → 先跑 `separate_vocals.py` 去人声留环境；确认不需要环境声才静音源轨 |
| 环境音 | 只有环境声/动作声 | 正常，可保留 |

> 来源：LibTV《猫咪vlog》案例对「视频节点 15」做了人声分离，产出 `vocals.mp3` + `mute_video.mp4`。
> 它的视频提示词里先写死「无BGM」，之后仍然要分离 —— 说明**模型不保证听话，QC 必须抽查**。
> **本地落地（v3.6.70）**：`python scripts/separate_vocals.py --video <mp4> --remux` → `vocals.wav` + 去人声版 `*_novocal.mp4`（保留环境声）。
> 依赖 `audio-separator`（本机在 `<WANGP_ROOT>\env_venv`，脚本自动切）；首次运行下载 Roformer 模型到 `%LOCALAPPDATA%\nice-skill\audio-separator-models`。

### 7.5 项目原型 + 约束块 + 字段隔离（v3.6.44 新增，硬闸门）

| 闸门 | 命令 | 查什么 | 不过怎么办 |
|---|---|---|---|
| 项目原型 | `python scripts/check_project_profile.py --project <项目> --stage plan` | archetype/画幅/时长/必产字段 | 补 `build/project_profile.json` |
| 项目原型（生成前） | `... --stage pre-generate` | 必产文件是否真的存在 | 补产物，不许带病生成 |
| 约束块 | `python scripts/audit_constraints.py --production … --prompts …` | 声明了 profile，对应短语是否进 scene/action | 重新编译，或补约束声明 |
| 字段隔离 | `python scripts/audit_artifacts.py …`（内置） | action 里混入 `音效:/台词:/对白:/{{Mixed N}}` → FAIL | 拆回 utterances / ambiance_audio / `@[真名]` |

> **顺序**：原型闸门在 ⓪ 之前；约束块与字段隔离在 `compile_prompts` 之后、`generate_*` 之前。
> 三道都是 **FAIL 不许生成**。

### 7.6 参考强度 / 版本 / 草稿（v3.6.45）

| 闸门 | 命令 | 查什么 |
|---|---|---|
| 参考强度 | `audit_shot_intent.py --strict-reference --prompts …` | `reference_plan` 四档、refs 角色/来源、subjects 必须有 character 参考、参考名进提示词 |
| 参考清单 | `audit_shot_intent.py --emit-manifest build/reference_manifest.md` | 每镜参考职责表；人工过目多图镜 |
| 版本清单 | `video_versions.py --project <项目> --key-shots --prompt` | 关键镜有几版、current 是哪版、每版 prompt |
| 选版 | `video_versions.py --project <项目> --select E1S01=2` | 显式调 MCP `select_video_version`，只切 current |
| 草稿模式 | 见 `references/draft-final.md` | 低清/少步数草稿 → 选版 → 恢复参数出正片 |

**判据**：

- `multi_ref` <3 张、`heavy` <8 张 → FAIL
- 有人物但没 character 参考 → FAIL
- 参考名没进提示词（传了 `--prompts`）→ FAIL
- 关键镜只有 1 版 → 不阻断，但**不允许把“没得选”说成“选过了”**
- 草稿参数窗口仍在跑正片 → 操作错误，必须恢复窗口后重出

### 7.7 生产画像证据闸门（v3.6.46）

| 闸门 | 命令 | 查什么 | 不过怎么办 |
|---|---|---|---|
| 画像声明 | `check_project_profile.py --project <项目> --stage plan` | production_profile / workflow_shape 枚举与 archetype 一致性 | 补字段或改正枚举 |
| 画像证据 | `audit_production_profile.py --project <项目> --shot-ledger … --prompts … --script-plan … --versions …` | 单镜时长 / 提示词长度 / 参考图 / 音频 / 宫格 / workflow_shape 是否与画像自洽 | 改输入或改画像 |

**判据**：

- 观察性带宽（时长中位、提示词长度、参考图中位）只报 **WARN**。
- 非法枚举、workflow_shape 与 archetype 矛盾、单镜 >15s、`grid_3d` 无宫格证据、`reference_video` 无参考视频 → **FAIL**。
- `period_style` 出现音频/宫格 → WARN（不是硬错，但偏离画像）。
- `script_table` 在 ArcReel 项目里只作备注 → WARN；不要假装 ArcReel 有 script 节点。

> 与 7.5/7.6 的关系：7.5 查「输入/约束」，7.6 查「参考/版本」，7.7 查「画像与产物是否匹配」。三道都在 `generate_*` 之前。

### 7.8 镜头衔接验收（v3.6.66 新增，人工 + 脚本）

**脚本查字段，人查画面。** 完整方法见 [`shot-continuity.md`](shot-continuity.md)。

| 检查 | 怎么查 | 不过怎么办 |
|---|---|---|
| 字段层 | `audit_continuity.py --intents build/shot_intents.json` | 越轴无理由 / 反打同向 / 动作匹配缺失 → FAIL，改意图或补中性镜 |
| 画面层（五查） | 成片按 `build/pixel_review/video_contact.jpg` 联络表逐对看：左右关系 / 视线 / 道具入出 / 光向 / 新信息 | 两问答不上 → 补插入镜或重出这一对，不许整片重做 |
| 常见病 | 对照 `shot-continuity.md §五`：舞台剧病 / 均匀病 / 特写失忆 / 换景不换段 / 改切不读邻切 | 按表处理 |
| 转场依赖 | 同场景越轴、道具跳变却想用叠化盖 | **先补内容，再谈转场**；转场不能替代缺失动作 |

> 判据：脚本 0 FAIL 只代表字段自洽；**成片五查没过，仍然算衔接未验收**。

### 7.8-B 像素层验收（v3.6.47，三阶段）

```bash
python scripts/audit_pixel_acceptance.py --project <项目> --stage asset
python scripts/audit_pixel_acceptance.py --project <项目> --stage storyboard
python scripts/audit_pixel_acceptance.py --project <项目> --stage video
```

| 检查 | 阈值/行为 |
|---|---|
| 文件存在 | 缺失 → 直接 FAIL |
| 画幅 | 与 `project.json.aspect_ratio` 偏差 >0.03 → FAIL 项 |
| 亮度 | 图像 YAVG <25 / 视频最低抽帧 <25 → 报 `underexposed` |
| 底部文字样纹理 | 分镜图底部 45%：白色连通域 count ≥10 且面积比 >0.004 → `text_like` |
| 视频逐帧文字 | 5 帧抽样，任一带文字样纹理 → `text_like_frame` |
| 原生音轨 | 有音轨且 `mean_volume > -60 dB` → `native_audio_non_silent`；静音也记 `native_audio` |

**强制 review**：`build/pixel_review/pixel_review_<stage>.json`。
缺条目、`review_required`、`fail`、`waived` 无 note → **exit 1**。

```json
{"E1S18": {"status": "fail", "note": "画面右侧出现竖排字幕", "evidence": "…mp4"}}
```

> 机械检查只负责报警。**错人/错道具/构图必须看 `storyboard_contact.jpg` 和每镜 `*_refs.jpg`**；
> E1S15/16/17 的错人、E1S18/19 的烧字，脚本只能发现「可疑」，结论要人下。

### 7.9 视频文字烧录风险预检（v3.6.47）

```bash
python scripts/check_video_risks.py \
  --prompts build/prompts.json --script-plan build/script_plan.json \
  --out build/video_risk_report.json
```

- high（score ≥6）：先 `run_videos.py --risk-policy test` 只跑第一条；
- medium（score ≥3）：人工看提示词，尤其 action 里的台词/文字道具；
- `--fail-on-high` 可当 CI 闸门。
- v4 实测：high 3（E1S10/E1S18/E1S19），medium 11、low 5；烧字镜正好被 high 命中。

### 7.10 车道 / 变体 / 时间校准（v3.6.47）

```bash
python scripts/plan_video_lanes.py --prompts build/prompts.json \
  --script-plan build/script_plan.json --risk-report build/video_risk_report.json \
  --out build/video_lanes.json
python scripts/run_videos.py --project <项目> --risk-policy allow
python scripts/calibrate_timing.py --report build/video_run_report.json \
  --script-plan build/script_plan.json --out build/timing_calibration.json
```

- `multi_version`（high 风险或首尾 ≥8s）：`variants=2`，`run_videos` 用 `force=True` 追加；
- `draft_final`（单镜 ≥10s）：需按 `draft-final.md` 手动切 shim 参数，不能只信 JSON；
- `elapsed_seconds` / `duration_seconds` 缺失 → 时间校准无样本，ETA 继续用旧估值；
- 实测 v4：旧估 1.25 分钟/视频秒，实际约 **3.60**。排期别再按 1.25 算。

### 7.11 资产卡闸门（v3.6.48）

```bash
python scripts/audit_asset_cards.py --project <项目目录>          # 老项目：核心维度
python scripts/audit_asset_cards.py --project <项目目录> --strict # 新项目：全维度
python scripts/audit_asset_cards.py --project <项目目录> --require-sheet  # 生成后
```

| 类型 | 核心（FAIL） | 建议（WARN） |
|---|---|---|
| 角色 | 面部肤色、服装 | 年龄、身高体型、发型、特征 |
| 场景 | 空间类型、光线 | 前中后景、时间天气、氛围 |
| 道具 | 颜色、状态特征 | 材质、尺寸 |

**额外警告**：

- `description` 出现「三视图/四视图/纯白背景/9:16/资产图/网格」→ 与 ArcReel 内置 layout 重复，容易打架。
- 场景出现「有人/人影/人物/人群/倒影」→ 与空镜 guard 冲突。
- 场景/道具出现「文字/招牌/屏幕」→ 烧字风险；道具上的字确认是否真要画。
- 真人短剧的 `style` 没有「真人/实拍/电影/写实」→ 角色可能渲成插画（对应 `arcreel-internals.md` 的实测教训）。

实测 v4：**0 FAIL / 14 WARN**（缺发型、氛围、道具尺寸为主）；`--strict` → 14 FAIL。
写法与 LibTV 原文见 [`asset-card-style.md`](asset-card-style.md)。

**多视角版式（本机 v3.6.49 已启用）**：

- 场景 2×2 四机位、道具 3×2 六视图，由 `deploy/local-patches/` 挂载；角色仍 3×3。
- 必须同时满足四个条件：**9:16 画布 + 短 layout（80–110 字）+ 完整 description + 不对称道具**。
- 16:9 画布会让道具退化成 2×2；长 layout 会被稀释成重复角度；描述太薄会把道具名画成标签。
- 对称道具（礼盒）前后左右天然相似，看起来像重复，不代表版式失败；验证请用带把手/缺口的物体。

**角色衍生（v3.6.50）**：

- 同一角色的战损/受伤/换装/年龄形态用 `characters.<name>.derivatives`，不要新建第二个角色。
- 衍生 `description` 只写相对本体的变化；空描述 FAIL，与本体完全相同/看不出变化/重写完整小传 → WARN。
- 本机衍生 guard 已改成保持 3×3 九宫格和同一张脸（`guard_character_derivative.md`）。
- 实测 `refvid-test` 林夏/战损：九宫格、脸、服装保持，血痕/撕裂/湿发正确落位。
