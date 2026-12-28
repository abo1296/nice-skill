# nice-skill 全流程总表（决策背景 + 参数速查）

> **执行顺序以 [`pipeline-sop.md`](pipeline-sop.md) 为唯一权威**；本文件只解释背后的取舍（时长政策、镜头数输入、硬/软标准）。
> 两处冲突时，以 `pipeline-sop.md` 与 `run_gates.py` 的实际阶段为准。版本：v3.6.103 / 2026-10-29

## 一、十步主流程

| # | 阶段 | 产物 | 硬闸门 | 不过怎么办 |
|---|---|---|---|---|
| 0 | 项目创建 | ArcReel 项目 | `content_mode` / `generation_mode` / 名称不可逆 | 先让用户拍板 |
| 0-A | 流程范围声明 + 闸门编排 | 默认 **B 全闸门**；`run_gates.py --stage all --emit-md build/gate_report.md` 产出缺口表 | `run_gates.py` 默认 B：缺任何输入 = FAIL；`--mode A` 才降级为 SKIP 并逐条列明。缺 `project_profile.json` / `shot_ledger.json` / `shot_intents.json` / `prompts.json` 时**不许自行降级**，先说明缺口由用户决定 | 降级前必须说明「A 会跳过哪些检查」并得到点头；补审计只是文档追认，不改片 |
| 0-B | 生产画像 | `build/project_profile.json` 的 `production_profile` / `workflow_shape` | `check_project_profile.py --stage plan`；生成前 `audit_production_profile.py` | 画像与产物不自洽先改输入 |
| 1 | 创作初衷 | `build/creative_intent.md` | 一句话初衷 + 三个记忆点 + 主题正反命题 | 写不清不进下一步 |
| 2 | 故事引擎 | `build/story_package.json` | `audit_story.py` | 0 FAIL 才走 |
| 3 | 剧本医生 | 诊断报告 | 三步审稿 + 六把刀 + 对白 12 条 | 按优先级改稿 |
| 4 | 导演规划 | `build/director_plan.json` | `audit_director_plan.py` | 漏场/字数/情绪/依据不过就停 |
| 5 | 时长政策 | 政策选择 | `story_first` / `platform_first` | 先问“硬限制还是目标” |
| 6 | 镜头账本 | `build/shot_ledger.json` | `plan_shots.py` + `audit_shot_plan.py` | 超预算先砍内容，不许改语速 |
| 6-B | 声音时间轴 | 审计结果 | `audit_audio_timing.py` | 台词/TTS 装不进镜头、缺 TTS、BGM 不覆盖就停 |
| 7 | 逐镜意图 | `build/shot_intents.json` | `audit_shot_intent.py` + `audit_continuity.py` | 四问答不出就删/重写 |
| 7-B | 表演节拍 | 生产稿时间线 | `audit_performance_beats.py` | 有空档/无可见动作/单拍过长就停 |
| 7-C | 镜头衔接 | 空间走位图 / 镜头表 / 道具账本 | [`shot-continuity.md`](shot-continuity.md) + `audit_continuity.py` | 五查两问答不上 → 补插入镜或重出这一对，不许整片重做 |
| 8 | 契约编译 | `script_plan.json` / `prompts.json` | `check_templates.py` + `compile_prompts.py`；用了配方先跑 `audit_recipes.py` + `audit_recipe_usage.py`，改走 `compile_with_recipes.py` | 模板/词库/锁不过就停；每镜未声明 `recipe`/`recipe:none` 就停；配方时间码与时间线对不上就停 |
| 8-B | 角色一致性 + 视觉多样性 | 审计结果 | `audit_identity_locks.py` + `audit_visual_variety.py` | 缺参考锚/服装锁面、景别单调、色温跳变就停 |
| 9 | 忠实审计 | 审计结果 | `audit_fidelity.py` | 改词/漏场/新增台词就停 |
| 9-B | 成片级审片 | 审计结果 | `audit_episode_cut.py` | 首 3 秒无钩子/信息断供/台词装不下/结尾无钩就停 |
| 10 | 投递与生成 | ArcReel 正式脚本 → 资产 → 分镜 → 视频 | `audit_artifacts.py` | 不过不许 generate_* |
| 10-A | 资产卡审计 | `project.json` 的角色/场景/道具 `description` | `audit_asset_cards.py`（新项目 `--strict`） | 缺核心维度不许 generate_assets；版式词/人物词先改 |
| 10-A2 | 参考图预算 | 每镜参考图数 | `audit_reference_budget.py --prompts build/prompts.json --max-refs 5` | 超 5 张 → 不许生成分镜/视频 |
| 10-A3 | 分镜生成前闸门 | 空 scene / 参考图 / 缺镜 | `pre_storyboard_gate.py --prompts build/prompts.json --script-plan build/script_plan.json --max-refs 5` | 任一 FAIL → 不许 generate_storyboards；单镜用 `--units` |
| 10-B | 资产像素验收 | 联络表 + `pixel_review_asset.json` | `audit_pixel_acceptance.py --stage asset` | 未审完/fail → 不许生成分镜 |
| 10-C | 分镜像素验收 | 联络表 + 每镜 `*_refs.jpg` + `pixel_review_storyboard.json` | `audit_pixel_acceptance.py --stage storyboard` | 错人/错道具/底部文字样 → 不许生成视频 |
| 10-D | 文字风险 + 参考图 + 车道 | `video_risk_report.json` / `video_lanes.json` | `check_video_risks.py` + `plan_video_lanes.py`；`run_videos.py` 自动跑参考图预算 | high 镜先试片；参考图 >5 或 `--risk-policy block` 拒跑 |
| 10-E | 视频像素验收 | 抽帧联络表 + `pixel_review_video.json` | `audit_pixel_acceptance.py --stage video`（高风险镜加 `--scan-fps 2`） | 文字帧/错人/音轨异常 → 不许剪辑 |
| 10-F | 时间校准 | `timing_calibration.json` | `calibrate_timing.py` | 不阻断交付，但下次 ETA 继续用旧估值 |
| 10-G | 成本/耗时预估 | 终端报告 / `--out` JSON | `estimate_cost.py --script-plan build/script_plan.json [--project <目录>] [--rates rates.json]` | 只读预估；本地默认 0 成本，云端给费率才算钱 |

