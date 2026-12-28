# nice-skill 版本历史

> 本文件是从 `SKILL.md` 拆出的历史存档。日常作业以 `SKILL.md` 与 `references/*.md` 为准。
> 新增版本的顺序：先在本文件顶部加一条，再在 `SKILL.md` 的「## 版本」留一句摘要。

## v3.6.125（2026-11-05）

- **ArcReel 启动加速（本机补丁，不改上游）**。
  - 现象：关机开机后 ArcReel Web 要等 1 分多钟；实测 `docker restart → health 200` = **64.3 / 68.6 秒**。
  - 逐段计时（在 local-patches/app.py 插临时 `[startup-timing]` 日志）定位：
    - `cleanup_stale_backups`：**51.5 秒**（容器 bind mount 上遍历备份目录慢）
    - `sync_all_agent_profiles`：约 **8 秒**（432 项物化）
    - 其余（数据根、源文件编码、项目迁移、JSON→DB、market seed）：合计 <1 秒
  - 修复：`deploy/local-patches/app.py`（以容器内版本为基准）把两处 `await asyncio.to_thread(...)` 改成 `asyncio.create_task(asyncio.to_thread(...))`；两项都幂等，后台完成后再写日志。
  - 结果：`docker restart → health` **4.7 秒**；`compose up --force-recreate`（含 uv 依赖同步）**25.8 秒**。
  - 排除项：
    - `command: uv run --no-sync` 试过，**68.8 秒，无收益**，已回滚。
    - `ARCREEL_SDK_SESSION_STORE=off` 试过，总时间不变，已恢复默认（保留 Agent 会话历史）。
  - 静态：`app.py` 语法校验通过；容器内 `grep` 确认补丁生效；`/health` 200。
  - 文档：`deploy/local-patches/README.md` 增加 `app.py` 条目与回滚说明。

## v3.6.124（2026-11-02）

- **本机两个止损修复，不跟上游整体升级**（市场项目跑完后执行）。
  - **参考图超限不再静默截断**（ArcReel 侧）：
    - 以**容器内版本**为基准生成 `deploy/local-patches/reference_video_tasks.py`（本地仓库与镜像差 14 行，不能拿仓库文件当基准）。
    - `reference_images_clamped` 默认改为 `raise ValueError`，任务在提交前失败，不再「只发 warning、截掉尾部继续生成」。
    - 开关 `ARCREEL_STRICT_REFERENCE_LIMIT=0` 退回旧行为。
    - `docker-compose.yml` 新增挂载；`docker compose up -d` 重建后容器内 `grep` 确认补丁生效，容器内 `/health` 返回 200。
    - 背景：reborn-revenge-v4 参考图 6–7 张被截到 5 张，三镜错人。
  - **暂停不再丢已出结果**（skill 侧）：
    - `project_ops.py` 新增 `landed_version()`：按 `task_type → versions.json` 表查对应 `resource_id` 的最新版本，要求文件存在且 mtime 不早于任务 `started_at`（120 秒容差）。
    - `cmd_pause` 的 running 任务分两组：已落盘 → `succeeded`；无法证明完成 → `failed`。输出分开列。
    - 新增 `tests/test_project_ops_pause.py`（5 项）：已落盘、文件缺失、mtime 早于开始、无 versions.json、未知 task_type。
  - 全套 **145 项测试通过**；ruff F/E9 = 0；compileall OK。
  - ⚠️ 升级 ArcReel 后必须按 `local-patches/README.md` 重新核对 `reference_video_tasks.py`（上游 0.35 仍未修这个问题）。

## v3.6.123（2026-11-02）

- **配方库补快切档 + 收紧使用闸门**（用户：「补 c 跟 a」）。
  - **诊断**：`shot_recipes.json` 原有 103 条，`duration` 上限 ≤4s 的只有 8 条；项目主流是 fast 档 2–4s/镜，导致 `kongshou` 生产稿 64 镜全部写 `recipe：none` 且复制同一条理由。配方库不是没被要求用，是粒度和项目形态不匹配。
  - **A 补配方**：`shot_recipes.json` 新增 **20 条 ≤4s 快切配方**：`shot_fast_reaction_listen` / `shot_fast_dialogue_ots` / `shot_fast_eye_exchange` / `shot_fast_hand_prop` / `shot_fast_push_peak` / `shot_fast_pull_reveal` / `shot_fast_turn_away` / `shot_fast_step_in` / `shot_fast_sit_down` / `shot_fast_door_open` / `shot_fast_phone_screen` / `shot_fast_handoff` / `shot_fast_wipe_transition` / `shot_fast_empty_beat` / `shot_fast_crowd_reaction` / `shot_fast_stare_silence` / `shot_fast_snap_look` / `shot_fast_walk_follow` / `shot_fast_desk_detail` / `shot_fast_face_to_face`。≤4s 配方 **8 → 28**；全库 154 条，`audit_recipes.py` 0 FAIL（1 条原有 WARN）。
  - **C 收紧闸门**（`scripts/audit_recipe_usage.py`）：
    - 同一 `recipe_none_reason`（去空白后完全相同）重复 **≥3 次 → FAIL**；
    - `recipe:none` 占镜头数 **>50% 且镜头数 ≥4 → WARN**；
    - 报告新增 `none_ratio` / `duplicate_reasons` 字段。
    - 旧项目补审会 FAIL（kongshou 64 镜同一条理由），这是预期的"暴露绕过"，不是误报。
  - 新增 `tests/test_recipe_usage.py`（6 项）：同理由 3 次 FAIL、2 次放行、全 none >50% WARN、短片不 WARN、缺理由/笼统仍 FAIL。
  - 全套 **138 项测试通过**；ruff F/E9 0；compileall OK。
  - 备份：`<WORK_ROOT>\_tmp\shot_recipes.before_v36122.json`。

## v3.6.122（2026-11-02）

- **资产多视角 vs 视频参考分层**（用户追问「资产库多视角影响多大」，回查 7 个项目）：
  - `references/asset-card-style.md` 新增 **§六-D**：reversal-triptych / business-reversal-strict / three-case-reversal / wall-door / xiliren / reborn-revenge-v4 / market-kid 的实锤表；角色/场景/道具分层规则；场景 2×2 拆成 2–3 张单视角的落法。
  - 规则：**资产库存多视角，视频参考单视角**；场景多视角拆成多个单视角场景资产；每 unit 参考图 ≤5；先测一条并跑 `audit_reference_opening.py`。
  - `SKILL.md` 新增 ①-G 硬规则 + ⑤-A 资产参考提示；参考文件表更新。
  - `references/user-approval-gates.md` 新增 §二-B「已认可资产不得擅自替换」：先备份、给方案、等用户选；替换后刷新 `asset_signoff.json`；批次在跑时等跑完再换回。
  - **不改脚本**：`audit_asset_layout.py`（场景/道具多格 FAIL）与 `audit_reference_units.py`（≤5）已覆盖硬检查；本次只补文档与流程口径。
  - 静态扫底：compileall OK / ruff F,E9 0 / 132 项测试通过（文档改动，无新增脚本）。

## v3.6.121（2026-11-02）

- **reference_video 正式脚本三个口径收口**（`market-kid` 实测反馈，另一个会话报告）：
  - `audit_reference_cut.py` 编号检查改为**归一化比较**：`E1U1` 与 `E1U01` 视为同一编号；未零填充只 **WARN**，跳号 / 重复 / 格式非法才 **FAIL**。原来严格要求 `E1U01`，会把 `patch_episode_script` insert 产出的 `E1U1` 误判「编号不连续」。
  - 新增 `duration_seconds` 类型检查：整数值浮点（`8.0`）→ WARN；`8.5` / 字符串 → FAIL（ArcReel 正式脚本要求整数，否则 `invalid_script_structure`）。
  - `references/reference-video-mode.md` 新增 §八-E「正式脚本三个硬口径」：① 手写 `scripts/episode_1.json` 不生效，必须先 `blank-script` 注册或走 drafts + `confirm_script_review`；② `patch_episode_script` insert 不补零且不能改名；③ 时长必须整数。
  - 新增 `tests/test_reference_cut_ids.py`（12 项）；全套 **132 项通过**。

## v3.6.120（2026-10-31）

- **`pacing_profile` 从"文档字段"硬化成可执行闸门**（用户：「要」）。
  - 新增 `scripts/audit_pacing_profile.py`：
    - 没声明 `pacing_profiles` → WARN（可选字段，不阻塞）；`--require` 才 FAIL。
    - 声明了 → `mode` 必填；`mode` / `information_rate` / `performance_energy` / `camera_energy` / `editorial_density` 枚举越界 → FAIL；`required_readability` 不是非空字符串列表 → FAIL；profile 不是对象 / `pacing_profiles` 是空对象 → FAIL。
    - 未知字段 → WARN（容许扩展）；声明了但按 `scene_id` / `location` 匹配不到任何 scene → WARN。
    - 读不到文件 / JSON 坏 → exit 2（**失败关闭**）。
  - 接进 `run_gates.py` plan 阶段（`key="pacing_profile"`，排在 `rhythm_plan` 之后、`director_plan` 之前）；`REF_VIDEO_NA` 加该键（reference_video 无 scene_ledger）。
  - `project_profile.json` 写 `"pacing_profile_required": true` 时，`run_gates` 自动带 `--require`；默认不带，避免旧项目突然 FAIL。
  - 新增 `tests/test_audit_pacing_profile.py`（15 项）：缺省 WARN、require FAIL、合法通过、非法枚举、缺 mode、坏 readability、profile 非对象、空对象、未知字段 WARN、未使用 WARN、location 覆盖多镜、require 漏场、无 scenes、CLI 坏 JSON exit 2、CLI FAIL exit 1。
  - 文档：`rhythm-plan.md §四-B` 改「有闸门」并写全判据；`SKILL.md` 节奏配方节 + 参考文件表加条目。
  - ⚠️ **修正 v3.6.119 的字符预算错误**：模板 A 加「倾听纪律」后，实测 `A+B+E = 3541`（原写 3353），`F` 预算从 600 降到 **459**；已同步 `build_instructions.py` 注释与 `skill-bridge.md §模板 F`。`C+D = 827`，远低于 4000。

## v3.6.119（2026-10-31）

- **吸收 tygg-ai-film-studio v3.2.7 的流程纪律**（用户：「我想相结合，能应用到 ArcReel 里」）。先逐节比对了 tygg 的 38 篇 references 与本 skill 的 `v52/`、`skill-bridge.md`、`prompt-writing-patterns.md`、`asset-card-style.md`、`script-doctor.md`、`rhythm-plan.md`，**只接 7 条 + 2 句**，其余不重复收录。
  - 新增 `references/creative-interview.md`：三组创作访谈（故事人物 / 摄影美术 / 声音制作）；正文三选项 + 自由补充/混合/委托；记录 `known/confirmed/delegated/open/not_applicable`；回填 `build/creative_intent.md`。放在 `project_profile.json` 之后、`story_package.json` 之前。
  - 新增 `references/user-approval-gates.md`：五个用户确认点（创作方案 / 剧本+分镜 / 资产图 / 分镜图 / 视频）；`build/approval_log.json` 记录用户原话与认可范围；**认可范围不扩大**（认可剧本 ≠ 认可分镜）；**认可后不追加 AI 复核**（与 `audit_*` 机器闸门分开）。
  - `pipeline-sop.md` 新增两个动作：「创作访谈」「剧本+分镜展示」；资产阶段挂上用户查看点。
  - `script-doctor.md` 新增 §三-B「视点与揭示次序」：悬念 / 惊讶 / 迟疑 / 追逐 / 力量关系，每种带**失败方式**（如「为藏信息让关键对象凭空出现」）。
  - `rhythm-plan.md` 新增 §四-B `pacing_profile`（可选字段）：`mode / information_rate / performance_energy / camera_energy / editorial_density / required_readability`；作为 `scene_ledger.json` 的定性合同，**脚本忽略、不进闸门**，与定量配方分工。
  - `director-screenwriting-playbook.md`：§2.2 加「三拍是动作段骨架、**段内不逐秒**」上限（与 `prompt-writing-patterns §8.3` 的段落级时间码不冲突）；新增 §2.9「指定风格参照的前置研究」（研究什么、只取指定维度、提炼成可执行项、首版就体现）。
  - `skill-bridge.md` 模板 A 加「倾听者可在听到关键内容/察觉语气/看见行动时自然回应」；模板 C 加「多人受击按各自位置与受力独立响应，旁人不因同一攻击无故同步倒下」。
  - **明确不接**：Blender 预演全套（代理/IK/MCP/性能/SceneSpec/三脚本）；Seedance `@视频N` 素材职责提示词模板（ArcReel 自己写 prompt）；人物设定板「左1/3头部 + 右2/3三视图」（与 ArcReel 3×3 九宫格冲突）；道具三视图（与 3×2 六视图冲突）；项目目录结构（PROJECT.md/canon/story/revisions）；字符画与 Fast/Standard/Release。
  - **V52 已覆盖的 11 条不收录**：先解释戏、镜头有工作、切点、分镜表字段、文戏、打戏、入画连续性、首帧纪律、色温光线、场景元素库、研究依据——v52 更强，重复收录会造第二份真相；`v52/` 是 vendor 原样收录（MIT），不改写。

## v3.6.118（2026-10-30）

- **吸收 LibTV 全量案例 + 编剧方法论，形成导演/编剧操作手册**（用户：「把 LibTV 所有案例吸收下，编剧这块也要吸收」）。
  - 新增 `references/director-screenwriting-playbook.md`：
    - 编剧层：主线一句话、场景价值卡（欲望/障碍/鸿沟/策略/结尾价值）、对白=行动、短剧 3 秒钩子/60–90 秒爆点/集尾卡点、《诸神愚戏》67 镜节奏总览。
    - 导演层：逐镜四问、动作三拍（起势/发力/收势）、特写只拍一张脸、空镜必须写动因、双人调度、转场语法、节奏曲线、10 问自检。
    - 提示词层：从 96 个公开画布 / **4710 条视频提示词**统计出的结构（92.7% 动作、82.1% 台词、79.1% 参考图、78.5% 运镜、68.3% 景别、57.1% 负向；中位 1082 字）+ 结构化模板 + NOT 清单。
    - kongshou 前 4 镜诊断作为案例：握手定格、特写塞背影、伞骨自走、双人站桩。
  - `audit_shot_intent.py` 增加**质量闸门**：`why_this_shot`/`change`/`dramatic_question` 跨镜逐字复读 → FAIL；动作镜 `start_pose=end_pose` → FAIL；空镜/插入 start=end 且 change 没写运镜/新信息 → FAIL；`run_gates` 传入 `--shot-ledger`。
  - `pipeline-sop.md` 在故事包与逐镜意图两节挂上 playbook；`director-thinking.md` 与 `director-screenwriting-playbook.md` 形成「判断层 + 操作层」。
  - 测试 105 项全过；kongshou 实测：模板句、复读、start=end 全部被抓出。

## v3.6.117（2026-10-30）

- **修正「H3 最短 4s」的说法（用户质疑后核实）**：
  - ArcReel DB `custom_provider_model` 给 `minimax_h3_fl2va_pruned` 登记 `supported_durations=[4..15]`，所以**请求层**最短 4s；shim 只透传 `duration_seconds`，没有 4s 硬下限。
  - WanGP/ComfyUI 工作流按 **`5+17k` 帧**取整（`max(5, round(s*24))` 再补到 `%17==5`）：5/22/39/56/73/90/107 帧 = **0.21/0.92/1.63/2.33/3.04/3.75/4.46s**。理论可出 3.75/2.33s，但 ArcReel 未放行、**未实测**。
  - 当前正式脚本 62/64 镜为 4s（多数成片 ≤4s，取最低档），S16=5s、另一镜=6s。
  - 结论不变：现阶段按 4s 生成、剪辑裁到 2–4s；真要原生 2–3s，需改 ArcReel 模型能力登记或绕过 ArcReel 直调 shim，先单条实测。

## v3.6.116（2026-10-30）

- **节奏 / 切点收口：把用户说的「太长、太慢、不流畅」变成硬闸门**（用户：「节奏太长了，语速也太慢了，一个镜头太过长了点，镜头衔接不流畅」）。
  - **量化 LibTV《诸神愚戏》67 镜竖屏案例**：191s / 67 镜（35.1 镜/100s）；单镜均值 2.85s、中位 3.0s、最长 4s；2–3s 占 75%；台词中位 4.0 字/秒、均值 4.73。写进 `shot-rhythm.md §1-B`。
  - `audit_shot_rhythm.py` **修复 storyboard 空转**：原先只认 reference_video 的 `units[]`，kongshou 的 64 镜 `scenes[]` 返回 0 unit（假 PASS）。现在读正式脚本 / `build/script_plan.json` 的 scenes，并用 `--shot-ledger` 的成片时长核对：
    - fast 单镜硬上限 4.5s（>3.5s WARN）；
    - **台词密度 3.0–7.5 字/秒**（目标 3.5–6.5）；低于下限 = 镜头太长/语速太慢；
    - 每 10 秒窗口至少一个反应/插入镜；连续 6 镜说话镜 FAIL。
    - kongshou 实测：31 项 FAIL，S01 10 字 / 3.75s = 2.7 字/秒，S21 5 字 / 2.5s = 2.0。
  - 新增 `audit_cut_design.py`：每镜「画面意图 / 剪辑动机」不得逐字复读；通用套话 WARN；同场硬切必须写切点载体；`entry.transition` 不一致 WARN。kongshou 实测：画面意图 7 组复读（最多 18 镜同一句），剪辑动机全是「让观众看清这一镜的新信息」。
  - `run_gates.py` compile 阶段接入 `cut_design`；`shot_rhythm` 把 `--shot-ledger` 传进去。
  - 文档：`shot-rhythm.md` 新增 LibTV 67 镜数据与 storyboard 硬边界；`shot-continuity.md §4.6` 写切点复读；`pipeline-sop.md` 更新闸门清单。
  - 验收纪律：**看裁剪后的时间线，不看原始 4s 片段**（H3 最短 4s，原始片段 4.4–4.5s，直接看会误判“太长”）。
  - `audit_episode_cut.py` 台词容量模型改为 **5.0 字/秒 + 0.2s buffer**（新增 `--buffer`）：本地 H3 实测 voiced 5–6 字/秒，旧版 4.0+0.8 会把 10 字/2.8s 的爽快镜头误判装不下。TTS 慢语速仍可 `--rate 4.0 --buffer 0.8`。
  - 测试 103 项全过（新增 5 项：scene 模式慢台词 FAIL / scene 模式通过 / 切点复读 FAIL / 切点设计通过 / H3 容量模型）；ruff F/E9 干净；compileall OK。

## v3.6.115（2026-10-30）

- **LibTV 英文提示词收尾：补上 v3.6.114 的三个漏洞**（用户追问「你确定完善了吗？」后自查发现）。
  - `compile_prompts.py`：`ai_prompt_en` 路径也把 `@[角色]` 转纯名字。原先保留锚点会被 ArcReel 渲染成「图N」（本地 Qwen Image 会当分格编号），而来源指纹却声明 `anchor_style=plain`，属自相矛盾。
  - `constraint_profiles.py` 新增 `phrases_en`；英文 `ai_prompt_en` / `action_en` 路径追加英文约束短语（原先中文短语混进 action，必被 FL2VA 闸门判「含中文」）；`audit_constraints.py` 接受中英任一种。
  - `audit_storyboard_design.py` 新增**英文 scene 硬闸门**（去掉角色名后 Latin <12 或中文 >8 → FAIL）；英文文字词扩到 `text/sign/label/caption/logo/watermark`（词边界）；`not looking at the camera` 不再误报；去掉过宽的「包装」。
  - `audit_fl2va_action.py`：`Avoid` 不区分大小写；英文文字类词同样拦截；审计前剥离约束短语。
  - **真实 CLI 端到端小样（2 镜）验证**：`compile_prompts` → `audit_storyboard_design` / `audit_fl2va_action` / `audit_constraints` / `audit_prompt_provenance` 四道全 0；旧式坏样本被抓出 8 + 3 项 FAIL。
  - 端到端又暴露两个问题并已修：① `action_en` 里写 `Zhao (老赵)` 会被 FL2VA 判「含中文」——文档明确 action 角色名只用英文；② 否定词跨分句误放行（「不看镜头，…有招牌」里的「招牌」被前一句「不」否定）——`_negated` 改为只在本分句内生效。
  - 测试 98 项全过（新增 11 项，含编译路径/英文约束/英文闸门/跨分句否定）；`unittest.main` 移到文件末尾，直接运行也能发现新用例；ruff F/E9 干净；compileall OK。

## v3.6.114（2026-10-30）

- **LibTV 12 列 + 英文 AI 提示词 + FL2VA 分镜规则落地**（用户：「先汇总全部落到 skill 里」「LibTV 12 列分镜工作流 + 英文 AI 提示词你要应用上去」）。
  - 新增 `references/libtv-12col.md`：12 列（镜号/景别/角度/运镜/构图/画面/台词/音效/光效/AI 英文提示词/时长/备注）、映射到生产稿 `ai_prompt_en` / `action_en`、视线/轴线/文字诱导/参考图绑定规则。
  - `compile_prompts.py`：有 `ai_prompt_en` 时直接用它做 `image_prompt.scene`（保留 `@[]` 交给渲染器映射）；有 `action_en` 时直接做 `video_prompt.action`；不再把 GLOBAL 质量标记以“避免文字…”追加进正向 scene，也不再在 action 里内嵌 Avoid。
  - 新增 `audit_storyboard_design.py`：画面出现谁就必须在 `characters_in_scene` 挂谁（背影/过肩也算）、人物镜必须写视线/轴线且禁止看镜头、正向画面禁止“文字/字幕/招牌/包装/标签/logo/水印”。
  - 新增 `audit_fl2va_action.py`：分镜 `video_prompt.action` 含中文或内嵌 `Avoid:` 直接 FAIL。
  - 两道新闸门接入 `run_gates.py` compile，`only_gen_mode="storyboard"`；`audit_prompt_subject.py` 不再要求正向 scene 写文字抑制。
  - `runtime/arcreel-h3-shim/shim.py` 同步本地运行版：新增 `render_official_fl2va`（FL2VA 官方三段式，英文动作 + `<d>[Chinese]` 台词 + 英文 soundscape + N/A），fl2va 模型走该分支。
  - 新建项目规则：**先让用户拍板 `generation_mode`（参考生视频 / 分镜生视频），不许替用户默认**（用户 2026-10-30 明确要求）。
  - 测试 87 项全过（新增 7 项）；ruff F/E9 干净；compileall OK。

## v3.6.113（2026-10-29）

- **补完规划状态机 / 草稿 / 修复**（用户：「继续补完吧」）。
  - `arcreel_tools.py` 新增写命令（均需 `--yes`）：
    - `confirm-review`：`confirm_script_review`；已有正式脚本时先返回丢失清单，用户同意后带 `--overwrite-revision` 重调。
    - `open-draft` / `patch-draft` / `promote-draft` / `discard-draft`：`doc_type` 四选一（drama/narration/reference script_plan 与 reference_prompt_authoring）；patch 传完整正文 JSON 与草稿 revision，失败时带 `--accept-formal-revision` 合并；`source` 支持显式 `null`。
    - `complete-rebuild`：stale 分集重建完成后按 `expected_stale_script_plan_revision` 记录（无基线写 `null`）。
    - `reset-planning`：`reset_episode_planning`；先不带 `--confirm-consumed` 拿受影响清单，确认后再执行。
    - `retry-migration`：`retry_project_migration`，数据升级失败后重跑。
  - **`plan_episodes` 不接**：调用云端文本模型规划分集，属红线；SOP 写明分集手工切源文。
  - `pipeline-sop.md` 新增「动作：规划状态机」一节。
  - 测试 80 项全过（新增 5 项规划工具映射 + 1 项红线断言）；ruff F/E9 干净；孤儿 0。

## v3.6.112（2026-10-29）

- **接上付费生成类官方工具（封装 ≠ 自动跑）**（用户：「接」）。
  - `arcreel_tools.py` 新增写命令，全部需 `--yes`：
    - `generate-assets`：`--type` / `--names`（逗号分隔，需配 type）/ `--all` / `--episode-id`。
    - `generate-storyboards`：`--script` 或 `--episode-id`，可选 `--unit-ids`。
    - `generate-videos`：`--episode-id`（整集）/ `--unit-ids`（selected）/ `--target-scope all`；`--force` 只允许点名单元；`--confirmed-durations` 原样透传报价确认。
    - `generate-grid`：默认 `list_only=true`（只预览规划、不入队），`--apply` 才付费生成。
    - `split-grids`：`--grid-ids`，只在用户审阅联合图并明确同意后调用。
    - `edit-images`：`--resource-type` + `--edits-file`（[{id, instruction}]）；storyboard 自动带 `script_file`。
    - `generate_narration_audio` 按云端 TTS 红线**不接**。
  - `pipeline-sop.md`：资产/分镜/视频段补提交命令；新增「局部改图」「宫格」两节；视频段写明先 `preview-videos` 报价、再带 `confirmed_request_durations` 正式提交。
  - 测试 75 项全过（新增 7 项生成工具映射）；ruff F/E9 干净；孤儿 0。

## v3.6.111（2026-10-29）

