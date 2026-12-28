# 节奏配方（`build/rhythm_plan.json`）—— 写台词之前先定镜头密度

> **这一层是配方，不是闸门。** `plan_shots` / `audit_*` 只能检查“你写的镜头内部对不对”，
> 不会告诉你“你该不该只有 14 个镜头”。配方必须在写台词之前定死。
>
> 2026-10-29 教训：华莱士项目先写完整台词，再用 `plan_shots` 按台词时长倒推，得到 14 镜 / 118 秒
> （平均 8.4 秒），而参考片是 32 镜 / 77 秒（中位 2.2 秒）。所有闸门全绿，成片仍然“像两个人念稿”。
> 根因就是跳过了这一层。

---

## 一、固定顺序（不许颠倒）

```
参考片拆解 / 目标密度
      ↓
① 写 build/rhythm_plan.json（本文件格式）
      ↓   audit_rhythm_plan.py 必须 0 FAIL
② 按 rhythm_plan 拆台词（每镜 ≤ 2 句、每句 ≤ 14 字）
      ↓
③ 写 scene_ledger.json（每场一个戏剧目的，镜头数与 rhythm_plan 一致）
      ↓   plan_shots.py --rhythm-plan build/rhythm_plan.json
④ 生成 shot_ledger.json
      ↓
⑤ 后续导演层 / 提示词层 / 生成
```

**铁律**：`project_profile.json` 里写了 `rhythm_preset`，就必须有 `rhythm_plan.json`；
没有 → `audit_rhythm_plan.py` 直接 FAIL，不许进入 `plan_shots`。

---

## 二、文件格式

```json
{
  "preset": "fast",
  "target_duration_seconds": 88,
  "source_reference": {
    "name": "华莱士品牌故事（抖音）",
    "duration_seconds": 77,
    "shots": 32,
    "median_shot_seconds": 2.2
  },
  "shots": [
    {
      "shot_id": "E1S01",
      "beat_id": "B1",
      "type": "speaker",
      "duration_seconds": 3,
      "speaker": "阿明",
      "line": "两片面包，一块鸡，两片菜叶。",
      "action": "阿明把汉堡掰开，举到眼前"
    },
    {
      "shot_id": "E1S02",
      "beat_id": "B1",
      "type": "insert",
      "duration_seconds": 2,
      "speaker": null,
      "line": "",
      "action": "汉堡夹层的特写"
    },
    {
      "shot_id": "E1S03",
      "beat_id": "B1",
      "type": "reaction",
      "duration_seconds": 2,
      "speaker": null,
      "line": "",
      "action": "阿强挑了一下眉，没说话"
    }
  ]
}
```

### 字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `preset` | ✅ | `fast` / `standard` / `drama`，必须与 `project_profile.rhythm_preset` 一致 |
| `target_duration_seconds` | ✅ | 全片目标；与所有 shot 时长之和偏差 ≤ 10% |
| `source_reference` | 建议 | 参考片的时长/镜头数/中位，用来对齐密度 |
| `shots[].shot_id` | ✅ | `E{集}S{两位序号}`，连续不跳号 |
| `shots[].beat_id` | ✅ | 必须落在 `story_package.beats[].id` 内 |
| `shots[].type` | ✅ | `speaker`（说话人）/ `reaction`（听者反应）/ `insert`（道具、环境、动作插入） |
| `shots[].duration_seconds` | ✅ | 见下方档位 |
| `shots[].speaker` | speaker 必填 | 必须是 `characters_in_scene` 里的角色 |
| `shots[].line` | speaker 必填 | 单句 ≤ 14 字；同一镜最多 2 句（用 `。` 分隔） |
| `shots[].action` | ✅ | 这一镜发生的可见动作/画面 |

---

## 三、三档配方（`audit_rhythm_plan.py` 的判据）

| 指标 | `fast` | `standard` | `drama` |
|---|---|---|---|
| 适用 | 思维案例、反转故事、知识口播、品牌故事爽片 | 普通对话剧情、产品短片 | 情绪戏、长镜头、独白 |
| 单镜时长 | **2–4s**（允许 ≤20% 的 4–8s hold） | 4–6s（≤20% 的 6–10s） | 6–8s（≤20% 的 8–12s） |
| 每 100 秒镜头数 | **28–42** | 15–25 | 9–14 |
| 说话人 / 反应 / 插入 | **40% / 30% / 30%**（各 ±10%） | 50/25/25 | 60/20/20 |
| 无台词镜占比 | **≥ 30%** | ≥ 20% | ≥ 10% |
| 每 10 秒反应+插入 | **各 ≥1** | 合计 ≥1 | 不强制 |
| 时间窗算法 | 固定 10 秒窗；跨边界镜头计入两侧；**收尾不足 10 秒的窗口**只要求至少一个反应/插入镜 | 同左 | 不检查 |
| 单镜台词 | ≤ 2 句，每句 ≤ 14 字，合计 ≤ 20 字 | ≤ 3 句，每句 ≤ 20 字 | ≤ 4 句，每句 ≤ 24 字 |
| 连续同类型 | ≤ 3 镜 | ≤ 4 镜 | ≤ 5 镜 |
| 每个 beat 最少镜数 | 2 | 2 | 1 |

