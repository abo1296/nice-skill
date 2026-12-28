# 生产控制回路（v3.6.47）

> **知识层只保证「写对」，控制回路保证「做对」。**
> 本文件把「计划 → 资产生成 → 分镜生成 → 视频生成 → 验收」串成一条可执行的回路。
> 每一步都有产物、有闸门、有退出码；**FAIL 不许进下一步，WARN 必须留下判断记录**。

## 一、回路总览

```
计划（画像 / 镜头账本 / 提示词）
  ↓
资产卡审计 ──► audit_asset_cards.py                     （角色6维/场景5维/道具4维）
  ↓
资产生成 ──► audit_pixel_acceptance --stage asset       （人看联络表 → review JSON）
  ↓
分镜生成 ──► audit_pixel_acceptance --stage storyboard  （同上，另查底部文字样纹理）
  ↓
文字风险预检 ──► check_video_risks.py                   （high → 先试片）
  ↓
车道规划 ──► plan_video_lanes.py                        （variants / draft_first）
  ↓
视频生成 ──► run_videos.py                              （风险策略 + 车道 + 断点续跑）
  ↓
视频验收 ──► audit_pixel_acceptance --stage video       （抽帧文字/亮度 + 原生音轨）
  ↓
剪辑 ──► 成片审片 ──► 交付
  ↓
时间校准 ──► calibrate_timing.py                        （回写下一次的 ETA）
```

**顺序不能颠倒**：像素层问题（错人、错道具、画面烧字）在知识层查不出来；
风险预检必须在批量出视频之前；时间校准必须在有真实耗时之后。

## 二、闸门清单

| 闸门 | 命令 | 产物 | 判据 | 不过 |
|---|---|---|---|---|
| 资产卡 | `audit_asset_cards.py --project <项目目录> [--strict]` | 审计输出 / `--out` JSON | 角色/场景/道具的核心维度齐全；无版式词重复；场景无人物词 | 核心维度缺失 → exit 1，不许 generate_assets |
| 资产像素 | `audit_pixel_acceptance.py --project <项目> --stage asset` | `build/pixel_review/asset_contact.jpg`、`pixel_review_asset.json` | review 每条 `pass`；文件存在；画幅匹配；亮度 ≥25 | exit 1，不许生成分镜 |
| 分镜生成前 | `pre_storyboard_gate.py --prompts build/prompts.json --script-plan build/script_plan.json --max-refs 5` | 终端报告 / `--json` | 每镜 scene 非空；参考图 ≤5；script_plan 无缺镜 | exit 1，不许 generate_storyboards；单镜用 `--units` |
| 分镜像素 | `… --stage storyboard` | `storyboard_contact.jpg`、每镜 `*_refs.jpg`、`pixel_review_storyboard.json` | 同上 + 底部文字样连通域不超阈值 | exit 1，不许生成视频 |
| 文字风险 | `check_video_risks.py --prompts build/prompts.json --script-plan build/script_plan.json --out build/video_risk_report.json` | `video_risk_report.json` | high 镜先试片；medium 人工看提示词 | `--fail-on-high` 时 exit 1 |
| 车道 | `plan_video_lanes.py --prompts … --script-plan … --risk-report … --out build/video_lanes.json` | `video_lanes.json` | risky/首尾镜走 `multi_version`；长镜走 `draft_final` | 无硬失败，但必须解释偏离 |
| 视频生成 | `run_videos.py --project <项目> [--risk-policy block\|test\|allow]` | `build/video_run_report.json` | 目标版本数齐、无缺片 | exit 1，列出缺失镜 |
| 视频像素 | `audit_pixel_acceptance.py --project <项目> --stage video` | 每镜抽帧联络表、`pixel_review_video.json` | review 每条 `pass`；无文字帧；原生音轨处理有记录 | exit 1，不许剪辑 |
| 画面字幕 | `audit_video_subtitles.py --project <项目> --scan-fps 2` | `build/video_subtitle_report.json` | 所有视频 `pass`；底部字幕带无字状连通域 | 检出 → exit 1，不许剪辑/交付；改生成写法或重生成 |
| 原生对白 | `audit_reference_dialogue.py --project <项目>` | `build/reference_dialogue_report.json` | 每 unit 有音轨；Whisper 转写对 `dialogue[]` 字符召回 ≥50% | 无音轨/召回不足 → exit 1；先确认台词没被删、再考虑重生成 |
| 开头闪帧 | `audit_reference_opening.py --project <项目>` | `build/reference_opening_report.json` | 开头 1 秒近白像素峰值 <45% | ≥45% → exit 1；参考图/九宫格被当成了视频开头，重生成并在提示词里禁参考图排版 |
| 时间校准 | `calibrate_timing.py --report build/video_run_report.json --script-plan build/script_plan.json --out build/timing_calibration.json` | `timing_calibration.json` | 有样本、`minutes_per_video_second` 可算 | 不影响交付，但下次 ETA 继续不准 |
| 成本预估 | `estimate_cost.py --script-plan build/script_plan.json [--project <项目>] [--rates rates.json]` | 终端报告 / `--out` JSON | 镜头数、秒数、待生成资产、图片数、ETA、成本可算 | 只读建议；没有校准/费率会明确标 fallback |