- **补齐第一档官方能力 + cut_map 改读官方时间线**（用户：「听你的改」）。
  - `arcreel_tools.py` 新增只读：`source-files`（list_source_files）、`project`（get_project_content）、`batch`（get_generation_batch）。
  - 新增写命令（需 `--yes`）：`patch-script`（patch_episode_script，透传 operations + base revision，整批原子、revision 冲突拒绝）、`patch-meta`（patch_episode_meta，目前 title）、`edit-source`（edit_source_text，text / replacements + revision）、`cancel-batch`（cancel_generation_batch）。
  - 新增 `timeline_to_cut_map.py`（只读）：调 `read_timeline`，按播放顺序把 clips 摊平成 `audit_episode_cut` 认识的 cut_map；同一 unit 相邻多段合并，不相邻 → FAIL；`--ledger` 对账缺镜/多镜/顺序；`--input` 支持离线复盘。成片交付前的 cut_map 必须用它，不再用账本另算。
  - `pipeline-sop.md` 交付段加「2.5 从官方时间线生成 cut_map」；剧本段改为「投递后改台词/提示词走 `patch-script`，不直写剧本文件」；镜头账本段注明 `build_cut_plan.py` 的 cut_map 只用于生成前计划版自检。
  - 测试 68 项全过（新增 `arcreel_tools` 5 项、`timeline_to_cut_map` 5 项）；ruff F/E9 干净；孤儿 0。

## v3.6.110（2026-10-29）

- **接上 ArcReel 官方能力（不再自己造轮子）**（用户：「继续下个阶段，全部改完来 要契合上ArcReel」）。
  - 新增 `arcreel_tools.py`：官方 MCP 工具薄封装，只转发不加工。
    - 只读：`projects` / `caps` / `files` / `read-file` / `source` / `script` / `script-plan` / `pending-assets` / `prompt-preview` / `timelines` / `timeline` / `revisions` / `bgm`。
    - 预检：`preview-videos` 调 `generate_videos(preview=true)`，返回逐 unit 的 generate/reuse/blocked、编排时长、档位与费用，不入队不收费。
    - 写（必须 `--yes`）：`create-timeline` / `edit-timeline` / `render` / `jianying` / `restore` / `rename-timeline` / `rename-asset` / `merge-asset`（默认 `dry_run=true`，`--apply` 才执行）/ `patch-project`。
    - `render` 默认 `burn_subtitles=false`（符合「不烧字幕」交付偏好）。
  - 新增 `review_footage.py`：调 `inspect_video_units`，输出「单元 × 版本 × 时长 × 镜头 × CUT/BLACK/FREEZE × 版本候选」，保存联系表路径与 `build/footage_review.json`；BLACK/FREEZE 默认 WARN，`--strict` 才 FAIL；支持 `E1S01-E1S08` / `E1U1-E1U3` 范围与 `--input` 离线复盘。
  - `plan_shots` 的生成时长下限改为先跑 `arcreel_tools.py caps` 取 `duration_constraints.allowed[0]`，不再写死 4s。
  - `pipeline-sop.md` 视频段加 `preview-videos`（批量前报价+准入）、`review_footage`（替换自己抽帧）；交付段改为官方时间线链路（`create-timeline` → `timeline` → `edit-timeline` → `render` → `jianying`，回滚 `revisions` / `restore`）；资产段先用 `pending-assets` 问服务器。
  - 测试 59 项全过（新增 `review_footage` 4 项、`arcreel_tools` 7 项）；ruff F/E9 干净；实测 `caps` / `pending-assets` / `timelines` / `review_footage` 正常。

## v3.6.109（2026-10-29）

- **工作流总账化 + 删除第二本账**（用户：「只要能把视频跑通」「加了什么要被删掉」）。
  - 新增 `workflow_status.py`（只读）：调 `get_workflow_plan` → 落盘 `build/workflow_plan.json` → 打印 `status.operations`（admitted/refused/not_applicable）、`steps[].state`、`next_action`（type/args/requested_ids/requires_confirmation）、`blockers`；读 `build/workflow_skips.json`，把「计划要做但本地用编译产物替代」的步骤标成「本地替代」并打印原因，不伪装完成；`blockers` 非空 exit 1，RPC/输入/结构错误 exit 2。
  - `pipeline-sop.md` 降级为**动作说明书**：顶部声明唯一状态机是 `get_workflow_plan`，文中的 ⓪–⑨ 只是「计划指到这个动作时怎么做」，不再声称执行顺序；补 `workflow_skips.json` 示例；删除 `build/audio_mix.json` 契约。
  - `run_gates.py` 降级为**体检工具**：文件头与运行时输出都写明「只跑检查，不代表流程顺序；顺序以 get_workflow_plan 为准」。
  - **删除** `audit_native_audio.py`、其 4 条测试、`run_gates` 的 `native_audio` 闸门与 FIX hint；音频版本/音色以 ArcReel audio versions / speech composition 为唯一账本。
  - `audit_audio_timing.py` 删除 `--strict-voice-binding`、`--project-json` 与音色绑定检查（含 2 条测试），只保留台词/TTS 时长、跨镜断句、BGM 覆盖、长静默。
  - `check_project_profile.check_project_json` 只查 ArcReel 不管的 `style` 为空与 `grid_storyboard` 未豁免；`content_mode` / `generation_mode` / `aspect_ratio` / `episodes` 交还 ArcReel schema，避免两套账。
  - 回归：删 6 条测试后全量 unittest 通过；umbrella `run_gates --stage compile` 14 PASS / 0 FAIL / 1 N/A。

## v3.6.108（2026-10-29）

- **三个新硬闸门（历史缺口收口）**。
  - `audit_asset_layout.py`：复用 `audit_reference_opening` 的多格拼图检测；`scenes/`/`props/` 多格 → FAIL，`characters/` 默认放行；支持 `--allow-multi-panel` / `--waive`；接 `run_gates` generate（generate_storyboards 之前）。
  - `audit_asset_names.py`：场景名包含角色名 → FAIL；reference_video 的 `<d>` 台词花括号里出现已登记资产名 → FAIL；storyboard 台词只 WARN；接 `run_gates` compile。
  - `audit_native_audio.py`：新增 `build/audio_mix.json` 契约（`source_volume` / `vocals_removed` / `ambience_required` / `ambience_track` / `ambience_kept`）；TTS 项目原声未去人声、环境音轨缺失或平均 ≤ −35 dB、原声全静音且无环境音 → FAIL；接 `run_gates` deliver。（**v3.6.109 已删除**：第二本音频账，改由 ArcReel audio versions 负责。）
  - 回归测试 54 项；umbrella compile 14 PASS / 1 N/A，generate/deliver 新闸门均 PASS。

## v3.6.107（2026-10-29）

- **历史项目经验回填**（用户要求读所有历史项目，找「本该升级没升」的点）。
  - `check_project_profile.py` 新增 `project.json` 一致性：`style` 为空、`content_mode`/`generation_mode`/`aspect_ratio` 与画像冲突、`grid_storyboard=true` 没写 `grid_storyboard_allowed`、`episodes` 为空 → FAIL；优先读 ArcReel 项目根，避免把 `build/project.json` 当正式项目元数据。
  - `audit_artifacts.py` 资产风格块从「有 Style: 字样」改为「Style: 后必须有内容」，空风格块不再放行。
  - `audit_audio_timing.py` 新增 `--strict-voice-binding`；TTS 项目的说话人没有 `character_voice_binding` → FAIL；`run_gates` 自动传 `--project-json` 并按画像开启严格模式。（**v3.6.109 已删除**：音色绑定交还 ArcReel speech composition。）
  - `pipeline-sop.md` 补批量前 1 条端到端验证、环境音独立可听、TTS 音色绑定三条纪律。
  - 回归测试 45 项；umbrella plan 0 FAIL / 1 WARN，compile 13 PASS / 1 N/A。

## v3.6.106（2026-10-29）

- **主体闸门补失败关闭**（用户追问「保证下次不会再出现吗」后自查发现的漏洞）。
  - speaker 镜：账本 `speaker` 不在本镜人物、或 `action` 第一个名字不是 speaker → FAIL，不再静默回退到别人。
  - reaction 镜：支持生产稿 `exec.focus：C1 角色` 显式指定主体；未给 focus 才按 action 第一个名字推断（双人动作可能推错，已在 SOP 建议写 focus）。
  - `audit_prompt_subject.py` 新增长负向词检查：`video_prompt` 出现「字幕，汉字，数字」等 → FAIL。
  - 修复 `_ab_switch.py`：默认使用修复版 `A_fixed` / `B_fixed`，B 自动映射 `E1Sxx → E2Sxx`，避免误切回旧提示词。
  - 回归测试增至 **39 项**。

## v3.6.105（2026-10-29）

- **提示词主体绑定 + 资产细节误报修复**（真实事故：umbrella E1S01/S02 特写拍错人；手写 B 版烧字）。
  - `compile_prompts.py` 按镜头账本 `type/speaker` 绑定 `image_prompt` 主体：speaker 先写说话人、reaction 先写反应人、insert 明确空镜；不再把通用 `subject` 原样当画面主体。
  - 新增 `audit_prompt_subject.py`：主体顺序、同场景相邻提示词逐字相同、`image_prompt` 文字抑制三项硬闸门；接入 `run_gates` compile。
  - `audit_artifacts.py` 资产细节词表补充人物/服装/体貌词（身高、发型、脸型、风衣、衬衫、皮鞋等），避免详细角色卡被误判「细节不足」。
  - 回归测试增至 **35 项**；umbrella 旧提示词 32 项 FAIL，修复后 0 FAIL，compile 13 PASS / 1 N/A。

## v3.6.104（2026-10-29）

- **封死「手写提示词」路线**（用户：「严格走流程，不要手写提示词豁免路线，把这条路封了」）。
  - 新增 `check_production_draft.py`：新项目必须有导演生产稿（总账/锚/走表/逐镜 exec/词库对齐），镜数须与镜头账本一致。
  - 新增 `audit_prompt_provenance.py`：`prompts.json` 必须带 `compile_prompts` 生成的 `prompts_provenance.json`；手写、hash 变化、legacy 标记、`anchor_style != plain` 全部 FAIL。
  - `compile_prompts.py` 自动写来源指纹（生产稿/账本/提示词三方 sha256）；默认把 `@[角色]` 转纯名字；`--skip-template-check` 必须同时 `--legacy`。
  - `run_gates.py` 的 compile 阶段加入 `production_draft`、`prompt_provenance` 两道闸门，二者在 B 模式缺输入即 FAIL；同时按 `generation_mode` 隔离只属于 reference_video 的 H3/参考类闸门。
  - `audit_artifacts.py` 修 4.0 秒被判非整数导致总时长 0 的 bug；支持 `--shot-ledger` 用成片时长判断节奏。
  - 回归测试增至 **29 项**，包含「手写 prompts 必须被拒」。

## v3.6.103（2026-10-29）

- **流程闸门收口：从「建议」变成「失败关闭」**（用户：「你帮我补充完善，修改bug」「再细细检查下」）。
  - `audit_pipeline_counts` 下游缺文件/JSON 损坏默认 FAIL；只有 `--allow-missing`（run_gates A 模式）跳过「尚未生成」。
  - `plan_shots.py` 重写：`--rhythm-plan` 必填，内部重跑配方审计、核对场次 id；删除不可达的旧 `--tier/--production-profile` 倒推算法。
  - `audit_shot_plan` / `audit_shot_intent` / `audit_production_profile` 的输入读取失败改 FAIL。
- **节奏配方算法修正**：固定 10 秒窗（含末尾残窗，跨边界镜头计入两侧）；fast 完整窗各需 reaction+insert，残窗至少一个非说话人；standard 合计 ≥1；密度/配比越上限改 FAIL。
- **闸门编排**：`pipeline_counts` 加入 reference_video N/A；`fidelity` / `episode_cut` 前移到 compile；`episode_cut_media` 留 deliver；接入 `letterbox_storyboard` / `letterbox_video`（只查 versions 当前版本）；补齐 `--strict-reference`、`--prompts`、`--target`、`--intents`。
- **双时长契约**：`duration_seconds`=成片目标，`generation_duration_seconds`=生成素材；`compile_script_plan --shot-ledger` 读后者；`audit_pipeline_counts` 核对一致。
- **新增 `build_cut_plan.py`**：镜头账本 → `cut_map.json` + `apply_timeline` 设计稿；`episode_cut` / `episode_cut_media` 必须带 cut_map。
- **参考图预算改口径**：`audit_reference_budget` / `pre_storyboard_gate` 支持 `--intents`，按 `reference_plan.refs` 计数；纯名字提示词不再靠 `@[角色]` 猜数量。
- **文档清账**：`pipeline-sop.md` 唯一执行 SOP；`workflow-overview.md` 降为背景；BGM 统一默认不加；镜头数真相源统一为 `rhythm_plan`；孤儿脚本与死链清零。
- **测试**：新增 `tests/test_pipeline_gates.py`，21 项纯 JSON 回归，不生成媒体。

## v3.6.101（2026-10-23）

- **字幕闸门修误报：ROI 上边界被截断的大白块**。E1U06 尾帧（12.25/13.25 s）被判 FAIL，
  抽帧核对是底部透明塑料盒/货架的白色边缘：3 块都 `y≈0`（被字幕带上边界截断）、
  高度 62–65 px 天然一致、字底齐平、`dark_ratio 0.278`，凑成一行“字”。
  - 判据：`y <= 1 且 bh >= 24` 的组件视为画面内容，不参与字形统计。
  - 回归：triptych 9/9 PASS（E1U06 max_px 6970→3699）；
    已知烧字样片仍 FAIL —— business-reversal-strict E1U05/E1U06、reborn-revenge-v4 E1S18/E1S19。
  - 教训：贴着 ROI 边界的连通域是“被裁断的物体”，不是完整字形；字幕在带内永远完整。

## v3.6.100（2026-10-23）

- **开头闸门补“多格拼图”检测**。E1U04 新版 0–2.2 秒整段是 `scenes/水果摊.png` 的 2×2 四视图：
  H3 在多镜契约下把场景参考板当成了 `[Shot 1]`，2.25 秒才切实拍。
  - 旧闸门只查近白低饱和（这张暖色实拍拼图峰值仅 4%），抓不到，属盲区。
  - 新检测：在中心/三分位找**贯穿全幅的强拼缝**，并要求拼缝本身是**窄而均匀的线**；
    开头 1 秒内命中 ≥2 帧即 FAIL。
  - 回归：E1U04 命中 5 帧 FAIL；同项目其余 8 条 0 命中 PASS；
    business-reversal-strict 的 E1U01 仍按白底 48% FAIL（老逻辑不受影响）。
- 判定只读，不改视频；输出里新增 `grid_frames / grid_fail / grid_detail`。

## v3.6.99（2026-10-23）

- **H3 官方契约七项落地**（用户：「你把这些全改了呀」）。核心依据是 H3 自己的提示词规范
  （`<WANGP_ROOT>\models\minimax_h3\prompt_enhancer.py`）：`[Shot 1]` 不带时间码，后续镜
  `[Shot N] At MM:SS.mmm` 严格递增；**speaker ID `(Sx)` 全时间线稳定**；一句台词跨切点
  时在**两个连接点**都写 `<scenetrans>`；台词只在 `<d>[Language] …</d>` 里。
- 新增 `scripts/compile_h3_prompt.py`（镜头表 → ArcReel 契约文本）：
  - `【镜头N|时长】` 由 `build/shot_design_v2.json` 的 `shots[]` 生成，不再手写；
  - `CAST: @[角色]=(S1)…` 按正文首次出现顺序编号，跨镜稳定；
  - 一句台词没说完就切镜（行尾不是句末标点）→ 自动在镜尾/下一镜镜首写 `<scenetrans>`，
    中间隔着的反应镜也一路标到同一说话人再开口；
  - 镜头时长合计 > unit 时长时按比例压缩（最后一镜不能落在视频长度之外）；
  - 删掉“同镜说话人又写闭嘴沉默”的矛盾句；
  - 旧散文 unit（无【镜头N】）跳过并提示，不中断整批。
- `audit_h3_prompt.py` 扩为七项：镜头序号连续、每镜带时长、时长合计与 unit 一致、
  每镜开头有［景别 + 运镜/static］、CAST 与 `(Sx)` 一一对应且说话人齐全、CAST 角色有 `@[]` 引用；
  新增 `--rendered`：模拟 ArcReel 三段论后真跑 shim `render_official_ref`，查
  `<d>` 外无中文、`[Shot N] At MM:SS.mmm` 递增、同一 `<Subject N>` 只有一个 speaker ID、每镜有镜头语言。
- shim：`<scenetrans>` 位置归位（镜尾标记移到台词之后、镜首标记留在台词之前）；
  英文画面描述句尾补句号，避免和台词黏成一句。
- `audit_h3_prompt --design`：核对正文与镜头表是否分叉（镜头数、台词内容）；旧散文 unit 只
  WARN“尚未编译”，不假装通过。`run_videos` 提交前也会带上镜头表检查。
- `audit_shot_rhythm`：没有 `shots[]` 时从正文 `【镜头N|时长】` 还原镜头结构，并优先读
  `build/shot_design_v2.json`。修前 `run_gates` 把已拆好的 6–8 镜 unit 全判成“一镜到底 13s”；
  修后 9/9 PASS。
- `run_gates`：reference_video 分支把 `reference_budget / video_risks / production_profile`
  归为 N/A（它们读的是分镜流水线的 prompts.json / shot_ledger），B 模式不再因缺这些输入报 FAIL。
- `audit_h3_prompt` 的说话人绑定改为**按镜检查**：同镜里会开口的角色不算听众，
  镜头句只要求真正的旁听者闭嘴。旧逻辑跨镜取句子窗口，会把下一镜的镜头句算到上一句台词头上（实测误报）。
- `audit_reference_cut` 支持项目级 `speech_rate_chars_per_sec`（默认仍 4.0），
  快语速项目不必改全局阈值；本项目按 5.0 字/秒核对。
- 实测：E1U03–E1U06 编译 + `--rendered` 全 PASS（0 FAIL）；E1U06 12s 长镜在 14s unit 内
  按“宁短不拉伸”保留留白。

## v3.6.98（2026-10-23）

- **重读之前投喂的案例语料，修正“角度轮换”口径**（用户：「我说的是我投喂给你的那些案例，别总单单研究这个」）。
  - 统计范围：`<LIBLIB_EXPORT>\top200`，**291 个画布 / 11,003 条视频提示词**。
  - 机位词频（含该词案例数）：特写 218、全景/远景 208、近景 202、中景 196、侧脸 192、
    手持 184、跟拍 167、环绕 165、俯拍 161、仰拍 156、摇移 163、**固定机位仅 143**、
    过肩 117、正反打 69；“插入镜”作为词只出现 17 个案例（多数写“手部/道具/屏幕特写”）。
  - 结论：旧案例不是“每 3 镜轮换”，而是**两种拍法并存**：
    A 分段多镜（按时间写 3–4 段，每段一个景别 + 一个运镜，段间硬切）；
    B 一镜内运镜（不切，靠推/拉/摇/移/环绕完成景别与角度变化，用于情绪/产品/氛围）。
    动（手持/跟拍/环绕/推拉/摇移）多于静；过肩/正反打只在双人对话场景用；
    允许 8.4/11.5/11.9s 的对话长镜。已写进 `shot-rhythm.md §3.1-B / §3.1-B.1`，
    含《GAEA》《三角洲》《古人开麦》《手表 TVC》《J-01》五条原句序列。
  - 闸门修正：`fast` 档目标仍 2–4s，但单镜硬上限改为 **8s**（>4.5s 只 WARN）；
    删除“景别少于 3 种”的机械配额警告，保留“连续同景别+同角度”检查。
  - 修法记录：先读 291 个旧案例的统计，再读用户这一条 34 镜案例；不再只凭单条视频发明规则。

## v3.6.97（2026-10-23）

- **修「声音对了、人物又乱了」**（用户：「怎么能同时出现房东」「把该的写进 skill」）。
  - 症状：E1U03 前景一个房东，背景又站了一个房东；画面人数 = 3，剧本只有 2 人。
  - 根因：为治「念分镜说明」删掉中文画面散文时，把「不要画参考图多视图 / 不要复制人」也一起删了；
    房东设定图是三视图，模型照着多画了一个。
  - 修法：shim 固定追加英文身份护栏（只允许已定义角色、每人一次、禁止复制/路人/把设定图画进画面）；
    每镜用服装锚点绑定（浅蓝衬衫=房东，深绿工装=老陈）；听者逐镜写 `stands silent, lips closed`。
  - 新增 `scripts/audit_character_count.py`：按出场角色数逐帧数人脸，超过即 FAIL；接进 `run_gates.py` deliver。
    ⚠️ 侧脸/背身会漏检（实测背景复制人 YuNet 没抓到），必须同时人工看联络表。
  - 新增「提示词/shim 改动后五项回归」：转写只剩台词 / 无烧字幕 / 无开头闪帧 / 画面人数正确 / 有切镜；
    少一项不算过。写进 `reference-video-mode.md` 规则 7 与 `qc.md` 成片清单。
  - `audit_h3_prompt.py` 支持英文静默/景别标记（silent / lips closed / close-up），多镜英文提示也能过契约。
  - **多镜容器实测有效**：E1U03 写 6 个 `【镜头N】`，实际产生 5 个硬切（2.42/3.04/2.21/4.54/1.46s），
    切点与提示词分段基本对应；比拆 6 条独立 unit 省约 5 倍生成时间。

## v3.6.96（2026-10-23）

- **补「案例吸收」闭环**（用户：「我发给你这么多案例，这么多 skill 没这些说明的吗」「缺什么就补什么」）。
  - 新增 `references/case-intake.md`：量化 → 对照已有校准 → 归因到具体层 → 落成闸门；
    单条案例不许改全局阈值；验收标准是「旧项目能被新闸门复现问题」。
  - 新增 `scripts/analyze_reference_video.py`：ffmpeg 切镜点、逐镜时长、中位/≤2.5s 占比、
    每 100s 镜头数、YuNet 有脸/无脸镜头、中点帧联络表、建议 preset；可选 Whisper 分段。
    实测用户案例：106.4s / 34 镜 / 中位 1.92s / 32 镜每 100s / 无脸 56% → 建议 `fast`。
  - `rhythm_preset` 写进「建项目六项必设」；`reference-video-mode.md` 增加指向；
    `shot-rhythm.md` 补 `shots[]` 计划格式。
  - **回读旧案例后发现口径错误**：40 案例的「短剧中位 12s」只是案例级节点中位；
    同一批语料的全量是 298 案例 n=11614 **中位 6s**，50 案例节点 **众数 5s（402 个）**，12s 仅 62 个。
    已在 `shot-rhythm.md` / `shot-continuity.md` / `production-profiles.md` / `case-intake.md`
    标明「生成节点 vs 成片切镜」，不再把 12s 当通用默认。
  - 案例音频对齐：69 个语音段，中位 1.12s / 6 字，100% ≤2s；56% 镜头无脸（插入/反应为主），
    并补了 L-cut / J-cut 声音跨镜规则。
  - 静态检查：compileall + ruff F/E9 全过；`run_gates --list` 可见 `shot_rhythm`。

## v3.6.95（2026-10-23）

- **补「镜头节奏 / 切镜密度」这一层**（用户：「一镜到底太长了，需要分镜」「怎么优化到 skill 里」）。
  - 旧文档只有 LibTV 50 案例一组校准（短剧中位 12s/镜），导致 13s unit 被当成正常；
    用户提供的第二组案例是 106.4s / **34 镜 / 中位 1.93s / 22 镜 ≤2.5s**，完全不同的快切档。
  - 新增 `references/shot-rhythm.md`：两档校准、`fast/standard/drama` 三档 preset、
    说话/反应/插入 4:3:3 配方、13s 拆 8 镜的样例、ArcReel「4s 生成 + 剪辑裁到 2–4s」落地方式。
  - 新增 `scripts/audit_shot_rhythm.py` 硬闸门：unit 超 preset 上限、shots 数不足、
    单镜过长、整段没有反应/插入镜 → FAIL；接进 `run_gates.py` compile 阶段。
  - `shot-continuity.md §3.7` 补充第二组校准，明确两档不能混用。

## v3.6.94（2026-10-23）

- **修“模型把分镜说明念成台词”**（用户：「读取下视频的文案…你就知道哪里有问题」）。
  - 症状：9 条里 7 条实录多出「白天/傍晚/深夜/清晨」「这段镜头对着脸」「不说话，嘴唇闭合」等分镜用语。
  - 根因：v3.6.93 的 `render_official_ref` 把中文画面散文原样放进 `summary` 和 `detailed_description`；
    H3 把 `<d>` 之外的整段中文都当台词念。旧对白闸门只算召回，多念不报错。
  - 修法：shim 只下发英文画面模板 + 按顺序排好的 `<d>[Chinese] 台词</d>`，中文说明不再进模型。
  - 闸门：`audit_reference_dialogue.py` 新增 `extra_ratio`（默认 >0.45 FAIL）与分镜用语/场次词检测；
    回归旧转写：E1U01/U02 PASS，其余 7 条全 FAIL。
  - shim 改完必须重启才生效。

## v3.6.93（2026-10-23）