## 二、时长政策：先问一句

| 平台 | 内容自然时长 N | 政策 | 做法 |
|---|---|---|---|
| 无硬上限 | 任意 | **story_first** | 按 N 规划，不砍内容 |
| 120s | ≤122s | platform_first | 按 120 规划，微调留白 |
| 120s | >122s | platform_first | 先砍内容，确认清单后再规划 |
| 60s 广告 | 任意 | platform_first | 强钩子优先，砍到 60s |
| 5 分钟系列 | 任意 | story_first | 按集自然时长，集间 ±15% |

**铁律**：目标时长不是硬要求时，不许默认压缩；先问清楚。

### 生产画像的默认节奏（v3.6.46）

| profile | 中位单镜 | 时长档位 | 提示词带宽（scene+action） |
|---|---|---|---|
| `short_drama` | 12s | 5–15s | 350–1200 字 |
| `commercial_tvc` | 9.5s | 3–12s | 250–900 字 |
| `animation` | 本地 10–15s | 5–15s | 350–1200 字 |
| `period_style` | 5s | 3–8s | 250–900 字 |

> 这是观测性默认值，不是硬限制；v3.6.103 起镜数由 `rhythm_plan.json` 决定，画像只作单镜容量参考。

## 三、时长算法

```
每场需求 = max(
  最低时长,
  台词字数 / 语速 + 标点停顿 + 首尾 1 秒,
  动作拍数 × 2–3 秒 + 留白
)
N = 所有场相加
```

语速：默认 4 字/秒；正常 3；抒情 2。  
档位：premium 5–12s；mass 3–8s；film 4–15s；硬顶 15s。

## 四、镜头数标准

**镜头数 = `rhythm_plan.json` 的镜数；`shot_ledger.json` 的 `shot_count` 只是它的派生物。**

它由三个输入决定：
1. 参考片密度（每 100 秒镜头数）或目标时长
2. `rhythm_preset`（`fast` / `standard` / `drama`，见 `rhythm-plan.md`）
3. 故事节拍数（每个 beat 至少 2 镜）

三个输入不变，镜头数不变；要改镜头数，先改参考密度或档位，再重建全部下游，**不许手改数字**。
生产画像 / `premium|mass|film` 档位只决定单镜容量，不再决定镜数。

## 五、硬 / 软标准

| 类型 | 例子 | 处理 |
|---|---|---|
| 硬 | 故事七步、每拍价值变化、台词逐字、镜头账本对账、模板/词库/连续性锁 | 不过就停 |
| 软 | 单镜 6 秒是否拖沓、同景别连续三次、过渡方式 | 只报 WARN |
| 项目决策 | 精品/量产档、目标时长、画幅、风格 | 用户拍板 |

## 六、当前项目示例（reborn-revenge-v3）

- 创作初衷：`build/creative_intent.md`
- 完整内容：`story_first` → **19 镜 / 161 秒**
- 平台紧版：`platform_first 120s` → **13 镜 / 120 秒**
- 推荐：平台无 120s 硬限制时用 19 镜版。