## 三、像素层验收：怎么审

`audit_pixel_acceptance.py` 第一次运行只做机械扫描，并写 review 模板：

```
build/pixel_review/
  asset_contact.jpg
  storyboard_contact.jpg
  video_contact.jpg
  pixel_review_asset.json
  pixel_review_storyboard.json
  pixel_review_video.json
  storyboard/E1S01_refs.jpg …     ← 该镜角色/场景/道具参考拼图
  video/E1S01/E1S01_f1.jpg …      ← 10%/30%/50%/70%/90% 抽帧
```

模板每个条目：

```json
{"status": "review_required", "note": "机械发现", "evidence": "…png"}
```

人工（或 Agent 看图）后改成三种之一：

| status | 含义 | 要求 |
|---|---|---|
| `pass` | 看过了，没问题 | 无 |
| `fail` | 有问题 | 必须改输入/重生，不能带着 fail 往下走 |
| `waived` | 有问题但本轮接受 | **必须写 `note` 理由**，否则闸门算 FAIL |

**强制规则**：缺条目、仍是 `review_required`、`fail`、`waived` 无理由 → **exit 1**。
这条规则是为了防止「脚本跑绿了但没人看片」。

### 机械检查能抓到什么

| 检查 | 抓什么 | 抓不到什么 |
|---|---|---|
| 文件存在 | 没生成、路径登记错 | 内容错 |
| 画幅 | 16:9 混进 9:16 | 构图错 |
| 亮度 | 全黑/严重欠曝（YAVG < 25） | 局部死黑 |
| 文字样纹理 | 底部大片白色连通域（疑似字幕/烧字） | 画面中部的文字、艺术字 |
| 原生音轨（视频） | 有音轨且 mean_volume > -60 dB | 音轨内容对不对 |
| 抽帧 | 5 帧抽样 | 短时闪帧 |

所以 **机械检查只负责把可疑项摆出来，身份/道具/构图仍要人看联络表和 `*_refs.jpg`**。
E1S15/16/17 错人、E1S18/19 烧字都属于这一类：脚本只能报警，不能替人下结论。

## 四、文字烧录风险预检

`check_video_risks.py` 按镜头打分：

| 信号 | 权重 | 说明 |
|---|---|---|
| action > 280 字 | 1 | H3 容易把长段动作当文本 |
| 3+ 段时间码 | 2 | 逐句脚本风险高 |
| 说话动词 | 2–3 | 「说/问/喊/念」容易被画成字 |
| 引号/冒号文本 | 2 | 台词式内容 |
| 文字类道具 | 1–2 | 身份证/手机/照片/屏幕/文件 |
| 顺序词多 | 1 | 接近逐句脚本 |
| 缺「文字/字幕」负向约束 | 1 | 没有 Avoid 兜底 |
| 参考图 ≥6 / heavy | 1 | 参考图里的字会被带进来 |
| 单镜 ≥10s | 1 | 长镜漂移概率高 |
| 第三人称密度高 | 1 | 动作描述更像旁白 |

- `score ≥ 6` → **high**，必须先试片；
- `score ≥ 3` → **medium**，人工看提示词；
- 其余 → **low**。

`run_videos.py` 的策略：

| `--risk-policy` | 行为 |
|---|---|
| `block`（默认） | todo 里有 high → 直接 exit 1，不提交任何任务 |
| `test` | 只跑 todo 里第一条 high，跑完提示审核；审核后改 `allow` |
| `allow` | 照常跑整批（提示词已改过或已知可接受） |

> 实测基准（reborn-revenge-v4）：high 3（E1S10 / E1S18 / E1S19），medium 11，low 5；
> E1S18/19 正是实际烧字的镜头，E1S10 是手机/屏幕高风险镜。