- **画面字幕根治：改走 H3 官方 Ref2VA 六段式 + `<d>`**（用户：「那就改最高的」）。
  - 依据：H3 官方提示词指南把对白定义为 `<d>[语言] …</d>` 的“语音”，屏幕文字是另一类；
    WanGP issue #1631 证实蒸馏模型 CFG=1、负向提示词无效，正向点名“字幕/文字”反而会诱导。
  - shim 新增 `render_official_ref()`：ArcReel 的参考生视频 prompt 自动转成
    `subject_definitions / summary / retention_analysis / detailed_description / overall_soundscape / non_diegetic_music`，
    台词统一 `<Subject N> says (Sx) <d>[Chinese] …</d>`，并剥掉声音特征声明行。
  - 实测：4s 英文正文、4s 中文正文、13s E1U02（5 句、3 角色、4 参考图）全部
    **字幕 0 命中、原生对白召回 94–96%**。
  - 正向提示词不再写“不出现文字/字幕/招牌…”；`audit_h3_prompt.py` 改成：出现这些词直接 FAIL。
  - 仍未解决：官方指南没有“字幕开关”；NAG（注意力层负向）是理论上的彻底方案，暂未改模型代码。

## v3.6.92（2026-10-22）

- **台词改回 ArcReel 原生记号，适配下沉到 shim**（用户：「你要契合到 ArcReel 里」）：
  - 脚本正文用 `@[角色]{台词}`，ArcReel 的「台词」栏 / utterances / TTS/字幕元数据都能解析到。
  - `arcreel-h3-shim/shim.py` 的 `sanitize_prompt` 不再输出 `<d>[Chinese]…</d>`，改为纯散文
    `<角色>说：台词`；本地 H3 不烧字幕，ArcReel 元数据不丢。storyboard Dialogue 分支同步。
  - `audit_h3_prompt.py` 允许脚本里的原生记号，分析时先展开成散文；只拦裸 `{画外音}` 与 `<d>`。
  - `check_video_risks.py` 不再把 `@[角色]{台词}` 标高危，只标裸花括号。
  - 9 个 unit 已转原生记号，契约检查全 PASS。
  - ⚠️ shim 是常驻进程，改完必须重启（`start-shim.bat`）才生效；未重启时原生记号会被旧逻辑转成 `<d>`。

## v3.6.91（2026-10-22）

- **修闸门交接漏洞**（E1U02 两个老陈）：`audit_identity_locks.py` 对 reference_video 直接 N/A，
  并称“锚点由 audit_reference_units 检查”；但后者只查“写了 @ 的名字是否登记”，
  **不查“每个出场角色是否都写了 @”**。结果 E1U02 漏了 `@[房东]`，房东没有参考图，
  模型用老陈的脸补位，画面出现两个一样的人；小李也被换成老陈的军绿外套。
- 修法（一处收口，不写第二套逻辑）：
  - `audit_h3_prompt.py` 新增硬规则：正文出现的角色必须有 `@[角色名]`，缺一个 FAIL；
    多人同框再加服装锚点（颜色+服装）。
  - `audit_identity_locks.py` 的 N/A 文案改为指向 `audit_h3_prompt.py`，不再误导。
  - `run_gates.py` 新增 `h3_prompt` 闸门（compile 阶段），reference_video 必跑；
    `run_videos.py` 提交前同样强制跑，FAIL 返回 1。
  - `qc.md §7.3` 与 `reference-video-mode.md §八-B.9` 同步写明分工。
- 回归：9 个 unit 全 PASS；旧 E1U02 正文会被判“房东无 @ 引用”。

## v3.6.90（2026-10-22）

- **新增 H3 提示词契约闸门**：`scripts/audit_h3_prompt.py`，生成前逐句检查，不再等 63 分钟出片才发现。
  - 必需块：结尾冻结负向句（`画面中不出现任何文字…所有牌子必须是空白木板`）。
  - 禁止项：花括号台词、`<d>`/`(Sx)`、负向句逐个点名“垃圾桶/墙面/门牌/包装”并要求无字。
  - 说话人绑定：每条「X 说/问：」的同一窗口内，其他出场角色必须被点名
    「不说话/嘴唇闭合/侧身/背对/说完」；多角色 unit 无镜头指向 → WARN。
  - 主语识别会跳过「看向/对着/跟」后面的宾语，避免把「看向房东，说」判成房东说的。
  - 回归：当前 v4 正文 PASS；v3 旧正文 FAIL 3 条（第 2/3/4 句）+ 镜头 WARN，正好命中 v3 实际口型错位。
- 背景：v2 烧字幕、v3 口型错位，两次都是改提示词后直接开长生成；根因是**提示词没有契约、验证放在最贵的一端**。
  纪律：冻结块（负向句、开头防闪帧句）不随手改；改提示词先跑契约闸门，再决定是否用短样验证。

## v3.6.89（2026-10-22）

- **字幕闸门补漏（reversal-triptych E1U01 v2 实测）**：默认阈值 `min_components=12` 只抓得到长字幕，
  2.5–12.5 秒的 3–8 字字幕只报了 4 帧，实际 17 帧带字。
  - `audit_video_subtitles.py` 改为两条证据任一成立即 FAIL：
    ① 同一行字底齐平（`baseline_std ≤ 8px`）+ 水平居中 → 抓短字幕；
    ② 长行（≥6 块）且白字外圈黑描边占比 ≥0.55 → 抓淡入/滚入的长字幕。
  - 回归：v1 干净片 / business-reversal 15s / 4s 测试片 / clean_visual 全 0 误报；
    v2 烧字片 15 帧、旧 burned 样本 21 帧命中。白墙剥落、白柜门不再误判。
  - CLI 默认改 `--min-components 3 --min-pixels 1500`，并新增 `--max-baseline-std` / `--min-outline`；
    不再需要手工加 `--min-components 2 --min-pixels 800`。
- **H3 负向约束新坑**：在同一镜头、同一参考图下，v1 结尾停在「所有牌子必须是空白木板，不得出现汉字、数字、字母或图案」→ 全程零字幕；
  v2 追加「垃圾桶、墙面、门牌和包装也必须是纯色无字」→ 每句台词都烧成画面字幕，且台词烧到错的人脸上。
  → `reference-video-mode.md §八-B.8`：负向句只写一句，不逐个点名“哪些表面必须无字”；场景里的桶/门牌用画面动作绕开。
- 接线：`SKILL.md` 画面字幕条目与 `reference-video-mode.md §八-B.2 / .4` 同步更新。

## v3.6.88（2026-10-22）

- 从 `drama-skills` v0.9.2（commit `fdb7b7c`）增量吸收三条规则，按 ArcReel 改写，不新增整文件：
  ① `asset-card-style.md §六-C`：身份 vs 变体决策表（`reuse / new_variant / new_asset / unresolved`），补 v4 错人/资产膨胀。
  ② `reference-video-mode.md §八-B.7`：H3 说话人绑定与口型归属（纯散文写法，不用 `<d>` / `(S1)`）。
  ③ `shot-continuity.md §2.1`：地点方位用锚点写，不写裸「左/右」。
- 接线：SKILL.md 资产闸门、参考表三行、`vendor/PROVENANCE.md`。
- 未采纳：上游 `<d>` / `(S1)` 语法（本地 H3 烧画面）、4.1 字/秒（本地实测 6.5）、六段 full-reference 结构（ArcReel 自己编译）。

## v3.6.87（2026-10-22）

- `run_gates.py` 新增 **FAIL 失败归因**：每道闸带 `fix` 提示（上游内容 / 编译 / 生成输入 / 重生成 / 剪辑 / 人工），FAIL 时在终端打印「↳ 修哪层」，并写进 `--json` 与 `--emit-md` 的「FAIL 详情」。
- 缺输入 / 缺人工 review 单独给归因，不套用脚本自身的 `fix`。
- **不改变任何 PASS/FAIL 判定与退出码**；归因只是建议，拿不准时不给。
- 静态扫底：compileall 0、ruff F/E9 0。

## v3.6.86（2026-10-22）

- 修文档与事实偏差：`run_gates.py` 实际是 **28 道自动闸门 + 4 项人工验收**，文档仍写 22 道；改为「以 `--list` 为准」并更新当前数量。
- 可移植性：`run_gates.py` / `audit_asset_review.py` 的 `DEFAULT_ARCREEL_ROOT` 支持 `ARCREEL_PROJECTS_ROOT`；`separate_vocals.py` 的候选解释器支持 `WANGP_PYTHON` 覆盖。
- 静态扫底：compileall 0、ruff F/E9 0、孤儿 0、顶层参考死链 0、重复标题 0。

## v3.6.85（2026-10-22）

- 修 v3.6.84 的两处内在冲突：①「按镜逐条报状态」改为「每批结束或状态变化时汇总」，避免和「不要每轮刷屏」打架；②「三条纪律·收工」补上验收报告，规则真正接进收工动作。
- `references/qc.md` §四 增加「交付验收报告」小节，与 SKILL.md ⑧ 对齐。
- 修 `qc.md` 两处重复编号：第二个 `## 六` → `## 六-B`，第二个 `### 7.8` → `### 7.8-B`。

## v3.6.84（2026-10-22）

- 新增「先分清问和做」：Inquiry 只分析、不动手；Directive 才执行，一次授权不延伸到下次。
- 新增「审片/审计阶段只读」：禁止生成、写项目、改时间线、暂停、清缓存，只允许读与写 `build/` 报告。
- 新增「交付验收必须带观察证据」：Verdict / Claim / Steps / Findings；至少一条 🔍 主动复检；不许部分通过；拿不准就 FAIL。
- 新增「上下文预算」：批量审计一条 `run_gates.py` 跑完；只读可并行，写同一项目/shim 的任务绝不并行。
- 新增「阶段式进度」：开始 / 阶段切换 / 异常 / 结束各报一次。
- 依据：`claude-code/skills/verify/SKILL.md` 的运行时验收 + Gemini CLI 的 Directive/Inquiry 与委派规则；改写，不抄原文。

## v3.6.83（2026-10-22）

- 版本历史搬出主文件：`SKILL.md` 从 2294 行降到约 1520 行，历史全文存本文件。
- 新增纪律「不许预测后台任务结果」：未从 `get_generation_batch` / `versions.json` 读到 `done`，不许报「已生成 / 已完成」。
- 脚本参考表新增「脚本使用边界」：标明每个脚本不该跑的时机。
- 依据：对照 Claude Code 提示词结构，只借鉴分层与纪律模式，不抄原文。

## 历史条目（v3.6.82 及以前）
- v3.6.82 / 2026-10-22 / **新增“开头参考图闪帧”硬闸门**（E1U01 v3 实测踩到）。
  - 本地 H3 Ref2VA 偶尔把角色九宫格/资产 sheet 当成视频开头约 0.5 秒；字幕闸门只会当成“底部有字”，抓不到本质。
  - 新增 `scripts/audit_reference_opening.py`：抽开头 1 秒，算近白低饱和像素占比；峰值 ≥45% → FAIL。实测 v3 闪帧片 47.9% FAIL，4s 干净片 1.5% PASS，旧烧字片 0.6% PASS。
  - 接进 `run_gates` deliver（`reference_opening`）。
  - 生成侧对策：提示词明确“不要把参考图/九宫格/多视图排版画进视频，第一帧就是实拍画面；所有牌子必须是空白木板，不得出现汉字/数字/字母”。
- v3.6.81 / 2026-10-22 / **补齐 reference_video 的假 N/A、假 FAIL 与版本盲区**（用户：「修呀」）。
  - `run_gates.py`：reference_video 不适用改为独立 `na` 状态，汇总单列 `N/A`，不再混进 SKIP、不再在 B 模式误报“A 模式跳过”；同时修掉“无 `needs` 闸门触发 `KeyError`”的崩溃。
  - `run_videos.py`：`reference_video` 的版本记录在 `versions.json` 的 **`reference_videos` 表**（不是 `videos`）；原实现只读 `videos` → 永远 0 版本。现在读对表并优先取 `versions[-1]`，实测 E1U01=3、file=v3；只有版本表缺失时才回退文件扫描，避免重复计数和把 file 指到 v1。
  - `audit_video_subtitles.py`：扫描底部 50% + 中部带；新增“同一基线字块簇”判定（句号/逗号并入同一行），修掉“像素取 A 帧、连通域取 B 帧”拼出假 FAIL；4s 干净片 PASS、烧字旧片 FAIL。极短字幕提供严格模式 `--min-components 2 --min-pixels 800`（2 字合成字幕实测 FAIL）。
  - `run_videos.py`：`script_durations` 兼容 `units`，reference_video 的 ETA 不再按 10s/条瞎估（实测 10 条=150s）。
  - `audit_identity_locks / audit_artifacts / audit_visual_variety`：识别 `units/video_units`，reference_video 下明确 N/A 并 exit 0，不再手动跑出 9/34/2 条假 FAIL。
  - `mcp.py`：图片落盘文件名加纳秒尾数，避免同一秒多次调用互相覆盖。
  - **MCP 中文写库实测通过**：`patch_project(overview.synopsis)` 写入中文、读回逐字一致，无 `?`。顺带记踩坑 #42：overview 传 `null` 清字段会报 `internal_error`，要清空传 `""`。
- v3.6.80 / 2026-10-22 / **画面字幕根治写法已验证 + reference_video 审计补齐**（用户：「那你就全改吧」）。
  - **本地 H3 改用纯散文对白**：正文写 `角色说：台词`，不写 `@[角色]{台词}`；4s + 15s 实测原生对白完整、画面零字幕（Whisper 逐字核对）。写法与证据写进 `references/reference-video-mode.md §八-B`。
  - `audit_reference_units.py` / `audit_reference_fidelity.py` / `audit_reference_cut.py` 优先读 `script_plan` 的结构化 `dialogue: [{speaker, line}]`；容量审计支持 unit/项目级 `speech_rate_chars_per_second`（H3 实测 6.5，TTS 仍默认 4.0）。
  - 新增 `scripts/audit_reference_dialogue.py`：Whisper 转写每个 unit 音轨，与 `dialogue[]` 字符召回 ≥50% 才 PASS；补“画面没字幕但也没说话声”的盲区，接进 `run_gates` deliver。
  - `check_video_risks.py` 把花括号台词记号也标高风险；`run_videos.py` 新增 `--force`、`all_scene_ids` 支持 `video_units`、ETA 支持 `video_units`、stale 跳过给出明确提示。
  - `audit_asset_review.py` 默认签收表统一到 `build/asset_signoff.json`（兼容旧根目录）；`mcp.py` 自动把 MCP image content block 落盘，`inspect_video_units` 联系表可直接看。
- v3.6.79 / 2026-10-22 / **画面字幕零容忍 + 可执行硬闸门**（用户：「生成视频都不要画面字幕」「不是擦，不要生成就行」「保留原始说话的声音」）。
  - 新增 `scripts/audit_video_subtitles.py`：扫 `reference_videos/` 或 `videos/`，按底部字幕带白色字状连通域（数量 + 像素双阈值）检出画面字幕/对白烧字；检出 → exit 1。
  - 新增 `scripts/audit_reference_units.py`：提交前查混合台词/画外音、未登记说话人、参考图 >5、未登记资产、时长越界；接进 `run_gates` plan 阶段。
  - `run_gates.py` 对 `generation_mode=reference_video` **自动跳过 storyboard 专用闸门**（标 N/A），不再逼着造 `shot_ledger`/`shot_intents`。
  - 接线：SKILL.md 硬闸门、`run_gates.py` plan/deliver 阶段、`qc.md §四`、`production-control-loop.md §二`、`reference-video-mode.md §八-B`。
  - `check_video_risks.py`：H3 的 `<d>` / `(Sx)` 对白标签标为高风险（会烧画面字幕）。
  - 纪律：**去字幕靠改生成写法/重生成，不靠事后擦除**；**原生对白音轨必须保留**，不许用“删台词”换干净画面。
- v3.6.78 / 2026-10-21 / **把静态扫底固化成清单**（用户：「存下记忆吧，更新 skill」）。
  - 新增 `references/static-sweep.md`：F/E9、bugbear 判读、参数接线、密钥、危险写法、孤儿/死链、空转检查、可移植性；明确「不要挤牙膏式修」。
  - 接线：SOP ⑧ 质检加提示，参考表新增一行。
- v3.6.77 / 2026-10-21 / **第三轮静态扫底：最后一处密钥**（用户：「你确定吗」）。
  - `mcp.py` 里还留着同一个硬编码 token。现在改为 `ARCREEL_TOKEN` → `~/.arcreel_token` → 空；token 已迁到用户目录文件，源码零密钥（已 grep 复核）。
  - 交叉核对 22 个闸门脚本的 `required=True` 参数，`run_gates` 全部传齐。
  - 复核 bugbear 剩余 B007/B023：均为同步闭包误报或无害未用变量，不影响逻辑。
- v3.6.76 / 2026-10-21 / **第二轮静态扫底：安全 + 空转检查**（用户：「你确定吗？还有没有」）。
  - `set_end_frames.py`：**删掉硬编码 token**，改 `--token` / `ARCREEL_TOKEN` / `mcp.KEY`；缺 token 明确报错。
  - `audit_fidelity.py`：「无主台词」检查原来是空转 `continue`，改为统计并 WARN。
  - `video_versions.py` 根目录、`make_bgm.py` / `make_voice.py` 输出目录均可被环境变量覆盖。
  - 复核结果：无孤儿脚本、无未接线 reference、无 `shell=True` / `eval` / `exec` / 裸 `except`；94 条文档死链全部在 `vendor/` 上游文档，主线为 0。
  - bugbear 剩余 B904/B905/E741 为风格项，B023 为同步闭包误报，均非真 bug。
- v3.6.75 / 2026-10-21 / **全量静态扫底，一次改完**（用户：「能不能一次性解决完」）。
  - **修掉一个会崩的真 bug**：`audit_shot_intent.py` 台词密度 WARN 分支 `%` 占位符少一个参数（F507），命中即崩。
  - `check_contract.py`：汇总行「台词 N 条」原来误用说话人数，改为实际台词条数。
  - 全脚本 `ruff F/E9` 清零：删除 24 个未使用导入、3 个未使用变量。
  - `audit_asset_review.py`：覆盖 `derivatives` 衍生图；新增 `--assets-root`；证件关键词扩到护照/签证/档案/工作证等；YuNet 模型 sha256 sidecar 校验。
  - `run_gates.py`：`--assets-root` / `--project-root`；`--max-cost` / `--max-minutes` 预算闸门；历史保留最近 20 次；缓存 30 天 TTL。
  - `separate_vocals.py`：分离模型 sha256 sidecar 校验。
- v3.6.74 / 2026-10-21 / **堵掉签收绕过**（自查）。
  - `audit_asset_review.py --refresh-hashes` 原来只刷新指纹、保留 `reviewed=true`，等于换图后不用重看就能过闸；现在**指纹变化的条目自动重置为未签收**。
  - `run_gates.py` 的 `asset_review` 判存在性时同时检查 `build/` 与 `project_json_dir`，避免 project.json 不在 build 时反复初始化签收表。
- v3.6.73 / 2026-10-21 / **补降级盲区 + 卡片指纹 + 编排器历史**（用户：「还能提效的改。#5 和 #12 是真漏洞改」）。
  - `separate_vocals.py`：`center` 降级前先探测声道；单声道直接拒绝并提示换 `mute`，避免把人声和环境声一起消掉。
  - `audit_asset_review.py`：签收表新增 `card_sha256`（资产卡文字指纹）；卡片描述变了旧签收也作废；旧格式无 `card_sha256` → FAIL；`--refresh-hashes` 同时刷新图片与卡片指纹；HTML「保存到文件」在支持的浏览器里直接写盘。
  - `run_gates.py`：缓存指纹覆盖目录参数与隐式输入（`project_profile.json`/`project.json`），`asset_review` 禁止缓存；`--clear-cache` 手动失效；缺口表新增「与上次对比」（读 `gate_history.json`）；`--only` 未知 key 直接报错。
  - `erase_text.py`：新增 `--preview-only`，红框预览后不处理。
- v3.6.72 / 2026-10-21 / **补签收过期漏洞 + 编排器续跑/成本/最小集**（用户：「还会放错片 / 卡出片修 还能提效 修」）。
  - **签收绑定 sha256**：`audit_asset_review.py` 在签收表里记图片指纹；图重新生成后指纹不匹配 → 签收自动作废。旧格式（无 sha256）→ FAIL，需重签；`--refresh-hashes` 只刷指纹不改签收。
  - **人脸检测改硬失败**：YuNet 模型不可用默认 FAIL；`--allow-missing-face-model` 才降 WARN；`--no-face-check` 是显式跳过。
  - **HTML 可直接签收**：`--emit-html` 页面带勾选框和备注，点「导出」生成 `asset_signoff.json`。
  - `run_gates.py`：通过结果按输入 hash 缓存（`build/gate_cache.json`，`--no-cache` 关闭）；**缓存指纹覆盖目录参数与隐式输入**，`asset_review` 禁止缓存（签收/图片变了必须重查）；`--only` 只跑指定闸门；缺口表追加成本/耗时估算；`asset_review` 首次自动生成签收模板。
  - `erase_text.py`：支持多框、`--bottom-pct/--width-pct/--pad`、`--preview` 红框预览。
- v3.6.71 / 2026-10-21 / **补人工验收闭环 + 视觉检测 + 擦字**（用户：「会卡出片修改，还能提效修改」）。
  - `run_gates.py`：新增 `--check-reviews`，把已填的 `pixel_review_*.json` 交给 `audit_pixel_acceptance` 复核，人工验收也能 pass/fail；缺 review 在 B 模式记 FAIL。
  - `run_gates.py`：`--emit-md` 增加「镜头 × 状态」表（读 `versions.json`，列出每镜分镜图/视频版本与文件是否存在）；`--source` / `--video` / `--cut-map` 自动发现。
  - `audit_asset_review.py`：YuNet 人脸检测（道具图有人脸 = FAIL，自动下载模型）；`--emit-html` 出带缩略图核对清单。
  - 新增 `scripts/erase_text.py`：`delogo / blur / cover` 三种事后擦字方式，明确标注为最后手段。
  - `separate_vocals.py`：新增 `--fallback center|mute`，无网络/分离失败时降级；修相对路径。
- v3.6.70 / 2026-10-21 / **补掉直接影响出片的三件**（用户：「会直接影响出片全改」）。
  - `scripts/audit_asset_review.py`：资产**签收表**（每张 sheet 必须 `reviewed/identity_ok=true`）+ **证件类道具无脸契约**（归属角色 + 「不出现可辨认人脸」+ 负向词）。补 v4「身份证画成男性照」的洞。
  - `scripts/separate_vocals.py`：`audio-separator` 封装，`--video --remux` 去人声留环境声。补 H3 把台词合成进原生音轨的洞（此前只预检不解决）。
  - B 冒烟口径：`run_gates.py --stage all --emit-md` 对已有项目只跑审计、不调生成，就能出缺口表。
  - 接线：SOP ⑤-A、硬闸门、脚本参考表、`qc.md §7.4`、`run_gates` generate 阶段（`asset_review`，仅 B）。
- v3.6.69 / 2026-10-21 / **新增闸门编排器 + 缺口表**（用户：「能提效的改了」）。
  - 新增 `scripts/run_gates.py`：按 `plan / compile / generate / deliver` 串行跑 **22 道自动闸门 + 4 项人工验收**，默认遇 FAIL 停；`--list` 看清单，`--json` 给机器读。
  - **B/A 模式变成可执行**：默认 `--mode B`，缺任何输入 = FAIL；`--mode A` 才降级为 SKIP，并在报告里逐条列明「没跑的闸门」。这就是 v3.6.67 那条纪律的落地。
  - `--emit-md build/gate_report.md` 直接产出「SOP 步骤 × 状态」缺口表，不再手写。
  - 接线：SOP 硬闸门区、0-A 段、脚本参考表、`workflow-overview.md` 0-A 行。
- v3.6.68 / 2026-10-21 / **接上两个缺口**（用户：「改2.3」）。
  - `scripts/set_end_frames.py` 从孤儿脚本接进 **SOP ⑤-A**（分镜后 / 视频前，可选）与脚本参考表；`references/shot-continuity.md §3.2` 同步指向它：第 i 镜尾帧 = 第 i+1 镜分镜图，先 `--dry-run` 核对，设完 `generate_videos(force=True)` 才生效。
  - 修正参考表里 `reference-video-mode.md` 的过期结论：由「端到端仍未跑过」改为「**2026-10-17 `refvid-test` 已端到端跑通**（2 个单元 + 时间线）」。
- v3.6.67 / 2026-10-21 / **新增「默认走 B 全闸门」**（用户：「我要优化 skill 才叫你跑全流程的」「那为什么开始之前不说呢」「你不能直接 B 就行了吗」）。
  - SOP 新增「📌 默认走 B 全闸门，降级到 A 要先说」：**默认 B**；只有用户明确说返工/快出一版才降级 A，且必须说明 A 会跳过哪些检查并得到点头。缺 B 输入也不许自行降级。收工交「SOP 步骤 × 状态」缺口表并按三件套回填。
  - `references/workflow-overview.md` 十步表新增 **0-A** 行。
  - 起因：retire-marriage 第 2 集按 A 跑完，项目里从无 `shot_intents.json` / `prompts.json` / `project_profile.json`，用户误以为走了 nice-skill 全流程。