> 所有上表指标都是**硬约束**（FAIL），不是建议值。密度超过上限同样 FAIL——碎到看不清和稀到像念稿是同一种错。

> **台词字数是硬约束**：本地 H3 语速约 6.5 字/秒，3 秒镜最多约 19 字。
> 一行 30 字的长台词塞进 8 秒镜，就是“念稿感”的来源。

---

## 四、从参考片反推目标密度

```
目标镜头数 ≈ 参考片镜头数 × (目标时长 / 参考片时长)
```

例：参考片 32 镜 / 77s，目标 88s → `32 × 88 / 77 ≈ 37 镜`。
若平台没有硬时限，优先对齐参考片的**每 100 秒镜头数**，而不是总镜数。

---

## 四-B、场次级节奏合同（可选 · `scene_ledger.json` 的 `pacing_profile`）

> 来源：`tygg-ai-film-studio` 的 `project-documentation.md` §场次节奏合同。
> **与上面的配方分工**：`rhythm_plan.json` 管**数量**（几镜、多长、多少字）；`pacing_profile` 管**质感**（这场戏想让观众感到什么、可读窗口在哪）。两者并存，不互相替代。

每场戏（`scene_ledger.json` 的一个 entry）可加：

```json
{
  "scene_id": "SC_010",
  "pacing_profile": {
    "mode": "conversational_tension",
    "information_rate": "measured",
    "performance_energy": "restrained",
    "camera_energy": "low",
    "editorial_density": "sparse",
    "required_readability": ["reaction_before_cut"]
  }
}
```

| 字段 | 取值建议 | 说明 |
|---|---|---|
| `mode` | `conversational_tension` / `action_exchange` / `observation` / `montage` / `reveal` | 这场戏的主要观看模式 |
| `information_rate` | `measured` / `rapid` / `sparse` | 新信息释放的节奏 |
| `performance_energy` | `restrained` / `rising` / `explosive` | 表演能量 |
| `camera_energy` | `low` / `medium` / `high` | 相机能量（与单镜时长、运镜复杂度联动） |
| `editorial_density` | `sparse` / `standard` / `dense` | 剪辑密度 |
| `required_readability` | `reaction_before_cut` / `decision_visible` / `prop_legible` / `spatial_setup` | 必须留出的可读窗口 |

规则：

- **可选字段，但有闸门**（v3.6.120）：
  ```bash
  python scripts/audit_pacing_profile.py --ledger build/scene_ledger.json [--require] [--json]
  ```
  - 没声明 → **WARN**（不阻塞）；`--require` 才 FAIL
  - 声明了 → `mode` 必填；枚举越界、`required_readability` 不是非空字符串列表、profile 不是对象 → **FAIL**
  - 未知字段 → WARN（容许扩展）
  - 声明了但按 `scene_id` / `location` 匹配不到任何 scene → WARN
  - 读不到文件 / JSON 坏 → exit 2（**失败关闭**，不静默放行）
- 新项目可在 `project_profile.json` 写 `"pacing_profile_required": true`，`run_gates.py` 的 plan 阶段会自动带 `--require`。
- `plan_shots.py` 仍**不读**它——它不参与镜头数计算，是写提示词和审片时的对照合同。
- **一场戏一个合同**，不把上一场的能量自动带到下一场。**对话可以低相机能量 + 高信息压力；打斗可以高表演能量 + 稳定相机 + 稀疏剪辑**。
- 写不出 `required_readability` 时留空，不要编。

> 与 `v52/scene-rhythm.md` 的关系：v52 按发行形态给**通用模板**（量产/精品）；这里是**单场**的定性声明。两者叠加，不冲突。

---

## 五、常见错误

| 错误 | 后果 |
|---|---|
| 先写完整台词再算镜头 | 镜头数被台词长度绑架，14 镜 118 秒 |
| 只跑 `audit_shot_plan` 就以为节奏对了 | 闸门只查单镜 ≤15s，不查密度 |
| 把反应/插入镜当“废镜头”删掉 | 全片变成两个人对脸说话，节奏更拖 |
| 一句 30 字台词配一个 8 秒镜 | 观众听到的是朗读，不是对话 |
| 先写台词再倒推镜数 / 绕过配方直接跑 `plan_shots` | v3.6.103 起 `--rhythm-plan` 必填且内部重跑配方审计，配方不过不写账本 |