## 五、车道与版本

`plan_video_lanes.py` 的建议：

| lane | 触发 | variants | draft_first |
|---|---|---|---|
| `image_to_video` | 常规单镜 | 1 | 否 |
| `image_chain` | 参考图 ≥6 | 1 | 否 |
| `draft_final` | 单镜 ≥10s | 1 | 是 |
| `multi_version` | high 风险，或首/尾镜且 ≥8s | 2 | 是 |
| `text_to_video` | 0 参考图 | 1 | 否 |

`run_videos.py` 读取 `build/video_lanes.json` 的 `variants`；也可用
`--variants E1S18=2,E1S01=2` 覆盖。已有成片但目标版本数更多时，会自动带
`force=True` 追加新版本（ArcReel 的 `generate_videos` 不带 force 不会重排）。

> `draft_first` 只是建议：本地 H3 没有 per-request steps，必须先按
> [`draft-final.md`](draft-final.md) 切换 shim 参数，再重跑；不要在正片窗口里跑草稿。

## 六、run_videos 的新增字段

每条结果会写：

```json
{
  "unit": "E1S18",
  "ok": true,
  "elapsed_seconds": 2456.3,
  "duration_seconds": 9,
  "file": "versions/videos/E1S18_v2_…mp4",
  "native_audio": true,
  "attempts": 1
}
```

顶层写 `started_at` / `finished_at` / `timing` / `risk` / `variants`。
`calibrate_timing.py` 用这些字段算真实的「分钟 / 视频秒」：

```bash
python scripts/calibrate_timing.py \
  --report build/video_run_report.json \
  --script-plan build/script_plan.json \
  --out build/timing_calibration.json
```

下次 `run_videos.py` 自动读 `build/timing_calibration.json` 估 ETA；没有校准文件时
退回旧估值 **1.25 分钟/视频秒**，并明确提示不可靠。

> 实测教训：reborn-revenge-v4 旧估 1.25，实际约 **3.60**，排期差 2.9 倍。

## 七、一次完整跑法

```bash
# 0) 前提：项目在当前目录，build/ 下有 prompts.json / script_plan.json
python ../nice-skill/scripts/check_video_risks.py \
  --prompts build/prompts.json --script-plan build/script_plan.json \
  --out build/video_risk_report.json

python ../nice-skill/scripts/plan_video_lanes.py \
  --prompts build/prompts.json --script-plan build/script_plan.json \
  --risk-report build/video_risk_report.json --out build/video_lanes.json

# 1) 资产生成后
python ../nice-skill/scripts/audit_pixel_acceptance.py \
  --project <项目> --stage asset
#    → 看 build/pixel_review/asset_contact.jpg，改 review JSON

# 2) 分镜生成后
python ../nice-skill/scripts/audit_pixel_acceptance.py \
  --project <项目> --stage storyboard
#    → 看 storyboard_contact.jpg + 每镜 *_refs.jpg，改 review JSON

# 3) 视频：先试片
python ../nice-skill/scripts/run_videos.py --project <项目> --risk-policy test
#    → 审试片、必要则改提示词
python ../nice-skill/scripts/run_videos.py --project <项目> --risk-policy allow

# 4) 视频验收
python ../nice-skill/scripts/audit_pixel_acceptance.py \
  --project <项目> --stage video
#    → 看抽帧联络表，重点查文字帧/错人/原生音轨

# 5) 校准
python ../nice-skill/scripts/calibrate_timing.py \
  --report build/video_run_report.json --script-plan build/script_plan.json \
  --out build/timing_calibration.json
```

## 八、自检

- [ ] 资产/分镜/视频三个阶段都跑过 `audit_pixel_acceptance.py`，并且 review 不是 `review_required`？
- [ ] 每个 `waived` 都写了具体理由（不是「可接受」三个字）？
- [ ] 视频批量前跑过 `check_video_risks.py`，high 镜要么试片、要么改过提示词？
- [ ] `multi_version` / `draft_final` 镜头的选择有记录，不是「碰巧只有一版」？
- [ ] 视频结果里有 `elapsed_seconds` / `duration_seconds` / `native_audio`？
- [ ] 跑完是否更新了 `build/timing_calibration.json`，而不是继续用 1.25 估值？
- [ ] 原生音轨如果非静音，是否按交付偏好处理（不要 BGM/字幕时是否关掉 generate_audio）？