- v3.6.66 / 2026-10-21 / **把镜头衔接方法论合并进 skill**（用户：「把合并的内容修改，应用 skill 上去」）。
  - 新增 `references/shot-continuity.md`：三层（空间/动作/信息）、空间确认门（含停机规则）、镜头表（轴线侧/机位类别/注意中心/情绪烈度）、道具账本、首帧锚/首尾帧接力、正反打/反应镜/插入镜/动接动、入出点与五种切法、转场意图词表与 12 种手法库、同场景亮度/饱和/色温接镜、逐对五查、常见病、案例时长校准、来源对照。
  - 合并来源：`分镜大师`（轴线侧/机位类别/转场标点/定场/晚进早出）、`分镜导演`（空间确认门/量化构图）、`novel-storyboard`（段≤15s/2–5s 切/正反打/进场三件套/反应镜/动接动）、`short-drama-edit/cut-craft`（入出点/声音桥/转场不能替代内容）、`director-thinking`（AI 适配）、LibTV 50 案例（短剧中位 12s/镜、video->video 接续）。
  - 接线：SOP ①-B 增衔接段落与五查；⑧ 质检增「逐对五查」；`references/workflow-overview.md` 增 7-C；`references/qc.md` 增 §7.8；`references/director-thinking.md §六-B` 指向新文件；参考表新增一行。
- v3.6.65 / 2026-10-20 / **把六项半成品补成可用**（用户：「先补掉」）。
  - `recipe_suggest.py`：配方标签词表做正向最长匹配分词，新增 25 组口语同义词；修「已验证 +1」导致无关配方被推荐的 bug。
  - 配方验证自动回写：`compile_with_recipes.py` 写 `build/recipe_usage.json`；`run_videos.py` 出片成功后调用 `mark_recipe_verified`（`--no-auto-verify` 可关）。
  - `recipe_plan.py --emit-draft`：组合配方 → 生产稿骨架（recipe 行、变量待填、exec/action 占位），不再止步于表格。
  - `render_asset_card.py --project --apply`：直接写 `project.json` 的 description，先备份、只改该字段。
  - `self_test_recipes.py`：用 dummy 变量真跑 `recipe_expand`，含「镜头内部时间线」动作列同步；`--no-expand` 退回静态。
  - 新增 `scripts/estimate_cost.py`：按 script_plan + 校准文件估视频 ETA，按 `--rates` 估成本，本地默认 0。
  - 顺手修 `audit_recipe_usage.py --project` 的 `NameError`（`checked` 未定义）。
- v3.6.64 / 2026-10-20 / **补上分镜阶段闸门**（用户：「先弄后者」）。
  - 新增 `scripts/pre_storyboard_gate.py`：生成分镜前一条命令查三件事——每镜 `image_prompt.scene` 非空、参考图 ≤5、`script_plan` 的 scene_id 全部有 prompt；`--units` 只查单镜，`--json` 出报告；FAIL → exit 1。
  - 接进硬闸门清单与参考表；SOP 新增 **①-F 分镜生成前闸门**。
  - `references/workflow-overview.md` 增 10-A3；`references/production-control-loop.md` 闸门清单增「分镜生成前」行。
  - `run_videos.py` 原有的参考图预算保留不动：视频阶段仍会自动查。
- v3.6.63 / 2026-10-20 / **把剩下的 30% 接进流程**（用户：「那补齐呀」）。
  - `run_videos.py` 生成前自动跑参考图预算（每镜 ≤ 5），**只查本次 todo 镜头**，超限拒跑；`--skip-reference-budget` 可跳。
  - `audit_pixel_acceptance.py` 文字检测扩到**全画面**：底部没抓到时会再扫全部已抽帧 / 单张全图，新增 `text_like_anywhere`。
  - `recipe_suggest.py` 新增 `--project`（按已登记资产过滤）和 `--duration`（按镜头时长过滤），已验证配方 +1 分。
  - 新增 `scripts/recipe_plan.py`：组合配方展开成镜头骨架表，项目配方展开成步骤+闸门清单。
  - 新增 `scripts/render_asset_card.py`：资产配方 → `description` 草稿 / `project.json` patch。
  - 新增 `scripts/self_test_recipes.py`：配方库静态自测（占位符/引用/action 填充/status）。
  - 新增 `scripts/mark_recipe_verified.py`：真跑过之后用命令标记已验证，不再手改 JSON。
- v3.6.62 / 2026-10-20 / **补三项新能力：资产对账 + 验证状态 + 配方推荐**（用户：「加」）。
  - `audit_recipe_usage.py --project <目录>`：把 `recipe_vars` 里的角色/道具/产品与 `project.json` 实际登记表对账；不在表里 → FAIL；场景锚没匹配到已登记场景名 → WARN。
  - 新增 `references/recipe-library/recipe-status.json`：5 个已验证配方 + 其余未验证；`audit_recipes.py` 打印已验证/未验证数，`recipe_lookup.py` 每条标状态。
  - 新增 `scripts/recipe_suggest.py`：输入一句镜头意图，按标签/名称/bigram 打分，输出 Top N + 理由；默认只推可展开的原子镜头配方，`--layer combo|project|all` 可切；**不自动改稿**。
- v3.6.61 / 2026-10-20 / **修剩下的四个坑**（用户：「然后在修其他」）。
  - `recipe_none_reason` 质量下限：少于 6 字或写「无/不用/不想用/没必要」→ FAIL。
  - 配方动作时间码超过本镜时长 → FAIL（4s 镜头套 12s 配方会被拦）。
  - `recipe_lookup.py` 现在查三层（原子/组合/项目），新增 `--layer`；组合显示节拍、项目显示步骤数（原先只查 shot 文件，组合/项目查不到）。
  - `audit_pixel_acceptance.py` 新增 `--scan-fps 2`：视频全帧扫描（原先只抽 5 帧，v4 E1S19 烧字漏检）。
- v3.6.60 / 2026-10-20 / **修三个真 bug：配方审计收紧 + 分隔符 + 参考图预算**（用户：「先修」）。
  - `audit_recipe_usage.py` 只认 `shot_recipes.json` 里带 `template.action` 的镜头配方；组合/项目配方写进 `exec` → FAIL（原先审计能过、展开才失败）。
  - 用了配方但 exec 里没有 `action：` 行 → FAIL（原先会静默不展开）；同一镜多行 `recipe：` → FAIL。
  - `recipe_vars` 新增 `｜` 分隔符（旧 `；` 仍兼容）；变量值里含中文分号时必须用 `｜`，否则会被切开。
  - 新增 `scripts/audit_reference_budget.py`：每镜参考图 ≤ 5（默认从 `prompts.json` 的 `@[锚点]` 估算，也支持 `--manifest`）；超限 exit 1，接在 generate_storyboards / generate_videos 前。
  - SOP 新增 **①-E 参考图预算**；`workflow-overview` 增 10-A2。
- v3.6.59 / 2026-10-20 / **把「配方使用」变成硬规矩**（用户：「加」）。
  - 新增 `scripts/audit_recipe_usage.py`：每个镜头必须声明 `recipe：<id>` + `recipe_vars`，或 `recipe：none` + `recipe_none_reason`；缺声明 / 假 id / 缺变量 → FAIL；`--allow-missing` 只给旧稿兜底。
  - `compile_with_recipes.py` **默认先跑这道闸门**，不过直接拒编译；旧稿可显式 `--allow-missing-recipes`。
  - SOP 新增 **①-D 配方使用审计**：写逐镜 `exec` 前先 `recipe_lookup.py` 查库；不用配方必须写理由。
  - 目的：解决「有 134 个模具但换会话就忘了用」的问题——现在漏用会被脚本拦住，不再靠记性。
- v3.6.58 / 2026-10-20 / **补最后一批真缺口：108 → 134 个**（用户：「补」）。
  - 原子 +26（77 → 103）：**14 个镜头**（食物特写/运动跟拍/舞台全景/监控视角/手机自拍/访谈双机位/开箱手部/前后对比/烹饪过程/宠物视角/旅拍大景/时间冻结/屏录操作/产品对比）+ **7 个资产**（食物/发型/首饰手部/宠物/乐器/家具/妆容）+ **5 个工作流**（分屏合成/素材混剪/配音对位/批量重跑/AB选版）。
  - 组合与项目本批不增：仍为 19 / 12。
  - 当前总数：**134 = 103 原子 + 19 组合 + 12 项目**；其中原子 = 62 镜头 + 22 资产 + 1 换人 + 18 工作流。
  - 本批按用户要求**只新增、未跑实测**；验证由用户另行安排。
- v3.6.57 / 2026-10-20 / **再扩一层：76 → 108 个**（用户：先加，测试另安排）。
  - 原子 +21（56 → 77）：**10 个镜头**（门缝/窗棂窥视、桌面俯拍、镜中对话、手写/翻页、光灭/天亮、失焦眩晕、静物空镜、群众反应横移、匹配剪辑、主观记忆扭曲）+ **6 个资产**（角色年龄阶段、场景破坏前/后、道具组合套装、动物/群演、牌匾文字风险卡、车辆/建筑外景）+ **5 个工作流**（首帧锁定、尾帧锁定、负面词块、参考图权重、成片重剪返工）。
  - 组合 +7（12 → 19）：误会→解释、谈判拉扯、审问、告白/摊牌、离别、时间流逝蒙太奇、平行剪辑。
  - 项目 +4（8 → 12）：对话剧、悬疑短片、喜剧短片、恐怖/惊悚短片。
  - 本批按用户要求**只新增、不跑实测**；实际变量试填与出片验证由用户另行安排。
- v3.6.56 / 2026-10-20 / **继续扩模具：41 → 76 个**。
  - 原子配方 +24（32 → 56）：**15 个镜头**（建立镜/一镜到底/遮挡转场/产品演示/低机位脚步/多人围拢/手持跟随/门口堵截/举械指向/强忍泪水/递物伸手/雨中揭示/逆光剪影/推门进入/拔剑出鞘）+ **5 个资产**（表情表/姿态表/场景时间变体/道具状态变体/服装造型卡）+ **4 个工作流**（首尾帧接力/参考图分组/单镜返工/长镜分段）。
  - 组合配方 +7（5 → 12）：建立三镜/打脸三镜/追逐三镜/情绪递进/产品三段/回忆插叙/悬念揭示。
  - 项目配方 +4（4 → 8）：旁白解说/古风情绪片/系列短剧/音乐卡点片。
  - 全部来自 298 案例里反复出现的结构（一镜到底、物体填满画面转场、低机位脚步、产品局部→全貌→操作、肩扛手持、门口空间对峙等）。
  - 校验：**76 个配方，0 FAIL / 0 WARN**；组合引用 ID 全部存在；`shot_continuous_take` / `shot_object_transition` / `shot_product_demo` 已实填验证。
- v3.6.55 / 2026-10-20 / **配方库补全：校验 + 组合/项目配方 + 一键编译**。
  - 新增 `scripts/audit_recipes.py`：三份配方库统一自检（id 唯一 / 必填字段 / `{{}}` 空占位或未闭合 / 至少一个可用输出）；`required_assets` 按前缀匹配。当前 **41 个配方，0 FAIL / 0 WARN**。
  - 新增 `references/recipe-library/combo_recipes.json`（5 个多镜组合：开场钩子 / 三段反转 / 结尾钩子 / 对话来回 / 证据揭示）与 `project_recipes.json`（4 条整片路线：剧本驱动 / 资产驱动 / 换人片 / 15 秒 TVC）。
  - 新增 `references/recipe-library/README.md`：三层配方、查→套→展开→一键编译、schema、边界。
  - 新增 `scripts/compile_with_recipes.py`：展开配方 → 编译 script_plan → 编译 prompts 一条命令。
  - **修真实缺陷**：生产稿有「镜头内部时间线」时，`compile_prompts` 以时间线为准，原先只改 `action：` 行会被静默覆盖。`recipe_expand.py` 现在同时改写时间线「动作/画面」列；时间码对不上直接报错（实测 3–8s vs 3–6s 已拦住）。
  - 实测：retire-marriage 完整生产稿（6 镜/50s）把 E1S03 改成 `recipe：shot_over_shoulder_confrontation`，一键编译 0 FAIL；`video_prompt.action` 确认为配方动作。
- v3.6.54 / 2026-10-20 / **配方接进编译 + 扩到 32 个**。
  - 新增 `scripts/recipe_expand.py`：生产稿 exec 里写 `recipe：<id>` + `recipe_vars：k=v；…`，自动把 `action：` 替换成配方展开结果，再走原 `compile_script_plan.py` / `compile_prompts.py`。缺变量直接报错。
  - 配方从 22 扩到 **32 个**：新增 8 个镜头（正反打/主观视角/情绪爆发/沉默停顿/产品英雄/打斗/时间流逝/屏幕信息）+ 2 个工作流（对口型/音频驱动）。
  - 当前总数：**23 镜头 + 4 资产 + 1 换人 + 4 工作流 = 32 个**。
  - 实测展开：生产稿写 `recipe：shot_close_reversal`，输出 `0–3s：裴砚抬眼；3–6s：说出台词，沈昭不退`。
  - 边界：目前只展开 `action`；`scene` / `composition` 仍按原 exec 字段，配方模板里的 scene 供参考。
- v3.6.53 / 2026-10-20 / **配方库扩到 22 个**。
  - 新增 9 个镜头配方：过肩对峙 / 反应镜 / 权力机位（仰俯拍）/ 走向镜头 / 镜子倒影 / 抢夺道具 / 广角孤立 / 闪回记忆 / 结尾回眸。
  - 新增 2 个资产配方：道具四维卡 / 角色衍生卡（战损/换装/年龄）。
  - 新增 2 个工作流配方：草稿→正片 / 多版本（高风险/首尾镜）。
  - 实测：过肩对峙套入沈昭/裴砚变量，输出 `0–3s：沈昭的肩背入画…；3–6s：裴砚抬眼…`。
  - 当前总数：**15 镜头 + 4 资产 + 1 换人 + 2 工作流 = 22 个**。
- v3.6.52 / 2026-10-20 / **把 298 案例做成可套用配方库（第一版）**。
  - 新增 `references/recipe-library/shot_recipes.json`：9 个参数化配方 = 6 个镜头（开场钩子 / 近景反转 / 手部特写 / 群像后退 / 耳语威胁 / 黑屏钩子）+ 角色六维卡 + 场景五维卡 + STORM 换人模板。
  - 新增 `scripts/recipe_lookup.py`（按标签/关键词/ID 查）与 `scripts/recipe_apply.py`（填 `{{变量}}`，缺变量列清单，直接输出 prompt 片段）。
  - 实测：用 retire-marriage E1S06 的变量套 `shot_close_reversal`，直接生成 `0–4s：裴砚抬眼看向沈昭；4–12s：笑问退婚可以拿什么换，沈昭不退半步`。
  - 原则：配方是**参数化模板**，不抄案例原句；先做 9 个验证「能套」，再按复制榜扩到 20–30 个。
- v3.6.51 / 2026-10-20 / **吸收 LibTV 298 案例：复制榜为主、点赞榜为辅**。
  - 抓取 490 个公开 feed → **复制画布 Top 200 + 点赞 Top 200 的并集 = 298 个唯一案例**（291 有画布，346.6MB）；原始数据在 `<LIBLIB_EXPORT>\top200\`，元数据 `top200_meta.json` / `top200_copy_meta.json`。
  - 新增 `references/lib-tv-298-patterns.md`：工作流形状统计、复制榜 vs 点赞榜、三类可复用工作流（换人模板 / asset_driven 短片 / script_driven）、提示词增量（摄影参数块、按秒物理动作链、参考图分组）。
  - **关键修正**：298 个里 **88% 是 asset_driven（参考图驱动）**，只有 8% 是 script_driven；`reference_video` / `image_chain` 必须是一级能力，不是边缘备注。
  - `reference-video-mode.md` 新增 §六-B「换人模板（STORM 系列）」：3 节点 2 边、prompt 156–208 字；明确 **ArcReel 不是 v2v**，只能文字复述动作，不能直接继承原视频。
  - `production-profiles.md` 新增 §七-B：长提示词（中位 794 / p90 3767）、draft/超分/字幕擦除的策略位置；超分与擦除不假装本地已有。
  - **不吸收**：`{{Mixed N}}` 语法、云端模型依赖、16:9 默认、20–30s 长镜、把超分/擦除写成本地能力。
- v3.6.50 / 2026-10-19 / **角色升级：不改版式，补齐「形态/衍生」层**。
  - 现有角色 3×3（3 全身 + 6 头像）实测质量足够，信息量比 LibTV 四视图更全，**不换版式**。
  - 新增 `deploy/local-patches/guard_character_derivative.md`：本机角色衍生 guard 原写「三视图」，与 3×3 补丁不一致；已改成保持 3×3 九宫格与同一张脸，并挂进 compose。
  - `audit_asset_cards.py` 新增角色衍生审计：空描述 FAIL；与本体完全相同/看不出变化/重写完整小传 → WARN；`--require-sheet` 也查衍生图。
  - `asset-card-style.md` 新增 §六-B：本体六维 + 衍生只写相对变化；适用战损/受伤/换装/病号服/年龄形态。
  - 实测 `refvid-test` 林夏/战损：九宫格、脸、服装保持，血痕/撕裂/湿发/泥污正确落位。
- v3.6.49 / 2026-10-19 / **本机启用多视角资产版式 + 定位六视图失败原因**。
  - 通过 `deploy/local-patches/` + `docker-compose.yml` 挂载，场景改为 **2×2 四机位**、道具改为 **3×2 六视图**；角色保持 3×3。
  - 实测定位三个变量：① 9:16 画布能稳定出 3×2，16:9 会退化成 2×2；② 250+ 字长 layout 会被模型稀释成重复角度，压到 80–110 字后服从；③ 描述太薄（如「精致的礼品小盒子」）会让模型把道具名当标签画上去，完整描述 + 明确“无标记”后文字消失。
  - 对称道具（礼盒）前后左右本来就几乎一样，看起来像重复；换不对称马克杯复验，六个角度能明显区分。
  - 模板最终版：`layout_scene.md` / `guard_scene.md` / `layout_prop.md` / `guard_prop.md`；`local-patches/README.md` 已登记。
  - 结论写进 `asset-card-style.md §六`：多视图要同时满足「9:16 + 短 layout + 完整描述 + 不对称道具」，缺一项就可能看起来失败。
- v3.6.48 / 2026-10-19 / **吸收 LibTV 资产卡风格：结构化小传 + 生成前资产卡审计**。
  - 从 103 个公开画布提取资产证据：「三视图」30 个案例、「角色设定图」6 个、「场景参考」9 个；唯一结构化资产案例 6 角色/6 场景/5 道具，角色六维覆盖 5–6/6，场景四维 6/6，道具三维 4–5/5。
  - 新增 `references/asset-card-style.md`：角色四视图 / 场景 2×2 四视角 / 道具 2×3 六视图原文；两层资产模型（短锚 + 长卡）；**明确 ArcReel 已自带 title/layout/guard，版式长句不能塞进 description**；含好/坏示例与多视角模板覆盖做法。
  - 新增 `scripts/audit_asset_cards.py`：角色 6 维 / 场景 5 维 / 道具 4 维；缺核心维度 FAIL、缺建议维度 WARN；版式词重复、场景人物词、文字道具、真人锚缺失单独告警；`--strict`、`--require-sheet`。
  - 实测 v4：0 FAIL / 14 WARN（缺发型、氛围、道具尺寸为主），`--strict` → 14 FAIL；与 ArcReel 内置 layout 的冲突点已单独写进文档。
  - SOP ⑤-A、硬闸门、参考表、`production-control-loop.md`、`qc.md §7.11`、`workflow-overview` 同步接线。**不吸收**：把 LibTV 500–700 字长卡整段塞进 `description`、用 description 改版式。
- v3.6.47 / 2026-10-19 / **补齐编排层：像素验收 + 文字烧录预检 + 车道/变体 + 时间校准**（用户：「全补」）。
  - 新增 `references/production-control-loop.md`：计划→资产像素→分镜像素→风险预检→车道→视频→视频像素→剪辑→时间校准的完整回路，逐闸写命令/产物/判据。
  - 新增 `scripts/audit_pixel_acceptance.py`：三阶段像素验收；扫文件/画幅/亮度/底部文字样纹理/原生音轨，生成联络表与每镜参考对照；强制 `pixel_review_<stage>.json` 逐条 `pass|fail|waived`，未审完 exit 1。修复 Windows 中文路径 cv2.imread 读不到图的问题（改 `np.fromfile + imdecode`）。
  - 新增 `scripts/check_video_risks.py`：台词动词/文字道具/长 action/时间码/缺负向约束打分；v4 实测 high 3（E1S10/E1S18/E1S19），命中实际烧字镜。
  - 新增 `scripts/plan_video_lanes.py`：`image_to_video` / `image_chain` / `draft_final` / `multi_version` / `text_to_video`，输出 variants/draft_first。
  - 新增 `scripts/calibrate_timing.py`：真实耗时算「分钟/视频秒」；v4 旧估 1.25、实际约 3.60。
  - `run_videos.py` 接入：默认 `--risk-policy block`（有 high 拒跑）、`test` 只跑第一条 high、读车道 variants、`force` 追加版本、逐条记耗时/时长/原生音轨、按校准文件估 ETA。
  - SOP 新增 ⑤-A 控制回路；硬闸门与参考表接线；`qc.md` / `workflow-overview.md` / `production-profiles.md` 同步。
- v3.6.46 / 2026-10-20 / **吸收 LibTV 40 案例：新增生产画像第二维**（用户：「把能应用的点抓住自己使用，nice skill 能更加完善」）。
  - 新增 `references/lib-tv-40-case-study.md`：103 个公开画布中选 40 个（短剧/广告 TVC/动画/古风各 10 个）的抓取方法、指标表、代表案例与五条结论。
  - 新增 `references/lib-tv-corpus/`：50 个广度样本（`50-case-index.md` / `analysis50.md` / `analysis50.json`）+ 103 个全量索引（`cases_meta_all.json`）；原始画布 154MB 不进仓库。
  - 新增 `references/production-profiles.md`：`short_drama` / `commercial_tvc` / `animation` / `period_style` 四画像；与 archetype 正交；时长/提示词/参考图/音频/宫格策略；`workflow_shape` 枚举；可借/不可借。
  - `check_project_profile.py`：新增可选 `production_profile` / `workflow_shape` 校验与 archetype 一致性；旧项目缺失只 WARN。
  - `plan_shots.py`：新增四画像档位与 `--production-profile`（覆盖 `--tier`，payload 双记）；premium/mass/film 原值不变。
  - 新增 `scripts/audit_production_profile.py`：画像 vs 时长/提示词/参考图/音频/宫格/workflow_shape 证据审计；观察性带宽只 WARN，矛盾配置才 FAIL。
  - SOP 新增 **ⓠ-B 生产画像**；硬闸门、参考表、`workflow-overview` / `project-archetypes` / `duration-policy` / `prompt-writing-patterns` / `qc` 同步接线。
  - 明确不吸收：云端模型依赖、20–30s 长镜、16:9 默认、14 列分镜表、`{{Mixed N}}`、宫格当最终素材。
- v3.6.45 / 2026-10-19 / **P1 四件：参考强度分级 + 参考清单 + 多版本选版 + 草稿模式**（用户：「在修改P1」）。
  - `audit_shot_intent.py` 新增 `reference_plan` 校验：`t2v/i2v/multi_ref/heavy` 四档、refs 角色/来源白名单、`continuity.subjects` 必须有 character 参考、`--prompts` 核对参考名进提示词、`--strict-reference` 新项目硬 FAIL、`--emit-manifest` 输出 JSON/MD 参考清单。
  - 新增 `scripts/video_versions.py`：读 `<项目>/versions/versions.json`，列全部/关键镜/指定镜的版本、时长、prompt 首行；`--select unit=version` 调 MCP `select_video_version`。
  - 新增 `references/draft-final.md`：草稿→选版→正片 runbook；shim 新增 `SHIM_RESOLUTION` / `SHIM_IMAGE_RESOLUTION` 覆盖（`SHIM_NUM_STEPS` 原本就有），默认行为不变；已同步 `runtime/` 副本。
  - SOP ①-B 增加 reference_plan 与 manifest；⑤-C 增加多版本/草稿入口；`director-thinking.md` 增加参考强度分级。
  - 实测：`video_versions.py` 对 reborn-revenge-v2 列出 3 个关键镜；`audit_shot_intent.py` 正反证待跑；shim `py_compile` 通过（未重启、未真跑草稿）。
- v3.6.44 / 2026-10-19 / **P0 三件：项目原型路由 + 约束块库 + 字段隔离**（用户：「你把P0改了」；依据：LibTV 首页 10 个公开画布）。
  - 新增 `references/project-archetypes.md` + `scripts/check_project_profile.py`：五种原型（script / asset / reference_video / audio / grid_3d）、决策表、`build/project_profile.json`、`--stage plan|pre-generate` 校验。
  - 新增 `references/constraint-blocks.md` + `scripts/constraint_profiles.py` + `scripts/audit_constraints.py`：九个 profile（character/prop/space/one_take/lip_sync/no_bgm/physics_real/character_swap/product），生产稿 `## 约束配置` 或单镜 `constraints：` 声明；编译时自动追加，生成前硬校验。
  - `audit_artifacts.py` 新增 `check_field_isolation()`：`action` 出现 `音效:/台词:/对白:/{{Mixed N}}` 或非否定语境的 BGM → FAIL；`ambiance_audio` 出现 BGM/配乐 → FAIL。
  - `compile_prompts.py` 接入约束块：图片类短语进 `scene`，视频类进 `action`；未知 profile 直接拒编译。
  - SOP 新增 **ⓠ-A 项目原型路由**；⑤ 增加约束块与字段隔离说明；`qc.md` 增加 §7.5 三道闸门。
  - 实测：19 镜测试稿（默认 3 profile + E1S01 追加 2 个）编译 exit 0，约束审计 0 FAIL；删一句约束 → 1 FAIL；字段混写 → 3 FAIL；原型校验 4 组正反证全过。
- v3.6.43 / 2026-10-19 / **吸收 LibTV《猫咪vlog》案例：逐秒动作 + 音轨卫生**（用户：「把这个吸收完整，你用 nice skill 才会知道怎么弄，怎么升级优化」）。
  - `compile_prompts.py`：内部时间线 ≥2 拍时，`video_prompt.action` 自动编译成 `0–4s：…；4–9s：…` 时间码动作；台词/音效/光线仍各走 utterances / ambiance_audio / lighting（**不混写**）。
  - 新增编译后硬闸门 `check_timecode_coverage()`：时间线有几拍，action 就必须有几个时间码，缺一拍 exit 1。
  - 修复：`parse_timeline()` 把表头「内部时间」当成数据行（老 bug，会在 action 开头插入「内部时间：(物理事实)」）。
  - 修复：逐秒动作顶掉 `exec.action` 导致连续性锁面丢失（实测 E1S06「黑色直板手机」）→ 编译时自动补「锁面外观与状态一致」。
  - `qc.md` §7.4 + `sound-design.md` 自检：**抽查原片音轨**，模型自带 BGM 时先静音/分离再插本地 BGM，避免双层 BGM。
  - 回归：`reborn-revenge-v3` 19 镜 0–12s 全部时间码编译，exit 0；反证缺一拍 → 1 FAIL。
  - ❌ 未吸收：12 列分镜表（与生产稿契约冲突）、默认 16:9/写死 Kodak 参数、单镜 ≤15s、宫格作最终素材、实拍执行层。
- v3.6.42 / 2026-10-19 / **新增暂停/恢复 runbook + 运维脚本**（用户：「暂停/恢复 runbook 是这次真实踩出来的，不补下次还会卡。补这个」）。
  - 新增 `references/ops-runbook.md`：三个硬事实（cancel 只取消排队、停 shim 不收口 running、**运行时直写 DB 会写坏库**）、状态检查、暂停/恢复命令、僵尸任务处理、数据库恢复、自检清单。
  - 新增 `scripts/project_ops.py`：`status` / `pause` / `resume`；pause 会按批次取消排队、**写库前强制停 ArcReel 容器**、把 running 落 failed、停 shim，并可 `--restart-arcreel` 拉起。
  - SOP 顶部增加暂停/恢复入口与「ArcReel 运行时不要直接写 `arcreel.db`」硬警告。
  - 实测事故与恢复：直写 DB 导致 `database disk image is malformed`；停容器后逐表恢复到新库（829 任务 / 228 批次 / 用户 / 自定义端点均保留，仅删除 1 条损坏的任务行），替换后服务与 19 镜项目正常。
- v3.6.41 / 2026-10-19 / **补 P1 三件：表演节拍 + 视觉多样性 + 角色一致性**（用户：「P0 修改完，记忆一下存下版本，然后修改下 P1 也修」）。
  - 新增 `scripts/audit_performance_beats.py`：解析生产稿「镜头内部时间线」，查覆盖/空档/重叠、节拍数量、可见物理动作、单拍长度、对话镜反应拍。
  - 新增 `scripts/audit_visual_variety.py`：景别/运镜分布、连续重复、特写占比、远景覆盖、同场色温跨度。
  - 新增 `scripts/audit_identity_locks.py`：提示词层查 `@[角色]` 参考锚 + 服装锁面；图像层查人物肤色存在性与同场光色漂移（不做人脸识别）。
  - SOP 增加 **①-C 表演节拍** 与 **②-C 角色一致性/视觉多样性**；`qc.md` 增加 §七 判据表。
  - 实测：19 镜项目表演节拍抓出 2 FAIL（分镜 03 只有 2 拍、分镜 08 无可见动作），修复后 0 FAIL/3 WARN；视觉多样性 0/0；角色一致性 0 FAIL/3 WARN（两处细节镜、一处 C3 手臂入画）。
  - 图像层用 v2 的 10 张真实分镜验证：可读、可算，抓出 1 条场景光色偏差 WARN。
- v3.6.40 / 2026-10-19 / **补 P0 的三件：成片级审片 + 声音时间轴 + 返工闭环实测**（用户：「先补的是 P0 的三件」）。
  - 新增 `scripts/audit_episode_cut.py`：镜头顺序/总时长、首 3 秒钩子、信息断供（>15s WARN / >30s FAIL）、台词容量、场次切换、结尾钩子；支持 `--cut-map` 与 `--video` 实测时长。
  - 新增 `scripts/audit_audio_timing.py`：台词估算/实际 TTS 时长 vs 镜头时长、缺 TTS、跨镜断句、BGM 覆盖、长静默、音色绑定。
  - SOP 增加 **⑥-B 声音时间轴** 与 **⑧-B 成片级审片**；`qc.md` 增加 §六 判据表。
  - 反证实测：坏 cut_map + 13.7s 视频 → 3 FAIL；3s 塞 38 字 + 缺 TTS → 3 FAIL；真实 19 镜项目跑两闸 → 抓出 E1S18/E1S19 台词装不下，重排 S12 时长后 0 FAIL。
  - 返工闭环实测：见下方 `rework-drill.md`（待本次实测完成后回填）。
- v3.6.39 / 2026-10-19 / **把整条编剧→导演→镜头流程收成一页总表**（用户：「你汇总在 skill 里吧，记忆存下」）。
  - 新增 `references/workflow-overview.md`：十步主流程（项目→初衷→故事引擎→剧本医生→导演规划→时长政策→镜头账本→逐镜意图→契约编译→忠实审计→投递生成），每步列产物、硬闸门、不过怎么办；含时长政策决策表、时长算法、镜头数四输入、硬/软/项目决策三级标准。
  - SOP 顶部新增「一页看懂全流程」入口，避免每次从散落的 reference 里拼流程。
  - 固定口径：**镜头数 = `shot_ledger.json` 的 `shot_count`**，由「场景账本 + 档位 + 目标时长 + 模型上限」四个输入决定；四个输入不变，镜头数不变；**不许手改数字**。
  - 固定口径：平台无硬上限 → `story_first`；有硬上限 → `platform_first`；**目标时长不是硬要求时不许默认压缩，先问「硬限制还是目标」**。
  - 实测：`reborn-revenge-v3` 同一份 12 场内容 → `story_first` **19 镜 / 161s**、`platform_first 120s` **13 镜 / 120s**。
- v3.6.38 / 2026-10-19 / **新增“时长政策”闸门：故事优先 vs 平台优先**（用户：「故事优选怎么 SOP 应用到其他项目」）。
  - 新增 `references/duration-policy.md`：先问“平台是硬限制还是目标”，再选政策；不许默认压时长。
  - `plan_shots.py` 新增 `--policy story_first|platform_first`：
    - `story_first`：目标 = 内容自然时长 N，不砍内容；
    - `platform_first`：目标 = 平台上限 C，N > C+2 时直接 FAIL，逼先砍内容（动作/留白/重复信息），不许改语速。
  - 新增 `--integer`：输出整数秒并把差额平衡到目标（ArcReel 逐镜标题只吃整数）。
  - 实测：`reborn-revenge-v3` 完整内容 **story_first = 19 镜 / 161s**；同一内容 `platform_first 120s = 13 镜 / 120s`。
  - 应用规则：平台无硬上限 → story_first；平台硬性 ≤120s → platform_first；60s 广告 → platform_first；5 分钟系列 → story_first（集间 ±15%）。
- v3.6.37 / 2026-10-19 / **按 Toonflow「导演规划 → 分镜表 → 忠实审阅」补三块流程**（用户：「以 Toonflow 的流程优化 nice skill，把最该补的补了」）。
  - 新增 `references/time-budget.md`：Toonflow 时长口径（4/3/2 字/秒、标点停顿 0.3–0.5s、首尾约 1s、动作 2–3s/拍）；超预算先砍内容，不许改语速。
  - 新增 `references/director-plan.md` + `scripts/audit_director_plan.py`：逐场台词统计、情绪 0–10、可见表演依据、场间过渡；漏场/字数不符/情绪无变化/缺依据 → FAIL。
  - 新增 `scripts/audit_fidelity.py`：源文 ↔ `script_plan` 的 R2 忠实审计（台词逐字、说话人顺序、场次覆盖、不新增台词）。
  - `plan_shots.py` 计时改为 Toonflow 口径（premium 4 字/秒、动作 2.5s/拍；mass 4.5/2.0；film 3/3.0）。
  - SOP 增加 **①-0 导演规划**、**②-B 忠实剧本审计**；镜头规划升级为“先时间预算、再镜头数”。
  - 实测：`reborn-revenge-v3` 导演规划 0 FAIL/0 WARN；忠实审计 0 FAIL/0 WARN；改一句台词 → 忠实审计 1 FAIL。按 Toonflow 口径重算，现有 12 场内容需要 **19 镜 / 160.8s（premium）** 或 **23 镜 / 139.5s（mass）**，说明 120s 目标下内容超预算，应先砍内容。
- v3.6.36 / 2026-10-19 / **镜头数从“判断”改成“算＋锁”**（用户：「如何能固定这个镜头数，专业且精准」）。
  - 新增 `scripts/plan_shots.py`：输入 `scene_ledger.json`（场景目的/信息点/台词/动作节拍/留白），按档位（premium 5–12s、mass 3–8s、film 4–15s）计算每场需求时长、拆分数量、每镜时长，输出 `shot_ledger.json`。
  - 新增 `scripts/audit_shot_plan.py`：账本 ↔ 故事包 ↔ `shot_intents.json` ↔ 生产稿四向对账；镜数/时长/信息点/台词密度任何一项不一致 → FAIL。
  - SOP 增加 **①-A 镜头数规划**：先跑 `plan_shots.py` 锁账本，再写生产稿；想改镜头数只能改场景目的/信息点/台词/动作节拍，不能直接改数字。
  - 实测：`reborn-revenge-v3` 的 12 场账本算出 **15 镜 / 119.4s / 0 FAIL / 0 WARN**；对现有 12 镜生产稿审计 → **4 FAIL**（镜数 12 vs 15、两条时长不一致），证明闸门能拦住“手改数字”。
  - 外部对照：`phileiny/h3-storyboard-skill`（179★）一镜一主节拍、特写 2–3s/节拍、脸 1.5–2s 可读；`aicontentskills/ai-video-storyboard-skill`（65★）AI 视频约 5s/镜（60s≈12 镜、90s≈18 镜）；`分镜导演` 优先 8–15s 连续提示词、不要过度拆分。
- v3.6.35 / 2026-10-19 / **补上“单镜密度”硬闸门，并用外部 skill 的场景换场依据重排 12 场**（用户：「为什么一样还是 10 个镜头，能交代清楚吗？」「看看别人是怎么设计的」）。
  - 根因：导演层只查“这一镜有没有意义”，没查“这一镜塞不塞得下”；镜头数被当成沿用旧版的执行决定，没有从信息点重新推导。
  - `audit_shot_intent.py` 新增密度检查：`duration_seconds` + `information_points` + `speech` 三个字段；单镜信息点 >2（≤10s）或 >3（>10s）→ FAIL；台词密度 >5 字/秒 → FAIL，>4.5 字/秒 → WARN。
  - `director-thinking.md` 新增硬规则：**镜头数从内容推导，不继承旧版**；一镜最多 2–3 个信息点；台词 ≤4.5 字/秒（硬上限 5.0）；不许为省生成时间合并镜头。
  - 落地 `reborn-revenge-v3`：按 `sw-scene-craft` 的换场依据（汉森：地点/时间转变、增减人物、**改变戏剧目的**）把 10 场拆成 **12 场**，总时长仍 120s；拆分点写在 `build/scene_design_sheet.md`。
  - 实测：12 镜故事审计 0 FAIL/0 WARN；模板 12/12；词库九维合法 + 5 锁全中；逐镜意图 0 FAIL/0 WARN；衔接 0 FAIL/4 WARN。密度闸门反证：5 秒塞 4 个信息点 + 45 字台词 → 2 FAIL。
- v3.6.34 / 2026-10-19 / **全文读完后校正编剧层**（用户：「吸取一个 skill 要把它读完读懂再去学习吸收」）。
  - 把 `jtydhr88/screenwriting-skills` 的 5 个模块**逐字读完**（`sw-story-structure` / `sw-truby-anatomy` / `sw-scene-craft` / `sw-dialogue` / `sw-series-engine-bible`，含全部 `reference*.md`），不再依赖 README/摘要。
  - `story-engine.md` 补上第一轮漏掉的：**设计原则**（前提 vs 形式）、**幽灵**（内在对手）、**中段五组件**（假盟友/三次揭露抉择/盟友的攻击/对观众的揭露/道德抉择）、**力量平衡**、陆军短剧手法（入戏三宜三不宜/八种开头/高潮四病/转变八忌三法/结尾四忌八法/变化六种）、剧集引擎（过程问题/故事雷区/痛苦≠冲突/人网/记账式单元/试播集规律）、场景设计补充（目的/地点压力/动作优先/悬念延宕情趣/细节五要求/道具链/同场两遍）。
  - `script-doctor.md` 补上场景设计与对白全文要点：地点列 10–12 个再选、动作 > 说话、悬念/延宕/情趣、A 君/B 君细节、道具经他人之手改变含义；对白动作性、说/没说/说不出三层、遮名 + 互换测试、直给仅两句例外、两人戏转三人戏、核心词收尾、沉默是台词、Egri 升级律、陆军三要求。
  - `audit_story.py`：新增 `designing_principle` / `ghost` / `power_balance` / `middle_components` / 场景 `purpose` / `location_reason` / 引擎 `process_question` / `story_landmines` / 记账式单元检查。**schema_version=2 时只 WARN；=3 时新字段升为 FAIL**，旧项目不受影响。
  - 实测：完整 v3 包 0 FAIL exit 0；删掉四个新字段后 4 FAIL exit 1。
- v3.6.33 / 2026-10-19 / **吸收全网最强编剧结构，故事引擎升级 v2 + 剧本医生**（用户：「看看人家怎么优化脚本」）。
  - 主吸收 `jtydhr88/screenwriting-skills`（MIT，1708★）的 5 个模块：`sw-story-structure`（起承转合/Snyder 核心弧线/麦基）、`sw-truby-anatomy`（七步/四角对立/道德论证链）、`sw-scene-craft`（价值转折/五步分析/晚进早出）、`sw-dialogue`（说/不说/不可说/逐角色词汇）、`sw-series-engine-bible`（Rabkin 四要素/springboard）。**压缩成 90–180 秒短剧版，不整段复制。**
  - 另吸收 `Vi7QY/screenwriter-skill` 短剧铁律与审稿三步/六把刀、`adoria111/emma-screenwriting-skills` 期待链与逐集钩子、`zhlmi/screenplay-review-checklist` 对抗式审稿、`nssy1125-lab/AI-dialogue-scene-script` 对白执行。
  - `references/story-engine.md` 升级 **v2**：`theme_argument` / `framework`（起承转合）/ `seven_steps` / `four_corner` / `moral_argument` / `series_engine` / `hook` / `promises` / `short_drama_rules`。
  - 新增 `references/script-doctor.md`：审稿三步 + 改稿六把刀 + 麦基五步 + 场景功能检查 + 对白 12 条 + 对抗式审稿。
  - `audit_story.py` 支持 `schema_version=2`：查主题对立、七步、四角、剧集引擎、钩子四步、承诺兑现、短剧铁律；v1 旧包只给升级 WARN，不破坏旧项目。
  - 实测：v2 合法包 0 FAIL exit 0；坏包（正反命题相同/缺 plan/四角不足/钩子缺项/承诺指向不存在/代价铁律为 false）7 FAIL exit 1。
- v3.6.32 / 2026-10-19 / **新增镜头衔接硬闸门**（用户：「怎么衔接流畅，镜头之间的关系不是错的？」）。
  - `references/director-thinking.md` 新增 **§六-B 镜头衔接**：相邻镜关系表（轴线、视线、运动方向、动作匹配、道具、光向、30° 规则、转场意图）。
  - 新增 `scripts/audit_continuity.py`：检查反打视线同向、越轴无理由、主光翻转无理由、缺转场、动作匹配缺失、道具换手、跳切风险。
  - SOP ①-B 增加第三步：`audit_continuity.py` 不过不许编译。
  - 实测：合法两镜 0 FAIL exit 0；坏样例（越轴/反打同向/光翻/缺转场/道具换手/同景别同角度）4 FAIL + 2 WARN，exit 1。
  - 说明：轴线理论本来就在 `v52/cutting-grammar.md` 与 `continuity-chain.md`，本版把它变成**可检查数据**；AI 生成侧另用「上一镜末帧/尾帧图 + 左右关系写进提示词」兜底。
- v3.6.31 / 2026-10-19 / **补齐故事层与导演思维层**（用户：「编剧故事不够完善，导演思维不够」）。
  - 新增 `references/story-engine.md`：故事圣经 / 节拍表（价值变化、主动动作、因果、反派动作、新信息、出口钩子）/ 场景卡 / 设置-回收台账。
  - 新增 `references/director-thinking.md`：五层决策链（改编自 `分镜大师` MIT）+ 导演阐述 + 逐镜四问 + 机位-情绪 + 微表演 + 空间调度 + AI 版 12 项质检；参考 `分镜导演` 的机位/微表演/调度/转场，但**不照搬实拍规则**。
  - 新增两个硬闸门：`scripts/audit_story.py`（故事审计）与 `scripts/audit_shot_intent.py`（逐镜意图审计）。
  - SOP 增加 **⓪-B 故事引擎** 与 **①-B 导演阐述 + 逐镜意图**；故事审计不过不进导演层，意图审计不过不进编译。
  - 测试：合法样例 0 FAIL exit 0；坏样例（价值不变/情绪句/无因果/反派无动作/设置不回收/屏幕通道/泛词机位/无变化）全部被抓出，exit 1。
  - 定位：`scriptwrite` 只用来写“给人看的剧本”，`分镜导演` 只取执行手艺，`分镜大师` 只取决策链；**故事发动机是新增的，不再依赖它们补齐**。
- v3.6.30 / 2026-10-19 / **P0 根治：shim 任务落盘 + 单实例锁 + 视频逐条生成器**（用户「把 P0 两项先根治」）。
  - `shim.py`：任务记录写 `state/jobs/<id>.json`；启动时 **queued 重新入队 / loading·running 标记为「shim 重启，任务被中断」**，ArcReel 不再对着不存在的 job 轮询 404。新增 `state/shim.lock` 单实例锁，第二个 shim 直接退出。
  - 新增 `scripts/run_videos.py`：自动跳过已有成片、逐条提交、断点续跑、失败读数据库 `tasks.error_message`、自动把轮询超时调到 10800 秒。
  - `shim_preflight.py` 改为读 `state/jobs` 统计在途任务（不再依赖日志文件）。
  - 离线测试：queued 重入队 / running 标失败 / succeeded 保留 / set_job 落盘 / 二次恢复不重复入队，全 PASS；单实例锁实测第二实例 exit=2。
- v3.6.29 / 2026-10-18 / **新增踩坑 #41：本地单卡必须逐条提交视频**。实测 12s 视频单条约 52 分钟，而 ArcReel 每条任务硬超时 3600 秒；一次提交整集 → 后排任务把排队时间算进自己的 1 小时，全部 `任务超时（3600秒）` 且 `problem` 为空。对策：一次只提交 1 个 scene，等 `done=true` 再提交下一条。
- v3.6.28 / 2026-10-18 / **新增 shim 提交前自检 + 踩坑 #40（在途任务变幽灵）**（用户：「为什么你看不到这么多问题」）。
  - 新增 `scripts/shim_preflight.py`：`/health` + 端口归属 + **今日日志在途任务数** + WanGP 解释器 `import diffusers` 能力校验；`--require-idle` 用于重启前确认。
  - **根因**：`shim.py` 的 `queue.Queue` 只在内存，**shim 重启 = 已提交的 provider job 全丢**；ArcReel 轮询 404 重试 10 次（约 7–10 分钟）后失败，且 **`problem` 为空**。
  - 规则：**提交前跑预检；批次在跑时绝不重启 shim / watchdog**；空 `problem` + 后端日志持续 `404` 就是这个坑的识别特征。
- v3.6.27 / 2026-10-18 / **新增「生成前产物审计」硬闸门**（用户：「为什么这么多致命 bug 都发现不了」）。
  - 新增 `scripts/audit_artifacts.py`：检查**时长方差/台词下界、scene 静态（含 action 泄漏）、video `Avoid`、segment_break 与场景切换、资产提示词细节与画幅**；有 FAIL → exit 1。
  - 实测：旧项目 v1 抓出 **30+ FAIL**（全 12s、scene 复述 action、无 Avoid、segment_break 错、资产提示词无细节）；新项目 v2 只剩 1 项（旧资产待重生成）。
  - 挂进硬闸门：**有 FAIL 不许调用 generate_assets / generate_storyboards / generate_videos**。
  - 同时修复：`compile_prompts.py` scene 去除 action（P0-1）、video 追加 `Avoid`（P0-4）；`compile_script_plan.py` segment_break 按场景切换（P0-5）；v2 时长改为 14/8/12/8/14/14/12/10/14/14。
- v3.6.26 / 2026-10-18 / **全量吸收验收通过 + 独立验证修复**（Agent Team：6 成员，7/7 任务完成）。
  - **源内容吸收 PASS**：39 卡 39/39、185 标签 185/185、OIP 抽样 312 条 / 199 作者、**全量统计 21,168/21,168（100%）**、ArcReel 官方模板 151/151 核对。
  - **独立 verifier 发现 2 个 FAIL**（coverage 只显式列 61/185、引用 370 行已过期）→ 已修：补 **185 标签逐条证据**、三处改 **391 行**、标注 5 处遗漏已修复；3 个 WARN（cards 计数、arcreel partial 点名、corpus 统计口径）也已修正。
  - **全量统计权威口径**：中位 **1,232 字符**（p90 3,631）；材质 **76.3%**、光线 **80.1%**、空间 **76.7%**、镜头 **73.6%**、皮肤 **69.7%**、空气 **29.9%**；negative/Avoid **16.6%**；MJ/SD 参数 **6.8%**；归一化重复 **885**、SimHash 近似对 **39,125**。
  - **语料结构修正**：只有 **24%** 严格「环境→光→镜头」尾部顺序；常见是「镜头/主体先行 → 服装动作 → 环境 → 光/风格」。
  - `compile_prompts.py --dry-run` 回归 **exit 0**；未生成任何媒体。
  - ⏳ **生产稿 5 条 P0 差距**（scene 动作链迁 action、补 style/9:16、补资产引用、补 video Avoid、修 segment_break）待开片前修。
- v3.6.25 / 2026-10-18 / **提示词写法总规范合并重写：官方模板 × 39 卡 × 12 维 × 全量语料**（四份研究合并，去重、交叉验证、统一口径）。
  - 重写 `references/prompt-writing-patterns.md`：官方两段式/四层/`composition`/`video_prompt`/style 块/`Avoid`/枚举；与官方 P0/P1/P2 差距清单；12 维/185 标签转写 + taxonomy 5 处文档遗漏；15 条 mood 可见信号；39 张风格卡盘点；21,168 条全量语料统计与四套句式；可复用模板 + 自检。
  - 统一口径：长度/覆盖率以 **21,168 条全量扫描**为准（中位 1,232 字符；材质 76.3%/光线 80.1%/空间 76.7%/镜头 73.6%/皮肤 69.7%/空气 29.9%），旧 33 条抽样数字不再作权威。
  - 硬前置第 5 条升级：读全文 + 明确「scene 静态单帧、动作进 action、风格走独立块、负向只进 Avoid」。
  - 参考表同步更新；`compile_prompts.py --dry-run` 回归通过（10 镜）。
- v3.6.24 / 2026-10-17 / **提示词写法深挖：官方规范 + 33 条语料统计 + 氛围字段修复**（用户：「你再学习，我感觉你还不够」）。
  - 新增 `references/prompt-writing-patterns.md`：官方四层要求、33 条语料统计（中位 969 字符，材质 70%/光线 85%/空间 58%/皮肤 64%）、模板、自检。
  - `compile_prompts.py` 支持 `exec.ambiance` 优先于时间线推导；10 镜补齐 `composition.ambiance`（雨丝/水珠/尘埃/薄雾/落叶/反光）。
  - 硬前置第 5 条改为「先读写法规范 + 拉 3 条真实案例」，scene 至少三层。
- v3.6.23 / 2026-10-17 / **补上「读真实案例」这一层**（用户指出：「细节提示词、大体提示词你又不参照，这么多案例提示词能干吗？」）。
  - 之前只用了 185 标签的**词**，没学 21168 条真实提示词的**句式与颗粒度**。
  - 实测归纳真实提示词结构：**主体细节 → 动作姿态 → 空间环境（材质/相对位置）→ 光线与空气 → 镜头构图**。
  - 10 镜 scene 按此颗粒度重写（补齐材质划痕/水珠/褶皱/露珠/落叶/发丝金边/瞳孔暖光等可观察细节）。
  - 硬前置新增第 5 条：**每个关键镜头类型先拉 3 条真实案例再写**；只取元素与粒度，不抄原句。
- v3.6.22 / 2026-10-17 / **词库闸门从「1 维」扩到「9 维」**（用户指出：「12 维怎么只抓取七维」「这些提示词只有光才能参照？」）。
  - 逐镜硬校验：光线 / 构图 / 镜头 / 色彩 / 氛围 / 场景 / 主体 / **人物特征**；全局硬校验：**质量标记**（反向 Avoid）。
  - 提示词正文同步写入可观察写法：构图落点（三分线/居中/对称/对角线）、镜头（广角/微距/85mm/浅景深）、色彩（冷/暖/暗调/低饱和）、氛围转可见信号、Avoid 行。
  - 未纳入的 3 维：`visual_style` 归项目 `style`；`workflow`（生成方式）/`usage`（内容用途）不是画面内容。
- v3.6.21 / 2026-10-17 / **词库对齐从「事后报告」改成「写稿前硬闸门」**（用户指出：「说了要参考提示词，就是不干」）。
  - 生产稿新增必需节 **「## 词库对齐（VOCAB ALIGNMENT）」**：逐镜声明光线 / 镜头 / 景别用词。
  - `compile_prompts.py` 加 `parse_vocab_alignment` + `check_vocab_alignment`：**缺声明、或光线词不在 `oip-visual-v2` lighting 词表 → 拒编译**。
  - **实测**：有声明 10/10 通过；删掉该节 → 逐镜报「没有词库对齐声明」并拒绝编译。
  - ⚠️ **教训**：「读文档」不等于「用词库」。只有写成硬闸门，才不会写稿时凭脑子写、事后才对照。
- v3.6.20 / 2026-10-17 / **补两个升级点**（用户：「你个人认为还需要升级哪里」→「把1跟2补上」）。
  - ① **风格卡检查**：`compile_prompts.py` 加 `parse_style_card()` —— 编译时检查生产稿有没有声明「## 视觉风格卡」节，没声明告警（不误伤旧稿）。堵住「agent 忘了选卡没任何检查」的口子。
  - ② **返工闭环进 SOP**：SKILL.md SOP 主干加 **⑤-B** —— 改提示词 → `patch_episode_script` → 看 `regeneration_required_ids`（⚠️ 不是 `needs_replan_ids`）→ `generate_videos(force=True)` 只重生这一镜。⚠️ 机制查清、未实测重生，下次开片验证。
- v3.6.19 / 2026-10-17 / **OIP 词库二次深挖：185 标签 + 别名 + 否定词 + 概念映射全部焊进流程**（用户指令：「再细查下还有啥能吸收的」）。
  - **词库接进编译**：`compile_prompts.py` 加 `load_taxonomy()` + `taxonomy_report()` —— 编译时自动打印「词库对齐参考」（景别/光线/镜头三词表 + 每镜用词 ✅/⚠️ 对照）。实测暴露 pickup-lady 用「近景/漫射」不在词库（词库是「近景特写/柔光」）。
  - **新增 `scripts/taxonomy_lookup.py` 四层查词**：① 标签直击 ② 别名表 95+ 条（电影感→cinematic）③ 否定词表（不要文字→排除 embedded-text）④ 概念映射 13 个（赛博朋克→should 标签 + 词法约束 + 人工验证参考）。`--dim 光线` / `--dims` 列维度。
  - **SOP ② 补 related_results**：精确匹配没有时用「缺一个偏好」的近似参考兜底（`weighted_tag_similarity` 7 维加权）。
  - ⚠️ **关键认知**：OIP 是**生图语料**——没有「运镜」维度（运镜是视频的）、景别只有 5 个（framing 组）。所以运镜 16 值保持硬编码，景别/光线/镜头才接词库。
- v3.6.18 / 2026-10-17 / **收录 eternityspring/shuohao-skills 三条真缺口**（用户指令：「都收」）。
  - **收原文**：`references/vendor/shuohao-skills/`，5 个文件（Apache-2.0，commit `d28a9c5`）—— novel-staging + novel-storyboard 的 SKILL 与 pass 文件。
  - **查重结论**（`PROVENANCE.md` §一-E）：骨架同源、分工互补（它前端策划到分镜，我们后端生产到成片）；三条真缺口——站位层 / 镜头认领节拍 / 门失败统计。
  - **落地**：① `skill-bridge.md` 模板 H「开场站位」9 条纪律 + 认图概念 ② `compile_prompts.py` 加 `check_covers`（SEG 全覆盖对账硬闸门）③ `check_templates.py` 加 `--gates-log`/`--gates-stats`（门失败累积统计）。
  - **实测**：covers 检查 `_smoke`/`pickup-lady` 16 镜回归 exit 0；gates 记录+统计跑通（E 2 / A 1 / G 1）。
- v3.6.17 / 2026-10-17 / **收录 HBAI-Ltd/Toonflow-app 的口型纪律 + 过肩镜细节**（用户指令：「把你觉得值得收录的收进去」）。
  - **收原文**：`references/vendor/toonflow/`，2 个文件（MIT，commit `d2e94ac`）—— imagePromptCraft / videoPromptCraft。
  - **查重结论**（`PROVENANCE.md` §一-D）：初判 3 缺口（空间位置 / 首帧凝固态 / 口型）→ 逐节比对后**首帧凝固态与空间位置已被模板 E 覆盖**，只收口型 + 过肩镜细节。
  - **落地**：`skill-bridge.md` 模板 C 加「口型纪律」（OS/VO/旁白画面不对口型）、模板 E「空间基准法」补「过肩镜前景/焦点 + 双人对话相对位置」。
  - ⚠️ **教训**：又印证「按描述判缺口不可靠，必须逐节比对」——Toonflow 的「首帧凝固态」看着全新，一查模板 E 早就有且更细（带错→对例子）。
- v3.6.16 / 2026-10-17 / ⭐ **收录 zenstory-ai/drama-skills 三块通用手艺**（用户指令：「把这些都收入到自己的skill里」）。
  - **收原文**：`references/vendor/drama-skills/`，14 个文件（MIT，commit `dafe80e`），只取 4 个 skill 的 assets / image-prompts / edit / write 中与「连续性锁 / 参考板 / 入出点 / 交付校验」相关的部分，原样收录、不改写。
  - **查重结论**（`PROVENANCE.md` §一-C）：三块与 `v52/continuity-chain`、`visual-design`、`timeline-delivery`、`qc` **互补不重复**；它的校验脚本 `creator_markdown_check.py` 是它自己五份 Markdown 体系的，**不能直接用**（我们是「生产稿 → compile_prompts → script_plan」）。
  - **落地自写层**：① `visual-design.md` §三-B（连续性锁锁面 + 身份/状态分离 + 定点修改四问）② `timeline-delivery.md` §五-B（对白试剪起点 + 删短不补齐 + `set_reason` 记理由 + L/J-cut）③ `qc.md` §四（切点亮度差 >20 + 疑似坏帧 + 时长对账「参考 vs 硬限制」口径）。
  - **挂 SOP**：② 视觉行加连续性锁引用、⑧ 质检加坏帧引用、⑨ 剪辑加入出点引用。
  - ✅ **连续性锁机械校验已接**：`compile_prompts.py` 加 `parse_locks`（解析「## 连续性锁」节）+ `_lock_present`（锁面逐字命中，粘词/负面词排除）+ 编译后硬校验（漏了 exit 1）。语法见 `visual-design.md` §三-B。**实测**：`_smoke` 加锁「深蓝旧夹克(全集)/橘色光斑(1、2)」→ 全部命中 exit 0；「藏青色毛衣」→ 两镜正确报漏 exit 1；`pickup-lady` 16 镜无锁回归 exit 0。
- v3.6.15 / 2026-10-17 / ✅ **`check_templates.py` 三处缺陷修复 + 提示词拼接润色**（用户指令：「修 check_templates.py 的三处缺陷 / compile_prompts.py 提示词拼接润色」）。
  - **四条改动**：
    1. **A 表演检查改为动态解析人物锚**：从「## 人物档案锚」读 `C?` ID 与真名，不再硬编码 `C1/C2/C3/陈桂芳/阿明/小许`。判不出主体时按「疑似人物」查（宁可多查，不许漏）；只有「人物只是远处小像（身影/小像/画面深处…）且无面部描写」才按物件/环境跳过。**C4 最小用例（近景、0 表演维度）现在能报 A**。
    2. **G 改为真正的「同框判定」**：只在 `subject/action/scene_anchor/first_frame/last_frame` 里出现**建筑／车辆／门窗**（含楼梯/台阶/道闸；`东窗晨光` 这类光效不算物体）且画面有人物时，才强制 `exec.scale`。纯室内人像不再被误报。
    3. **`OBJECT_ONLY_HINTS` 硬编码项目词已删除**：泛化为「锚类型 + 人体部位词」判定（有人物锚/部件词→查；纯物件/环境→跳过），不再依赖「瓶/垃圾桶/编织袋/门楼/轿车…」。
    4. **`compile_prompts.py` 拼接润色**：`真实尺度：…` → `真实尺度上，…`；时间线「同上／同前」引用前缀不再进 prompt（以前音频会出现「……；同上」）；`→` 改「，随后」；中文间的半角逗号/分号/冒号统一全角、清掉标点前空格。**未改**字段名/结构、9 景别与 16 运镜枚举、锚替换规则、去重逻辑。
  - ✅ **回归数据**：`pickup-lady` **16 镜 exit 0**（基准保持）；`duangong` 修前 **18/18 全挂**（每镜都缺 scale）→ 修后 **11/18**，其中 G 只报 7 个真同框镜（03/04/06/07/12/15/18），其余 9 个是 A 表演维度不足（内容缺口，非 G 误杀）；`_smoke_生产稿` 仍因 2 镜缺 `anchors.consistency` exit 1（G 从 2 镜降到 1 镜）。
  - ✅ **逐字回归**：`compile_prompts.py` 对 pickup-lady / duangong 的产物**字段结构与枚举逐镜完全一致**、`@[真名]` 引用完全一致；pickup 16 镜仅 scene 的尺度标签 + 2 处音频「同上」变化，duangong 仅 7 处音频「同上」+ 1 镜箭头转写变化（共 9 字段）。`compile_prompts --dry-run` 对 pickup-lady **exit 0**，16 镜字段完整。

- v3.6.13 / 2026-10-17 / ✅ **编译器 8 条缺陷全部修完 + 独立回归验证 PASS**（用户指令：「全部修完」）。
  - **修了什么**（详见 [`references/compiler-robustness.md`](compiler-robustness.md)，已标记为「缺陷档案」）：
    | 缺陷 | 修法 |
    |---|---|
    | 🔴#1 坏标题**静默漏镜**（对账还打 ✅） | `_SHOT_HEAD` 放宽（「场景/人物」变可选）；收集未匹配的 `### 分镜` 行；报告 `❌ 有 N 个标题没被解析` + **exit 1** |
    | 🔴#2 镜号重号（`prompts` 静默覆盖丢一镜） | 两个脚本都**硬报错**并指出行号 |
    | 🔴#3 未知锚（`C9/P9/S9`）泄漏 + 残句 | 两边都**保留原文**（不再换空串/删除）+ 报告「⚠️ 未登记的锚」 |
    | 🔴#4 档案锚整节缺失 → 静默泄漏 `C1` | 两边都 **`SystemExit` 明确报错** |
    | 🔴#5 「枚举越界」告警是**死代码** | `pick()` 返回命中信号；`⚠️ 枚举外："超广角" → Medium Shot` 真报出来（**降级保留，但不再谎称合法**） |
    | 🟡#6 缺 `shot` 静默兜底 | 行内 `⚠️ 缺 shot` |
    | 🟡#7 台词无冒号说话人 → 名混进台词 + 半边引号 | `_BARE_SPEAKER` 拆说话人；`_strip_quotes` 只剥**成对**引号 |
    | 🟡 缺 `light` 在 script_plan 侧无告警 | 已补 |
  - ✅ **回归（关键）**：`duangong` **18 镜** / `_smoke_生产稿` **2 镜**，景别运镜枚举**逐镜与修前完全一致**
    （verifier 独立重建旧逻辑比对 `enum-identical=True`；另做了 334 个字符串的 `_clean` 逐一比对）。
  - ⚠️ **过程中踩到一个分工错误（值得记）**：我一开始把「未知锚 / 锚节缺失」**只派给 `compile_script_plan.py`**，
    忘了 `compile_prompts.py` **有自己的一份锚处理**（`_clean()` 里的 `C\d+` / `P\d+` 替换）——
    第一轮回归因此 **FAIL**，补修后才过。**教训：同一个概念在两个脚本里各实现了一遍时，修 bug 要两边都查。**
  - 📌 **一条已知小瑕疵（不阻断）**：空文件现在先报「未找到锚区」而不是「没解析到逐镜块」，
    仍是人类可读的 ❌ + exit 1，只是文案不够精准。

- v3.6.12 / 2026-10-17 / ⭐ **补验三件"之前没验的" + 编译器鲁棒性审计**（用户指令：「你自己测试下还没验的，全部走一遍」）。
  - ✅ **尾帧全链（实测通过）**：`POST /projects/{n}/shots/{id}/end-frame/select`（**REST 专用端点，不在 MCP 工具集里**）
    → `end_frames/scene_E1S01.png` → `generate_videos(force=True)` 重生 → 量化确认：
    **视频末帧 vs 尾帧图 = 2.53**（首帧 vs 分镜图 = 2.84，交叉项 50.83/51.29）。**末帧几乎逐像素贴上尾帧图，尾帧真的进模型了。**
    ⚠️ `select` 的 body 是 `{"script_file": "...", "source_path": "storyboards/scene_E1S02.png"}`（项目内相对路径）。
  - ✅ **返工闭环（机制查清）**：两件事之前搞错了 ——
    ① **stale 信号在 `patch_episode_script` 的返回值 `regeneration_required_ids`**，**不是** `workflow_plan` 的 `needs_replan_ids`（那个是 reference_video 用的）；
    ② **改完不会自动重生** —— `generate_videos` 不带 `force` **连 stale 的都不排**（实测 `total: 0`）。
    **闭环 = 拿 `regeneration_required_ids` → 对着清单显式 `force=True` 重做。**
  - ✅ **`reference_video` 骨架（源码逐条核实 + 计划层实测，verifier 复验 PASS）**：
    真实骨架 = storyboard **只少 `storyboard` 一步**；`video_units` 只有 `unit_id`/`text`/`duration_seconds`/`source_text`
    （**没有** `image_prompt`/`video_prompt`，**没有** `utterances[]` —— 视觉与台词都并进同一个 `text`）。
    ⚠️ **纠了我一个错**：`generate_script: not_applicable` 对**任何非 ad 项目**都成立，**不是** reference_video 的判据。
    真正判据 = `video_units` 骨架 + `preprocessor=split-reference-video-units` + 无 storyboard 步。
  - ✅ **`repair_video_units` 机制**：处理 `needs_replan=true` 的单元，两类成因 ——
    ① **发声归属违规**（一个 unit 只能承载「角色发声／无归属旁白／无人声」之一，否则 `mixed_speech`）—— **这正是踩坑 #23 那个机制**；
    ② **时长超模型上限**。⚠️ **`needs_replan` 不能手写**（会被机械重算覆盖），只能改正文/时长。
  - ✅ **两套时长档位**：`with_references` / `without_references` **不是固定值**，运行时按「模型×分辨率」解析，**跑前用 `get_video_capabilities` 拿**。
    本地 h3-local 端点**不在 registry** → 不收窄 → 两套 = 端点自声明值。
  - 🐛 **编译器鲁棒性审计**（新增 [`references/compiler-robustness.md`](compiler-robustness.md)）：**5 个 🔴 静默产错** ——
    ① 逐镜块标题写坏 → **静默漏镜且对账打 ✅**；② 镜号重号 → prompts **dict 覆盖丢一镜**；
    ③ 引用不存在的锚（`C9`）→ 原始锚 ID **泄漏进图 prompt**；④ 删掉档案锚整节 → `C1` 泄漏；
    ⑤ **枚举越界告警是死代码**（`compile_prompts.py:313` 因 fallback 本身就是合法枚举而恒假 → **静默降级**，违反「写错枚举会被拒收」）。
    ⏳ **这 5 条尚未修**，修法带行号写在 `compiler-robustness.md`。
  - 🐛 **新增踩坑 #38**（`generate_videos` 的 `target` 是**扁平** `{"scope":"scene","ids":[...]}`，试错 3 次）。

- v3.6.11 / 2026-10-16 / ⭐⭐ **端到端全链实测结论（`smoke-test`：1 场 2 镜，14 个环节全通）**。
  - 🎬 **成片**：`smoke-test/renders/episode_1/tl-f36f1c3a/final_cut.with_narration.no_subtitles_loudnorm.mp4`
    —— **1080×1920 / 30fps / 10.33s / 不烧字幕 / 带 BGM 与本地旁白 / −14.3 LUFS**。
  - ✅ **本轮实测确认「能跑」的（之前多为读源码推测）**：
    ① `compile_script_plan.py` 的产物**真能投进 ArcReel**（`upload_source`→写 drafts→登记资产→`open_draft`→`promote_draft`→`confirm_script_review` 全过，正式脚本已生成）；
    ② `compile_prompts.py` 的产物**真能被接受**（`patch_episode_script` 返回 `problems: []`、`warnings: []`）；
    ③ **本地 TTS 换掉云端全程不改 ArcReel 一行代码**（`versions.json` 那 5 个值 + 物化端点）；
    ④ BGM 上传**自动算增益**（实测 2.0893，EBU R128 折算）；
    ⑤ `create_timeline` / `edit_timeline(insert_bgm)` / `render_final_cut` 全过。
  - ⚠️ **三个"看着像问题、其实不是"**（下次别误判）：
    1. **E1S02 物化报 422**「旁白已超出实际媒体边界」→ 它只有 `dialogue` 没有 `voiceover`，**`use_tts` 本就不适用**。判据：`read_timeline` 的 `clips[].narration` 是否 `null`。
    2. **成片看着"动作少/像静止"** → 抽帧量化：相邻帧差 **7.68 / 3.57 / 2.71 / 2.95 / 8.32**（**确实在动**），但**首帧 vs 末帧只有 3.06** —— 因为生产稿写的是「数钱一遍**又回到起始姿势**」，首尾天然相似。**这是导演设计问题，不是链路问题**。
    3. **成片 −19.5 LUFS** → `render_final_cut` **不做响度归一化**（踩坑 #28 第三次验证），`loudness.py` 修成 −14.3。
  - 🐛 **补踩坑 #36**（`tts_actual_duration_seconds` 必须逐条 `ffprobe` 实测，照抄 → 物化 422）/ **#37**（纯台词镜不做 `use_tts` 物化）。
  - 📌 **动作幅度的经验**（供写生产稿时参考）：**别写"循环回原点"的动作**——首尾帧相似＝看起来没动；要写**朝一个方向的净变化**；`camera_motion` 别全 `Static`；关键镜**设尾帧**强制首尾有差异。
  - ✅ **v3.6.12 补验**：尾帧全链 ✅（末帧 vs 尾帧图 = **2.53**）· 返工闭环 ✅（机制查清，见 #38）· `reference_video` 骨架 ✅（源码核实+计划实测）。
  - ⏳ **仍未验**：`>2` 镜的批次 · `reference_video` **端到端出片**。

- v3.6.10 / 2026-10-16 / ⭐ **冒烟测试端到端跑通**（用户指令：「新建一个项目，弄一两个镜头把所有功能都走一遍」）。
  - 📝 新建 `smoke-test`（1 场 2 镜），**本地路径 ④⑤ 全过**：`compile_script_plan.py` → `upload_source`/`open_draft`/`promote_draft`/`confirm_script_review`（正式脚本已生成）→ `compile_prompts.py` → `patch_episode_script`（**零问题**）。
  - ✅ 资产图 3 张 / 分镜图 2 张 / 旁白 2 条（IndexTTS）全部成功；旁白四处同改的 artifact key 格式与实测记录一致。
  - ⚠️ **本地路径也绕不开 `upload_source`**（`promote_draft` 要 `source/episode_N.txt`），已写进 ④ 正文；ⓠ 表格补「`use_tts` 必须同时给 `audio_backend` 否则 422」。
  - 🐛 **补踩坑 #34**（工具参数名不统一：`episode_id` vs `script` vs `script`+`target`）/ **#35**（`overview` 只能走 MCP `patch_project`，REST 静默忽略）。
  - ⚠️ **视频仍在生成中**（~25 分钟/条）。

- v3.6.9 / 2026-10-16 / ⭐ **SOP 主干改成本地优先**（用户指令：「让 SOP ④⑤⑥ 默认就走本地」）。
  - 🔀 **④⑤⑥ 重写** —— 从「云端为主 + ⑤-B 可选绕法」翻转成「**本地为默认 + 云端为备选**」：
    | 步 | 现在（默认） | 备选（云端，折在正文里） |
    |---|---|---|
    | **④** | `compile_script_plan.py` → `open_draft`→`promote_draft`→`confirm_script_review`（**正式 API**） | `upload_source` + `generate_script_plan` |
    | **⑤** | `compile_prompts.py` → `patch_episode_script`（**正式 API**） | `generate_episode_script` |
    | **⑤-B** | 生成（`custom-1` 本地）+ **旁白用 `make_voice.py`** | `generate_narration_audio` |
    | **⑥** | **默认跳过**（本地编译已把 `utterances` 填进 script_plan） | `fill_utterances.py` |
  - 📌 **⑤-B 改名**：原「全免费模式（文本 + 旁白都免费）」→ **「生成 + 旁白（默认走本地）」**，因为文本两步已并进 ④⑤ 主干。
  - 📌 **⑦ 内容确认**同步改：本地路径的确认就是 ④ 的 `confirm_script_review()`。
  - ⚠️ **保留的两条硬约束没动**：`source_kind="screenplay"` 漏了会按小说改编改写台词；`patch_episode_script` 的 `fields` 必须嵌套对象。
  - ⚠️ **仍是同一句提醒**：本地路径**端到端没跑过** —— 第一次真跑拿一集小样。

- v3.6.8 / 2026-10-16 / **把「全本地」写成一条完整链路**（用户问：「现在流程是什么，有没有写进 nice 里，都在本地了吗」）。
  - 📝 **`free-mode.md` 新增 §零-B「完整链路」** —— 8 步的表：**谁做 / 用什么 / 验过没有**。原来只有零散技巧，**没有一条完整流程**。
  - 🐛 **修掉一个过时标注**：⑤-B 表里 `compile_prompts.py` 还写着"⏳ 没写"，实际 v3.6.7 已写完。
  - ⚠️ **诚实定性（这次问出来的）**：
    ① 三个新脚本**只挂在 ⑤-B（可选路）**，SOP 主干 ④⑤⑥ **一个字没提** —— 想全本地**必须显式走 ⑤-B**；
    ② **ArcReel 的后端配置没动**（实测仍是 `dashscope/qwen3.7-max` + `dashscope/qwen3-tts-flash`）——
       但因为**绕过了对应工具**，那两项**根本不会被调用**；图/视频仍是 `custom-1` 本地；
    ③ **端到端从没连着跑过**（每个脚本单独验过，8 步没串起来跑过一条）。

- v3.6.7 / 2026-10-16 / ⭐ **本地提示词打通（`compile_prompts.py`）—— "分镜/提示词/生成全本地"四块齐了**
  （用户指令：「提示词学我上午跟你的来参考呀」= 用上上午收进来的那套提示词资产）。
  - 🔍 **先摸清真实产物的结构**（`duangong/scripts/episode_1.json`）：
    `image_prompt{scene, composition{shot_type, lighting, ambiance}}` + `video_prompt{action, camera_motion, ambiance_audio}`。
  - ⭐ **发现核心难点**：生产稿写**中文**（`中近景→特写` / `缓推` / `手持轻微跟随`），而 ArcReel 的 `shot_type` / `camera_motion` 是**英文枚举**（9 个 / 16 个）。
    **写错枚举 = 拒收或静默降级** —— 所以脚本内置两张映射表（**顺序即优先级**：先长词，"中近景"必须先于"近景"命中）。
  - 📝 **新增 `scripts/compile_prompts.py`**：复用 `compile_script_plan.py` 的解析，产出 `{scene_id: {image_prompt, video_prompt}}`。
    - `scene` = 官方四层（主体→环境→光线→氛围）的叙述句；`@[角色名]` **只指认一次**
    - `lighting` **只放光**（❌ 不拼动作 —— 初版把 `frames.mid` 拼进去了，是错的）
    - `ambiance` **只取光的效果**（光斑/反光/阴影/尘埃）—— 这条筛选规则**来自 [`visual-taxonomy.md`](visual-taxonomy.md) 末节转写表**（官方要"可观察的环境效果"，不要抽象情绪词）
    - `ambiance_audio` ← 内部时间线「环境音」列
    - 统一清理：**去导演术语**（禁术语铁律）、**锚换真名**（`C1 老张` → `@[老张]`，❌ 不能只删 `C1`：会留残句）、去表头残留
  - ✅ **实测**（`duangong` 生产稿）：**18 镜全部编译 · 景别/运镜全部落在枚举内**（用到 4 种景别 / 4 种运镜）。
  - ⚠️ **诚实说明差距**：机械拼接 ≠ 模型润色。真实产物是**一句连贯叙述**（"@[老张]坐在铺着发白塑料台布的方桌前，身体微向前倾…"），
    本脚本产出的是**碎句拼接**（信息全、枚举对、无术语，但不够流畅）。要更顺有三种选择：人工过一遍 / 走 `generate_episode_script` 让云端重写（那就付费了）/ 后面接本地 LLM。
  - ⏳ **未做**：两个编译器的产物**都没投递验证过**。

- v3.6.6 / 2026-10-16 / ⭐ **本地分镜打通（`compile_script_plan.py`）—— "分镜/提示词/生成全本地跑"落地**（用户指令：「那就c」）。
  - 🎯 **问题**：`generate_script_plan` 走云端文本模型（付费），但**拆镜的活 SOP① 已经做完了** ——
    v5.2 生产稿的走表 + 逐镜块 + `exec` 就是切分结果。缺的只是「把它转成 JSON」这一步。
  - 📝 **新增 `scripts/compile_script_plan.py`**：解析生产稿的**四块**（总账 / 档案锚 / 走表 / 逐镜块），
    输出 `{title, scenes[{scene_id,duration_seconds,segment_break,characters_in_scene,scenes,props,scene_description,utterances,source_text}]}` + **对账报告**。
    - 档案锚把 `C1`/`S1`/`P1` 换成**真名**（⚠️ 不能直接删锚 ID：`C1 的两根手指` 会变成残句「 的两根手指」—— 实测踩到）
    - `utterances` 从 `exec.dialogue`（含 `C1老张："…"／林娟：「…」` 拆解）/ `narration_vo`（**去掉给自己看的批注**）来
    - `segment_break` ← `entry.type == environment_anchor`；`source_text` ← `covers` → 总账
    - `scene_description` 按 SOP② 映射表合成，**自动去导演术语**（禁术语铁律）
  - ✅ **实测**（`duangong` 生产稿）：**18 镜全解析 · 总账 8 段全覆盖 · 无告警**；
    **与 ArcReel 真实 `script_plan` 逐字段比对：我多的 0 个，我缺的只有 `image_prompt`/`video_prompt`/`generated_assets`**
    —— 这三个是**下游阶段**（提示词编写 / 生成后）才填的，script_plan 阶段本就该没有。
  - 📝 **`SKILL.md` ⑤-B 重写**：从「可选/应急通道」改成**本地化模式**，并修正两处旧说法 ——
    ① 文本两步走的是**正式 API**（`open_draft`/`promote_draft`/`patch_episode_script`）**不是改文件**，**升级不会坏**；
    **只有 TTS 那步**是改内部文件（脆）。
    ② 旧文写「`text_backends` 没有任何自定义入口」**不准** —— custom endpoint **框架支持** `media_type: "text" | "audio"`
    （`lib/custom_provider/endpoints.py:84`，有现成 spec `openai-chat`），只是本机没配 LLM 服务（Ollama 未装、端口全关）。
  - ⏳ **未做**：`compile_prompts.py`（成品剧本 → `image_prompt`/`video_prompt`）还没写；编译产物**没投递验证过**。

- v3.6.5 / 2026-10-16 / ⭐ **本地旁白打通（IndexTTS 2.5）—— 云端付费的最后一块也拿掉了**（用户指令：「先弄a」）。
  - 🎯 **背景**：图 / 视频 / BGM 早已本地免费，只剩**旁白 TTS** 与 ArcReel 内部的**文本两步**走云端。
    本次把 **TTS** 这块解决 —— 而且用的模型**比云端那个还好**。
  - 🔍 **发现**：WanGP `defaults/` 里早就有 TTS 定义 —— **`index_tts25`**（IndexTTS 2.5）、
    `qwen3_tts_base/customvoice/voicedesign`、`index_tts2`。**权重没下过，所以一直没用上**。
  - ✅ **实测通过**（2026-10-16）：
    | | |
    |---|---|
    | 单句耗时 | **9–10 秒**（视频是 25 分钟/条） |
    | 输出 | WanGP 原出 22050 Hz → 转码 **24000 Hz / 单声道 / pcm_s16le** ✅ |
    | 音色 | 用 `duangong/audio/segment_E1S01.wav` 克隆（项目里已有的云端旁白） |
    | **情感标签** | ⭐ `[sadness]` **真的被识别**：`detected emotion from keywords: 'sadness' -> {'sad': 1.0}` |
    | 权重 | 首次自动下 `IndexTTS25_GPT_bf16`（**1.63 GB**）+ 若干小文件 |
  - 📝 **新增 `scripts/make_voice.py`**：WanGP `index_tts25` → 自动转 ArcReel 格式。中文 + **8 种情感标签**
    （`happy`/`angry`/`sad`/`afraid`/`disgusted`/`melancholic`/`surprised`/`calm`）+ 语速控制 + 音色克隆。
  - 📝 **`free-mode.md` 新增 §2.0**（怎么造本地音频）+ §四代价里「TTS 得自备引擎」→ **✅ 已解决**。
  - ⭐ **关键机制**（源码 `lib/speech/narration_delivery.py:75`）：`tts_basis_digest` **只由 5 个值决定** ——
    `text` / `provider_id` / `model_id` / `voice` / `speed`。**写什么名字都行，只要两处一致** →
    **换本地 TTS 不用改 ArcReel 任何代码**。
  - ⏳ **未做**：还没把本地音频真正替进某个项目的 `versions/audio/` 并渲染验证（§二 的「四处同改」仍是 HW 层面未跑）。

- v3.6.4 / 2026-10-16 / **新增【模板 F · 视觉规格】—— 把人家泡过的风格卡灌给 ArcReel**
  （用户指令：「我要的是 ArcReel 生成的质量再加一层，给他提示词模板，这是之前人家就已经泡过的内容了」）。
  - 🎯 **定位**：ArcReel 写提示词已经很好（实测 `duangong`：我们给「西窗斜光…虎口有茧」→ 它扩写出「约 3500K 橘光 vs 5000K 冷灰、浅景深、尘埃翻飞」），
    **但它只扩写、不判断**（实测 `lao-zhang-pension`：我们误写「吉卜力动画风格。」进画面描述 → 它照单扩写进 `lighting` 字段）。
    **F 就是"在它生成的规格上再加一层"的落点**：模板 A/B/E 管**纪律**（怎么写），**F 管"这部片该长什么样"**。
  - 📝 **`skill-bridge.md` 新增【模板 F】**：骨架（取景/色板/光线/材质/必须保持/⛔禁止/可替换）+ **2 个填好的例子**
    （`portrait-quiet-luxury-studio`、`cinematic-anime-night-city`）+ **字符预算硬约束**。
  - 🔧 **`build_instructions.py` 加 `--extra <文件>`** —— F **每片不同**（从 39 张卡里选 1 张填），不能像 A–E 那样硬编码进 skill-bridge.md，所以走外部文件。
  - ✅ **实测字符**：`A+B+E = 3353` → **`+F(205) = 3560 / 4000`** ✓（F 上限 600，余量充裕）。
  - ⚠️ **不抄卡的英文 `template`** —— 只取 6 个字段（`trigger`/`not_for`/`visual_dna`/`composition_light_color_material`/`boundaries`/`anti_patterns`）转写成中文。
  - 🔌 已挂进 SOP ② 的「②视觉」段。

- v3.6.3 / 2026-10-16 / **补上「提示词」的最后一环：官方四层 ↔ 12 维词库的转写层**（用户指令：「提示词那一块拉满」）。
  - 🔍 **盘点结论**：链路已有 6 环 —— 方向（§六 四问 + 39 卡）· 词汇（185 标签）· 检索（`img-gen-prompts`）· 结构（模板 A/B/E）· 落地（`style`/画面描述/`Avoid`）· 验证（`check_contract.py` + `get_prompt_preview`）。
  - 🕳️ **找到的真缺口**：ArcReel **官方** `image_prompt_writing_guide.md` 规定的**四层骨架**（主体→环境→光线→氛围的**连贯叙述句**）
    与我们刚收的 **12 维词库**在**两个文件里各说各的，没有互相指认** —— 容易按 12 维平铺写、忘掉官方骨架。
  - 📝 **`visual-taxonomy.md` 新增末节「从标签到画面描述（转写规则）」**：
    ① **四层 ↔ 12 维对应表**（哪个维度喂哪一层）；② **转写总铁律**（写可观察事实，不写标签名）；
    ③ **`lighting` 15 条逐条转写**（官方点名的中文写法就是标准答案：轮廓光勾边 / 丁达尔光柱 / 大面积暗部只留一束主光…）；
    ④ **`camera_lens` 13 条**（官方明说这一层**可以带摄影质感术语** —— 是唯一允许带术语的地方）；
    ⑤ **`mood` 15 条 ⚠️ 必须转成可见信号**（官方要求 `ambiance` 避免抽象情绪词：`tense` → 「空气凝滞无风、指节发白」）；
    ⑥ `composition`/`color_palette`/`scene` **基本直译**，只两个例外要写量化；⑦ `visual_style` **走 `style` 字段、不进画面描述**。
  - 🔗 **`skill-bridge.md` §四 冲突清单补 3 条 `img-gen-taste`**：英文模板（照抄＝噪声）/ `creative_spec` 12 字段（**不做**，我们的下游是 ArcReel 不是那个检索器）/ `validation_status` 的真实含义（= 语料有证据，**≠ 验证过效果好**）。
  - 🔌 **挂进 SOP ②**：12 维那段下补一句「骨架仍用官方四层，12 维是词库不是替代」+ 指向转写表。

- v3.6.2 / 2026-10-16 / **整套收进公开数据集资产**（用户指令：「我的提示词收的很细，我觉得你应该全部吸取，下次写提示词就会好弄一点」）。
  - 📥 **`references/visual-taxonomy.md`（新增）** —— `oip-visual-v2` 的 **12 维度 / 185 标签全中文速查**，
    **每维标出该落 ArcReel 哪一列**（主体→画面描述 / `visual_style`→`style` 字段 / `lighting`→`composition.lighting` /
    `quality_flags`→`Avoid:` 行 …），含 **13 个概念映射**（`cyberpunk` → 未来感+霓虹光+霓虹色）+ **5 条否定词**。
    ⭐ **`min`–`max` 字段 = "写多细"的量化口径**（`subject_type` 1–3、`visual_style` 1–2、`lighting` 0–3…），SOP ② 已改成逐维填够。
  - 📥 **`references/vendor/img-gen-taste-cards/`（新增）** —— 39 张风格卡**原文**（10 个文件 77KB）+ README（三条使用边界 + 39 卡索引 + 与 9 种影视风格的对照）。
  - 📥 **`references/taxonomy/`（新增）** —— 三个 json 副本：`oip-visual-v2.json`（词表）/ `oip-visual-v2-intent.json`（95 条别名 + 概念 + 否定词）/ `public-corpus.json`（计数）。
  - ⚠️ **三条铁律写进文件开头**（不收进来反而没这风险）：① **索引词 ≠ 提示词**（`visual_style:cinematic` ＝「电影感」，
    正是 ArcReel 的模型噪声）② **标签是检索入口**，不是画面内容 ③ `min/max` 是粒度标准。
  - 🐛 **踩坑 #29 扩写**：原来只写"别抄 `img-gen-prompts` 的提示词文本"，现补上**"也别抄词表标签名"**（同一个坑的两副面孔）。
  - **规模**（作者公开数据集，`dataset_version 2026-10-16-0906`，CC BY 4.0）：21,168 源提示 / 35,900 图 / 2,075 视频 / 42,334 翻译 / 248,046 提示词标签。
  - 🔌 **挂进 SOP（收进来不算数，挂上才会被加载）**：SOP ②「②视觉」段 + **ⓠ 的 `style` 项**都指向了 `shoot-baseline.md` §六 四问与 `visual-taxonomy.md`。
  - ✅ **顺带补齐 Ref2VA 的尾帧能力**（另一个对话报的缺口，本次查证属实）：`h3-local-r2v.json` 原缺三处声明 →
    已补 `inputs.last_frame` / `submit.body.image_end` / `capabilities.last_frame`，并 `PUT /api/v1/custom-endpoints/3`（**key = `ce-3`**）生效。
    **查证依据**（不是猜的）：`WanGP/models/minimax_h3/minimax_h3_handler.py:109` 的 `REF2VA_INFOS` 明写 `image_start` / `image_end`；
    `:653` `"image_end_frame_position": True` 在 H3 主分支（`REF2VA_INFOS if reference_mode else FL2VA_INFOS`，**ref2va 与 fl2va 共享**）；
    `:511` 那个 `False` 属 **Viggle** 分支。shim 侧 `shim.py:278` 本来就无条件处理 `image_end`，无需改。
    ⚠️ **PUT 的 body 是定义本身平铺**（不是 `{"definition": ...}` 包装）—— 包装会报 `unknown_field: definition`。备份 `h3-local-r2v.json.bak-notail`，runtime 副本已同步。

- v3.6.1 / 2026-10-16 / **吸收 `img-gen-taste` 的风格卡纪律**（用户指令：「把你觉得好的东西先吸取为自己的东西，没吸取的给我判断」）。
  - 📥 **只吸收四问，不接它的库** —— `img-gen-taste`（美术方向层，39 张风格卡）的卡字段：
    `触发` / **`不适用`** / 视觉DNA / 构图光色材质（**带数值**）/ **`边界`（可替换 vs 必须保持）** / **`反模式`**。
    我们的 9 种影视风格与它那 39 张（摄影/广告/插画题材）**不是一套体系**，所以**取思考动作、不取卡内容**。
  - 📝 **`shoot-baseline.md` 新增 §六「选风格四问」**：① 只说了什么（别自动加没说的）② 什么时候不该用 ③ 最容易被什么毁掉 ④ 哪些可换 / 哪些必须保持。
    ① 直接对着「断供」那次自己编 `style` 文本、加了模型噪声词、渲成 2D 卡通的事故写的。
  - 📝 **`visual-design.md` §一 加「能给数值就给数值」**：形容词是噪声，数值（占比%/机位/焦段/光源数）才是约束。附同一句话的两种写法对照。
  - ⏸️ **没吸收、留给用户判断的**：39 张卡用不用 · 要不要建我们自己的风格卡库 · `creative_spec` 12 字段做不做 ①→② 的中间契约 · Ref2VA 尾帧支持补不补。
  - 🧹 顺手删掉版本记录里 **重复的两组标题行**（v3.5.2 ×2、v3.5.1 ×2 —— 同一段写了两遍）。

- v3.6 / 2026-10-16 / **改名 `nice-skill` + 收拢运行环境 → 自包含**（用户指令：「把这个 skill 合并在一起，取个新名字叫奈斯 skill」）。
  - 📛 **改名**：`scriptwrite-arcreel` → **`nice-skill`**（`mv`，不是新建；旧目录名已不存在）。SKILL.md 的
    `name` 已改，`description` 加了「【奈斯 skill】ArcReel 视频生产一站式」+ 触发词 `奈斯skill` / `奈斯`。
  - 📦 **新增 `runtime/`** —— 把散在 `<WORK_ROOT>\` 的运行环境资产收成**权威副本**：
    `arcreel-h3-shim/`（本地模型接入层）、`arcreel-local-patches/`（7 个源码补丁）、
    `video_dispatcher.py`（批量调度器）。附 `runtime/README.md` 写清**恢复顺序**与**副本会漂移**。
  - 🔧 **断掉 3 处硬编码路径**：`sys.path.insert(0, r"<WORK_ROOT>")` → `os.path.dirname(os.path.abspath(__file__))`，
    同时把 `mcp.py` 收进 `scripts/`。**验证过**：3 脚本能启动 + 实调 `list_projects` 返回 8 个项目。
  - ⚠️ **`runtime/` 是「权威副本」不是运行位置** —— 实际跑的东西仍在 `<WORK_ROOT>\`；
    **搬走会弄坏 docker-compose 的 7 条相对路径挂载**。这一条在 `runtime/README.md` 和 SKILL.md 顶部都写了。

- v3.5.2 / 2026-10-16 / **审计收尾**（用户追问「还有 bug 吗」，补了"脚本输出"这一层）。
  - 🐛 **`timeline-delivery.md` 没标「哪些 op 脚本支持」**：`apply_timeline.py` 只实现 **8 种**，
    文档却列了 12 种 —— **`move` / `insert` / `set_bgm` / `delete_bgm` 没有入口**，设计稿里写了也不生效。
    已加「脚本」列逐个标注 ✅/❌。
  - 🐛 **两个脚本的「说话人判定」规则不一致**：`check_contract.py::is_speaker_line` 排除了 `「」『』` 和 `】`，
    `fill_utterances.py` **没有** —— 同一份剧本可能出现「check 说不算说话人、补词脚本却当说话人」。
    已把 `fill_utterances.py` 改成与 check **逐字一致**的独立函数（带注释声明「必须与 check 一致」）。
  - ✅ **新验一层**：`apply_timeline.py` 对全部 **8 种** op 生成的字段**全部符合 schema**
    （`set_transition` 的 transition 对象、`set_trim` 的 TrimSpec、修好的 `delete` —— 都对）。
  - **审计到此覆盖**：路径 136 条 / MCP 工具名 29 个 / 5 个脚本的调用名+参数名 / 17 条阈值 /
    27 条带行号源码出处 / 8 种 op 的生成字段。**静态能查的基本查完了。**

- v3.5.1 / 2026-10-16 / **「契合 ArcReel」全量审计**（用户指令：「查下 sop 还有啥 bug，要很好地契合上 ArcReel」）。
  - 🐛 **踩坑 #32 · `edit_timeline` 增删移动 op 名后缀写错**：`delete_clip` → **`delete`**（`insert_clip`→`insert`、`move_clip`→`move`）。
    改了 **3 处**：`scripts/apply_timeline.py:73`、`SKILL.md` 的 12 种操作列表、`references/timeline-delivery.md` 的表格。
    **照着旧写法做，整批原子提交会被 schema 全拒**。教训写进踩坑：**核实过 ≠ 改过** —— v3.3 时我核实过 op 名清单是对的，但没回头搜旧写法，于是脚本与另两份文档一直是错的。
  - 🐛 **`qc.md` 的 `grid.py` 拼图命令必然失败**：5 个输入配 `--cols 3 --rows 2`（需 6 张），且静态图时长为 0 会撞 `trim=duration=0.000`（**就是踩坑 #25**）。
    **实测复现**。已换成 ffmpeg `xstack` 的写法（含竖版格子的显式宽高）。
  - 🐛 **`arcreel-contract.md` 源码路径写错**：`lib/script/data_validator.py` → **`lib/project/data_validator.py`**（`_validate_utterances` 在 `:1087`）。原路径不存在。
  - 🐛 **`sound-design.md` 的 `make_bgm.py` 命令缺解释器**：已补 `"<WANGP_ROOT>/env_venv/Scripts/python.exe"`（踩坑 #27 说过，但这处没跟着改）。
  - 🐛 **`fill_utterances.py` 不带参数直接 Traceback**：已加 usage 检查，与其他 4 个脚本统一。
  - ✅ **覆盖面**（审计结论，非抽样）：136 个路径引用逐条解析（**只有 1 条缺失**，即上面的 data_validator）；
    5 个脚本的 MCP 调用名+参数名对照真实 schema **全对**；**29 个 MCP 工具名全对**；
    `arcreel-internals.md` 的 **17 条阈值引用逐行逐值全对**；另核 27 条带行号的源码出处，**除上述 2 条外均属实**。

- v3.5 / 2026-10-16 / **新增「全免费模式」+ 视频分辨率实测**（用户指令：「要写进 skill」）。
  - ⭐ **新增 `references/free-mode.md`** —— 绕过云端文本与 TTS 的完整方法。**在 `sheet-lab` 端到端实测通过**：
    手写 `script_plan` JSON 绕开 `generate_script_plan`、手写提示词走 `patch_episode_script` 绕开
    `generate_episode_script`、本地 wav 替掉 `versions/audio/` 绕开云端 TTS。
    - **两个致命细节**（错一个项目就整个不可读）：artifact key 的 base64 必须用**紧凑 JSON**
      （`separators=(',',':')`；带空格会被判 `invalid key`，manifest 全废）；
      `tts_basis_digest` **不是文件 hash**，要调容器内 `build_narration_audio_basis_from_canonical_text` 算。
    - **铁证实验**：把某条音频换成等长静音，重渲染后该段 RMS 从 1570 掉到 14.8，其余段不变 —— 证明读的确实是放进去的文件。
    - SKILL.md 新增 **§⑤-B 全免费模式**（含"日常不走这条"的边界），参考文件表挂上。
  - ⭐ **视频生成分辨率提高**（另一件独立的事）：改 `<WORK_ROOT>\arcreel-h3-shim\shim.py` 的
    `RESOLUTION_BY_ASPECT`，`480x832 → 704x1280`。实测分镜视频 **864×480 → 1280×704**（面积 2.17 倍）、
    画面明显更锐；**代价单条 ~6 分钟 → ~25 分钟**。显存 4532/8188 MiB，8 GB 卡扛得住。
    ⚠️ **SKILL.md 里旧的「视频 421 秒/片段」估算已过时**。备份在 `shim.py.bak-480`。

- v3.4 / 2026-10-16 / **接入 `img-gen-prompts` 视觉参考检索**（用户指令：「把检索接进 ArcReel 分镜 SOP」）。
  - ⭐ **新挂载点：SOP ② 契约层的「视觉」小节** —— 与 `top-photography-master`（布光焦段）/ `cinematic-camera-script`（运镜构图）并列。**写画面描述前**先跑：
    `python "<CLAUDE_CONFIG_DIR>/skills/img-gen-prompts/scripts/oip.py" search --intent "<这个镜头要什么>" --limit 8`
    从 **21168 条真实提示词 + 35900 张成品图**里查「这个镜头该有什么具体元素」—— 陈设／材质／光源方向／色板。
  - ⚠️ **收录时查出的格式冲突（前提三）**：它的输出是给 Midjourney／SD 的**通用英文提示词**。实测首尾是 `Ultra realistic cinematic …` / `Hyper detailed, 8K, cinematic realism, no CGI or anime` —— **`cinematic` 就是「电影感」**，正是 ArcReel 定义的**模型噪声**，照抄会踩 `check_contract.py` 的**空泛词黑名单**。
    → **铁律：只取中间段的可观察物理元素（正是 v5.2 铁律二/六要的东西），首尾形容词堆一律剥掉。** 冲突表进 `skill-bridge.md` §四。
  - **接线四处**（按「必须同时出现在参考表 + SOP 步骤」的规矩）：① SOP ② 视觉小节（触发点）② 参考文件表新增「🔗 外部 skill 依赖」节 ③ `skill-bridge.md` §三 映射总表 + §四 冲突清单 ④ 踩坑 **#29**。另有五层接线表、与其他 skill 分工表各加一行。
  - **依赖**：环境变量 `OIP_REPO_ROOT` → `<CLAUDE_CONFIG_DIR>\open-image-prompts`（写在 **`<CLAUDE_CONFIG_DIR>\settings.json`** 的 `env` 段 —— ⚠️ 本机 `CLAUDE_CONFIG_DIR=<CLAUDE_CONFIG_DIR>`，**不是** `~/.claude`）。skill 本体复制在 `<CLAUDE_CONFIG_DIR>\skills\img-gen-prompts\`，**离开 checkout 后靠它找数据**。
    ⚠️ **但 SOP ② 的命令里已带 `cd` 兜底** —— `oip.py` 的三级查找含 cwd 链，`cd` 到仓库即可定位，**不依赖这个变量是否生效**（改配置要重启，`cd` 立刻能用）。
  - ✅ **已实测（2026-10-16，`incense-ad-test` 项目）**：建了 `ad + reference_video + 9:16 + 15秒 + live_zhang_yimou` 的测试项目，用检索写了宋代香道广告的画面描述，`check_contract.py` **一次通过**（EXIT=0 ｜ 场次 1 ／ 画面描述 4 段 ／ 台词 4 条）。
    **实测暴露两条比预期更重要的东西，已写进 SOP ② 与踩坑 #30/#31**：
    1. ⛔ **意图必须用视觉标签词，不能用题材词** —— 「宋代香道 制香 香炉」→ `must_tags: []`、命中 6 条全不相关；换「突出手部 极近特写 侧光 暖色调 静物」→ **6/6 命中**。词表 `taxonomy/oip-visual-v2.json`（12 维 185 标签，**无题材维度**）。
    2. ⭐ **它的价值是「学写法粒度与结构」，不是「找同题材素材」** —— 库里没有题材级参考。原版 SOP 写成「查这个镜头该有什么具体元素」，**定位偏了，已修正**。
    3. ⚠️ **结果混有噪声** —— 评论/跟风文案、负面提示词列表、题材完全无关的条目都会出现在结果里，**score 高 ≠ 对口**，要扫一眼正文。
  - ⭐ **同轮补上「固定机位」的落点**（走完整 SOP 时才暴露）：`skill-bridge.md` 模板 B 的 `camera_motion` 16 值里**本来就有 `Static`**，但**「什么时候该故意不动」没写** —— 而模板 B 开头正写着「解决的问题：模型默认全 `Static`」，即**你不说模型也可能给你 Static，那是默认不是设计**。已在**模板 B 新增【何时故意不动】**：器物／手工艺／静物题材、动作不可打断、制造节奏方差、尾镜定格四种该用 Static 的场景 + 三条反例（该动的地方不动／连续多镜全 Static 说不出理由／把模型默认当自己的设计）。**落地走注入点⑤**，随模板 B 进 `generate_episode_script` 的 `instructions`。

- v3.3 / 2026-10-15 / **`duangong` 全线走通后回填**（成品剧本 → 投递 → 脚本规划 → 补台词 → 资产 → 宫格分镜 → 视频 → TTS 旁白 → 剪辑 → 成片 → 体检）。一路零失败。
  - 🐛 **修 `apply_timeline.py`**：`set_transition` 要的是 **TransitionSpec 对象** `{"type":..., "duration":...}`，脚本一直传**字符串** —— 第一次真跑就会 schema 拒绝。已兼容字符串简写（补默认 0.6s）。**踩坑 #25 同批**
  - ✅ **核实**：`apply_timeline.py` 的 **12 种 op 名与 ArcReel schema 逐字一致**（`delete_bgm`/`delete`/`insert_bgm`/`insert`/`move`/`place_narration`/`set_bgm`/`set_hold`/`set_reason`/`set_transition`/`set_trim`/`set_volume`）—— 此前只是"照文档写的"。19 种转场 token 也从 schema 拿到实证
  - ⚠️ **踩坑 #27**：`make_bgm.py` 必须用 **`<WANGP_ROOT>/env_venv/Scripts/python.exe`** 跑，系统 Python 缺 `diffusers`
  - ⚠️ **踩坑 #28**：`render_final_cut` **不做整体响度归一化** → 出片 −17.9 LUFS 不达标，必跑 `loudness.py` 后处理。**成片体检这一站不能跳**
  - 📌 **工具名订正**：建时间线的工具是 **`create_timeline`**（不是 `create_edit_timeline`），参数 `from="script"` + `name` + `episode`
  - 📌 **`read_timeline` 返回结构**：`result["edit_timeline"]["clips"]`（clips 在 edit_timeline 下，不在嵌套的 timeline 下）

- v3.2 / 2026-10-15 / **端到端跑通一遍后回填的 4 条**（项目 `duangong`，成品剧本 → 脚本规划 → 补台词）。
  - 🐛 **修 `check_contract.py`**：`classify()` 把「说话人独占行的下一行（台词）」当成了画面描述，
    于是台词被铁律五误判成「搬运」—— 一次误报 28 处，真违规只有 18 处。改为把台词行单独标 `dialogue` 消费掉。**踩坑 #21**
  - 🐛 **修 `build_instructions.py`**：模板名过滤只按 `startswith("--")`，`--call X --project Y` 的**取值**被当成模板名 →
    `❌ 没有模板 GENERATE_SCRIPT_PLAN`。改为跳过所有取值型 flag 的**下一个参数**。**踩坑 #22**
  - 🐛 **修 `fill_utterances.py`**：归属从「首个 `source_text` 命中即认领」改为「**最小覆盖优先**」+ 归属前清空（幂等）。
    触发条件是下面这条 ArcReel 行为：**踩坑 #23 · 新增 `arcreel-contract.md` §2.6**
  - ⭐ **新发现（ArcReel 行为）**：`generate_script_plan` 走 `preprocessor=normalize-drama-script` 时，
    会把**整份原文**挂到**第一个分镜**的 `source_text` 上（实测 E1S01 = 2366 字 ≈ 全文，其余 15 镜 60–260 字）。
    原补词逻辑会被它一次抢光全部台词 → 该镜混音 → `confirm_script_review` 报 `speech_admission`。
    修完实测：16 条台词全部正确落位、**零混音**。
  - ⚠️ **新增观察 · 踩坑 #24**：`instructions` 里的节奏纪律词会外溢进 `scene_description`
    （末镜出现「末镜情绪极致，特写老张脸」）。影响有限但属导演注释口吻，编译后人工扫末镜/开篇镜。

- v3.1 / 2026-10-15 / **补三个缺口**（用户指令：「缺口补上」）。
  - ✅ **BGM 造曲链打通（原本是我说"让交付说明变成假话"的那个洞）。端到端实测**：
    `WanGP stable_audio3_small` 造器乐 → `scripts/make_bgm.py` 上传登记 → `apply_timeline.py` 摆放。
    - **实测**：30s 器乐 wav，权重缓存后 **11 秒**出曲；上传回执 `{"id":"bgm-6a9b4d9b","gain":1.2735}`。
    - ⭐ **响度不用我们做** —— ArcReel 上传时自动算 EBU R128 增益统一到 −16 LUFS。`ffmpeg-skill loudness.py` 在这条链上多余。
    - ⭐ **MCP 没有上传工具**（只有只读 `list_bgm`），上载走 REST：`/auth/token` → `/projects/{n}/upload/bgm`。脚本已封装。
    - 副产品：WanGP 还有 `stable_audio3_small_sfx`（音效）、`ace_step_v1_5_xl` / `minimax_music3`（带人声的歌）。
  - 🔧 **尾帧：查明真相并修好两处代码** —— 我原先的判断（"设计缺陷，只能手填"）**是错的**：
    尾帧**刻意不进 PATCH 白名单**，因为**有专用端点**（`/shots/{id}/end-frame/{upload|select}`，快照复制防悬空引用）。
    - 真正的断点在**我们的本地 endpoint**：`h3-local.json` 只声明 `first_frame`，没声明 `last_frame` + `capabilities.last_frame`，
      于是 ArcReel **执行层静默丢弃**尾帧（`lib/custom_provider/capabilities.py` 的过滤）。
    - 已改：`h3-local.json`（`inputs.last_frame` + `capabilities.last_frame:true` + `body.image_end`）**并已 PUT 推送到 ArcReel 生效**（回读确认）；
      `shim.py` 已加 `image_end` → WanGP `settings["image_end"]`。
    - ⚠️ **还差 shim 重启**才生效（shim 是共享服务，未擅自动）。
    - ⭐ **这才是「画面衔接」的正解**：本地模型就叫 `MiniMax-H3-**FL2VA**`（First-Last 2 Video+Audio），
      首帧+尾帧一起约束、中间由模型插值 —— 比在提示词里写「与上一镜保持一致」强得多。
  - 📄 **参考生视频（`reference_video`）**：新增 `references/reference-video-mode.md` ——
    `video_units` 骨架、**两套时长档位**（按 unit 有没有 `@` 引用分）、`inspect_video_units`（抽帧联系表 + BLACK/CUT/FREEZE 信号，**storyboard 模式也值得用**）。
    ⚠️ **明确标注"读源码写的、未实测"**。
- v3.0 / 2026-10-15 / **虾评五份的收录 + 重合诊断 + 桥接**（用户指令：「收录进 vendor 并桥接，**还有诊断下会不会跟之前的 skill 重合了**，也要契合到 ArcReel 能使用」）。
  - ⭐ **先查重，再收录** —— 逐节比对 8 个 vendor + `v52/` + 自写 references 后，**五份里只有两份值得整份收，一份不收，两份摘出独有后删原文**：
    - **整份收**：`ai-image-qc`（完全独有）、`ancient-costume-guide`（独有但薄）
    - **摘出独有 → 删原文**：`seedance-video-director`（独有=阶段三**空间锚点卡**）、`vvge-shotlist`（独有=**色温情绪曲线 / 风格互斥负面词表 / 场景调度图**）→ 均进 `references/shoot-baseline.md`
    - **不收**：`AI短剧导演` —— Phase0/1/2/4 分别被 `topic-selection.md` / ArcReel 资产 description / `v52/scene-rhythm.md` / 我们的 `qc.md`+`ffmpeg-skill` 覆盖；唯一新的一条（字幕底部留 20% 净区）已摘进 `skill-bridge.md`
  - **⚠️ 关键教训**：我按**市场描述**判断这五个「都对症」，逐节比对后**三个是重复的**。描述里的「一致性锚点」「节奏设计」听着全新，一查 `v52/` 早就有且更细（如**母题轨**：它只列静态清单，`v52/concept-design.md` 要求「建立→变奏→打破」且第三次必须不同）。**「收外来」的前提是「先查重」，否则收进来只是第二份真相。**
  - **桥接（不是摆着）**：
    - 空间锚点卡 → **折进【模板 E】新增「空间基准法」**（参照物坐标 + 人物物理绑定 + 禁止「前中后」）
    - 色温情绪曲线 → **折进【模板 B】第三条**（钩子/铺垫/引爆/余韵 的 K 值速查）
    - `ai-image-qc` → **接进 `qc.md` 第二道闸**（量化质检：跨镜参数漂移）
    - 朝代考据 → 进 ⓠ 资产 `description`
    - ⭐ **风格互斥负面词表** → 进 ⓠ 的 `style` 项 + 新文件 `references/shoot-baseline.md` §三。**这是「2D 卡通」那个 bug 的系统化解法**（只加「真人」锚词原来只做了一半）
  - **新增冲突行**：vendor 那套「**图1~图N 全局锁定**」与 ArcReel 的 `@[名称]→图N` **是两套编号制，会撞** —— 一律用 ArcReel 的。
  - ⛔ **重复的删掉了**（用户指令「重复的取舍掉吧」）：`vendor/seedance-video-director/` 与 `vendor/vvge-shotlist/` **原文已删** —— 两份重复占比 >85%，独有部分摘进 **`references/shoot-baseline.md`**（含 skill_id，可 2 虾米重下）。**「收全份 + 台账注明只用哪节」是我给自己找的折中，回避了"删"；对真重复的东西，正确动作是摘出独有部分后删掉原文 —— 注释挡不住第二份真相。** 理由详见 `vendor/PROVENANCE.md` §一-B。
  - **实测有效**：`ai-image-qc` 批量跑「断供」9 张分镜图 → **色温比 0.004→0.975、亮度 7.6→121.0**，跨镜漂移一眼可见（同场次内的差异才是缺陷）。此为**此前只能靠肉眼拼图**的检查。
  - 合计花费 8 虾米（余额 28→20）；凭证与**已购买清单**存进 memory `reference_xiaping_api`，**防重复扣币**。
- v2.9 / 2026-10-15 / **按缺口外采两个 vendor + 补一项建项目决策**（用户指令：「按建议动作改」，源自「你网上看看有没有 skill 能给他互补的」）。
  - ⭐ **收录 `vendor/ffmpeg-skill`（MIT，GitHub ★1948，42 脚本）** —— 补「成片质检 + 声音处理」，**并把我自写的 ffmpeg 片段全部换掉**（`qc.md` 里的 `ffprobe`/`volumedetect`/`ffmpeg tile` 一律改调 vendor）。这是「通用手艺层不自己写」第一次真正贯彻到质检层。
    - **实测有效并当场查出真缺陷**：`check.py 成片.mp4 --platform tiktok` → `FAIL true peak -0.9 dBTP（上限 -1）` —— **我们已交付的 usb-secret 成片真峰值超标，平台侧会削波**，此前从未发现。
    - `grid.py` 能直接吃静态 PNG → **替代我手工拼的 contact sheet**，还会把文件名烧进格子。
    - ⚠️ 上游**无中文平台预设**（只有 youtube/shorts/reels/tiktok/…），抖音用 `--platform tiktok`，视频号/小红书走 `custom`。**不改 vendor 去加预设**（那是改写）。
    - 收录方式与其余几份不同：从 GitHub 直取、**固定 commit `f62e7d0`**、**丢掉 23MB 非功能性内容**（演示视频/README 配图/上游自用测试），保留全部功能性内容。详见 `PROVENANCE.md`。
  - 收录 `vendor/sfx-downloader` → `sound-design.md` 的「没有音效素材库」变成「素材能拿到，但进不去 ArcReel」（只在剪映草稿那条路有用）。
  - ⚠️ **`grid_storyboard` 进 ⓠ 建项目决策清单**（第 5 项）。**核实后确认：它和 `narration_delivery` 都不在 MCP `patch_project` 的 settings 白名单里** → 对 Agent 路径是「建时定音」，想开宫格没开就只能回 Web UI。
  - **排除候选全部记进台账**（避免重复踩）：`audio-design`（空壳体验版，1.2 元/次）、`short-drama-score-pack`（付费音乐 MCP 客户端）、`dewan-video-qc`（半个壳，改收上游本体）、`storyboard-9grid`（**不对口** —— ArcReel 的宫格是省钱层不是叙事层）。虾评最对口的 4 个（AI短剧导演 / Seedance视频导演的空间锚点卡 / AI生图质检诊断 / 古风角色一致性）**全卡在 API Key**，待补。
  - **BGM 造曲仍是硬缺口**：市场上全是付费 API 客户端，唯一免费路是 WanGP `stable_audio3_*`（权重未下）。
- v2.8 / 2026-10-15 / **治「画面衔接」——A1+A2 模板 + C 常量补丁**（用户指令：「改 A1 + A2（免费、立刻验证），然后 C，尾帧先别管」）。
  - **A1+A2 → 新增 `instructions` 模板 E「首帧纪律 + 跨镜连续」**（`references/skill-bridge.md`），并入 `generate_episode_script` 的模板组（A/B/E）。修掉的是**两个无人负责的技术性根因**：
    - `script_models.py:132` 只说 `image_prompt.scene` 是「画面静态描述」，**从没规定这一静态帧该画动作的哪一刻** → 模型默认画「动作已完成」，视频就没动作可演。→ **首帧纪律**：必须画「即将发生前」。
    - `reference_image_numbering.py:36` 明令上一分镜图 **「只参考构图与色调」** → 人物位置/姿态/朝向/光向全靠自由发挥。→ **跨镜连续**四条 + 禁止项。
  - ⭐ **A1+A2 验证方式（免费、不写项目）**：用 ArcReel 自己的引擎空跑 `text/drama_prompt_authoring` 模板。
    实测 **不带 = 3091 字符且无「附加指令」分节；带 = 5126 字符，增量 2035（正文 2026 + 标题 9），`ins in rendered == True` 逐字相等**。
    注意：容器里必须用 `/app/.venv/bin/python`；`generate_episode_script` 的 `dry_run=true` 在「无待编写条目」时会被闸门先挡掉，不适用。
  - **C → 已落地的本机补丁**（`deploy/local-patches/`，已验证生效）：
    - `reference_image_numbering.py`：`"只参考构图与色调"` → `"作为上一镜的直接延续：构图与色调保持一致，且人物位置、姿态、朝向、光源方向须与上一镜吻合"`
    - `generate-storyboard_SKILL.md`：ArcReel 自带 skill 文档同步 3 处口径（**代码改了文档不改，会把下一个 agent 带沟里**）
    - 验证：`get_prompt_preview`（只读、免费、逐字等于实际发出的提示词）→ `图5为上一分镜图，作为上一镜的直接延续：…`
  - **新挂载必须 `docker compose up -d`**（改已有挂载的文件才只需 `docker restart`）。
  - **尾帧（`end_frame_image`）当时按用户要求暂缓** —— ⚠️ **这条判断后来被证明是错的，见 v3.1**：它不是设计缺陷，有专用端点；真因是我们的本地 endpoint 没声明 `last_frame` 能力。（保留原文以留痕，别照着做。）
  - ⚠️ **遗留**：「断供」E1S01 / E1S12 的 `image_prompt.scene` 里还残留首轮生成的「吉卜力动画风格。」前缀，与已改的 `Style: 诺兰风格…` 自相矛盾，待清理。
- v1.0 / 2026-10-14 / 初版。依据 ArcReel `docs/adr/0036`、`0041` 与 `.../drama_script_plan/*/screenplay.md` 的提取口径制定格式。
- v1.1 / 2026-10-14 / 接上 `分镜大师` 前置环节；修正台词格式（独占行）；去掉钩子行；补 9 条踩坑清单；整体重写为 SOP 结构。
- v2.0 / 2026-10-14 / **接入 ai-storyboard-director-v5.2 导演决策层**（`references/v52/`）；「分镜大师」决策链退役、理论库降级为 `references/theory/`；新增 `references/arcreel-contract.md`（附源码出处）与 `references/duration-mapping.md`；新增 `scripts/check_contract.py` 契约自检；SOP 改为「导演层 → 契约编译 → 投递」两段式；踩坑清单扩至 11 条。
- v2.1 / 2026-10-15 / **新增 ②-B「故事可看性闸门」**（用户反馈：「格式全对但故事看不懂，等于一堆漂亮废片」）。前端补上位；踩坑清单加 #15–17（屏幕内容渲不出来 / 旁白关闭+台词太少 / 压缩砍掉因果链）；自检清单加「⭐ 故事完整性」人工组。
- v2.2 / 2026-10-15 / **补上「编剧层」**——用户提示「去看看其他类似的 skill 就不用走很多坑」。吸收 SkillHub「0715 编剧」（dl 4796）的方法论，新增 `references/story-craft.md` 与 SOP **⓪ 编剧层诊断**（因果断点／动机缺口／**不可拍摄表达**）。三层结构定型：编剧层（讲什么）→ 导演层（怎么拍）→ 契约层（怎么喂）。
- v2.7 / 2026-10-15 / **建桥接层：外部 skill → ArcReel**（用户指令：「修改这些 skill 能更好的打通 ArcReel」）。
  - 新增 **`references/skill-bridge.md`** —— 13 个注入点全表、各 skill → 注入点映射、**4 套可复制的 `instructions` 模板**（表演纪律 / 运镜构图 / 叙事切分 / 节奏）、冲突清单、标准用法。
  - 新增 **`scripts/build_instructions.py`** —— 从 `skill-bridge.md` 解析模板拼装 `instructions`（自动查 4000 字符上限），可直接带着调 `generate_script_plan` / `generate_episode_script`。实测 A+B=1419 字、A+B+C+D=2016 字。
  - **确认注入点⑤可用**：`plan_episodes` / `generate_script_plan` / `generate_episode_script` **三个工具都接受 `instructions`**（原样注入、≤4000 字符、不持久化）。
  - **给三个外部 skill 加了衔接说明**（只加不改逻辑）：`分镜大师`、`分镜导演`、`scriptwrite` 的 SKILL.md 末尾各加一节「投 ArcReel 时」，指向桥接层。
  - 核心结论写死：**光把设计写进源文没用** —— `scene_description` 是非保真字段会被重写；落地只有三条路：注入 `instructions` / 事后 `patch_episode_script` / 改模板规范。
- v2.6 / 2026-10-15 / **通读 ArcReel 源码，补齐引擎原理层**（用户指令：「你要读下这个 ArcReel 所有内容结构原理，不要我说出来东西你才会执行」—— 承认此前一直被动，只在被点名时才读）。
  - 新增 **`references/arcreel-internals.md`** —— 通读得出：97 份 ADR + `GLOSSARY.md` + `PRODUCT.md`、15 个顶层提示词模板 + 95 个 partial、`lib/` 全包结构、**全部硬编码阈值清单**。
  - ⭐ **吃透风格模板系统**：36 个模板（18 `live_*` + 18 `anim_*`），正文就是 `style` 文本，选定即展开写进项目 `style`（ADR 0023 快照）。
    **实测教训**：「一碗粥」用 `live_premium_drama`（含「真人电视剧风格」）→ 写实 ✅；「断供」自己编 style 文本（只写「写实影像」）→ **渲成 2D 卡通** ❌。**硬规则：style 优先选 `live_*` 模板，自己编时必须含「真人」强锚词。**
  - ⭐ 吃透 **`instructions` 插槽**（贯穿 12 个模板，可注入附加指令）、**`protected` 标记**（哪些能走 local-patches 覆盖）。
  - ⭐ 吃透 **`@[名称]` → 「图N」的双重绑定**（登记 + 写进引用字段，缺一静默降级为裸名）、**参考图装配序**、**「上一分镜图」的触发条件**。
  - ⭐ 吃透 **分镜切分机制**：无量化公式，判据 = 一个画面一个动作 + 时长档位 + **口播下界**；**`source_text` 允许留空是设计**（「宁缺毋造」）—— 这才是「旁白不在 source_text 里」的官方答案。
  - 补 `shot_type` 9 值 / `camera_motion` 16 值 / 转场 20 种全枚举。
  - SKILL.md 新增 **ⓠ 项目创建时的必设项**（style / world_setting / 资产描述 / 旁白交付，四项漏一返工）。
- v2.5 / 2026-10-15 / **审计后修补**（用户：「你再自己查查看看缺点啥」）。
  - ⛔ **发现 vendor 的正文格式与 ArcReel 契约硬冲突 6 处**（`screenwriting-pro/references/format-series.md` 的 `【场标｜地点｜时间】` / `▲` / `本集人物：` / `角色名：台词` 同一行 / `【本集完】`）—— 照它写会产出 ArcReel 解析不了的剧本。已在 ⓪ 节加铁律框 + `PROVENANCE.md` 加冲突表 + 踩坑 #18。
  - ⭐ **新增字幕层**（`arcreel-contract.md` §2.5）：样式**硬编码**（白字粗体黑描边，单一字体，竖屏 size12/行宽82%/y=−0.75，无配置入口）；**竖屏单行上限 ≈ 14 个全角字**（实算 `em=60px / usable=886px`）。→ 硬约束：**单句口播 ≤ 30 字**。踩坑 #19。
  - **修正音效层表述**：`ambiance_audio` 每镜一个文本字段**确实存在**（进视频提示词 → 视频模型生成原生音频），不是空头承诺；但**无独立音轨、无素材库、不能混音** —— "三层"是同一字段的写法分层。踩坑 #20。~~BGM 明确标为**当前落不了地**（无音频素材 + 无上传工具）~~ → ⚠️ **该结论已被 v3.1 推翻，BGM 现已打通**，别照这句做。
  - **删除 `references/theory/`**（112KB / 6 份）—— 与 vendor 的 `mckee-story.md` / `top-photography-master` 同源重复。
  - **查清两个导演层分工**：`v52/` 管**怎么拍**，`vendor/director-screenwriter-master/` 管**拍什么/值不值得拍**，无冲突；两边同名 `director-styles.md` 是不同东西（18 位真实导演 vs 9 种短剧流派），已写明区分。
  - **修正自己的一处误判**：`check_contract.py` 的空泛词黑名单与 vendor 的 `eval-checklist.md` **不冲突** —— 后者是「评估 skill 有没有被正确调用」的评分表，不是词表。
- v2.4 / 2026-10-15 / **通用手艺层改为「原样收录外来技能」**——用户原话：「自己写的没用啊，我要的是人家的 skill 加进去」。
  - 新增 `references/vendor/`（**570KB / 56 个文件**）+ `PROVENANCE.md` 台账，收录 7 个行业技能：
    `screenwriting-pro`（MIT，19 份参考，麦基+救猫咪）、`emotion-performance-director`、`director-screenwriter-master`（含 95KB 的短剧评估体系 V12.3）、`cinematic-camera-script`、`ai-video-industrial-gen`、`top-photography-master`、`richaro-scriptwriter-0715`。
  - **删除** 自写的 `references/story-craft.md`、`references/performance.md`（被 vendor 取代）。
  - `visual-design.md` / `qc.md` 降级为「**ArcReel 落地补充**」——通用方法论在 vendor，只有 ArcReel 专属部分自己写。
  - SOP 重写为 **⓪编剧 → ①导演 → ②契约(+设计层) → ③自检 → ④投递 → ⑤跑 ArcReel → ⑥补台词 → ⑦用户确认 → ⑧质检 → ⑨剪辑出口**。
  - **排除** `post-production`（2996 下载，但是免费体验版，零方法论）。
  - 规则写进文件头：**通用手艺一律不自己写**；**每份 vendor 文件必须同时出现在参考表 + SOP 步骤里**，否则不会被加载。
- v2.3 / 2026-10-15 / **补齐「设计层」与「品控层」**——用户指令「你觉得制作电影应该需要什么」+「把缺的都给补齐」。新增 5 个参考文件与 1 个脚本：
  - `references/visual-design.md`（style 注入实证、色彩脚本、服化道/光线连续性）
  - `references/sound-design.md`（对白/旁白/音效/配乐四轨；证实 `narration_delivery` 默认 `post_production` = **不出解说**）
  - `references/performance.md`（防面瘫：情绪分解成身体）→ **v2.4 已删，由 vendor 取代**
  - `references/qc.md`（剧本/分镜资产/成片/合规四道闸 + **止损点纪律**）
  - `references/timeline-delivery.md` + `scripts/apply_timeline.py`（**导演层设计 → 剪辑时间线的出口**，此前完全缺失）
  - SOP 增加 **质检** 与 **剪辑出口**；五层结构定型（编剧/导演/契约/设计/品控）。
  - **端到端实测**：`apply_timeline.py` 在 usb-secret 上真实提交（revision 1→2，转场×3 + 定格×1 + 剪辑理由×3），重渲成片 1080×1920 / 117.03s / aac，比上一版长 1.5s = 结尾定格生效。
- v2.1 / 2026-10-14 / **端到端实测后修正**。(1) SOP 不再是写死的步骤表——改为「每步先 `get_workflow_plan`，照 `next_action` 走」（ArcReel 项目 `CLAUDE.md` 明确要求）；(2) 补上漏掉的 **`generate_episode_script`**（步骤 id=`final_script`，它才产出 `image_prompt`/`video_prompt`）；(3) `duration-mapping.md` 重写——时长档位**不是固定的 `{4,6,8}`**，随项目配置的模型变（Seedance 2.0 实测为 4–15 连续）；(4) 新增踩坑 #12–14（跳过提示词步骤 / 分镜图缺依赖资产 / 背步骤表过时）。实测链路：剧本 → 17 分镜 → 8 台词零丢失 → 分镜图在**本地模型**（`custom-1`）生成成功。
