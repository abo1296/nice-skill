# 配方库（v3.6.65）

> 来源：LibTV 298 案例（复制榜 Top200 + 点赞榜 Top200 并集）+ 本 skill 实测。
> 目的：把「案例」变成「填参数就能用的模具」，不是再做一个案例大全。

## 一、三层配方

| 文件 | 层 | 内容 |
|---|---|---|
| `shot_recipes.json` | 原子 | 82 镜头 + 22 资产 + 1 换人 + 18 工作流 = 123（v3.6.123 新增 20 条 ≤4s 快切） |
| `combo_recipes.json` | 组合 | 19 个多镜头段落（开场/反转/结尾/对话/证据/建立/打脸/追逐/情绪/产品/回忆/悬念/误会/谈判/审问/告白/离别/蒙太奇/平行） |
| `project_recipes.json` | 项目 | 12 条整片路线（剧本/资产/换人/TVC/旁白/古风/系列/音乐卡点/对话剧/悬疑/喜剧/恐怖） |

## 二、怎么用

### 1. 查

```bash
python scripts/recipe_lookup.py --tag 对峙
python scripts/recipe_lookup.py --query 反转
python scripts/recipe_lookup.py --id shot_close_reversal
python scripts/recipe_lookup.py --list
```

### 2. 手动套

```bash
python scripts/recipe_apply.py --id shot_close_reversal \
  --vars-file vars.json --field action
```

`vars.json` 是 `{"character":"裴砚", ...}`；缺变量会报错。

### 3. 在生产稿里套（推荐）

在逐镜 `exec` 里写：

```markdown
recipe：shot_close_reversal
recipe_vars：character=裴砚｜wardrobe=玄色暗纹锦袍｜t1=3｜t2=6｜action1=抬眼｜action2=说台词
action：占位（会被配方替换）
```

**每个镜头必须二选一**（v3.6.59；v3.6.60 收紧）：
- 用配方：`recipe：<id>` + `recipe_vars：…`；**只有 `shot_recipes.json` 里带 `template.action` 的镜头配方能用**
- 不用配方：`recipe：none` + `recipe_none_reason：为什么这类镜头不适合套配方`

⚠️ **组合/项目配方不能写进 `recipe：`** —— 它们没有 `template.action`，展开不了，审计会直接 FAIL，只能当规划文档。
⚠️ 变量分隔符优先用 `｜`；旧稿的 `；` 仍兼容，但**变量值里含中文分号时会被切开**。

```bash
python scripts/audit_recipe_usage.py ep1-导演生产稿.md
```

缺声明 / 假 id / 缺变量 → FAIL；`compile_with_recipes.py` 默认先跑这道闸门。

**v3.6.123 起还会查**：
- 同一 `recipe_none_reason`（去空白后完全相同）重复 **≥3 次 → FAIL**，防整片复制一条理由绕开配方库；
- `recipe:none` 占镜头数 **>50%（且镜头数 ≥4）→ WARN**，提示配方可能不匹配本片形态。

然后一键编译：

```bash
python scripts/compile_with_recipes.py ep1-导演生产稿.md --episode 1 \
  --shot-ledger build/shot_ledger.json \
  --out-plan build/script_plan.json --out-prompts build/prompts.json
```

它会先展开 `action：`，**并同步改写「镜头内部时间线」的「动作/画面」列**（compile_prompts 以时间线为准，只改 action 会被静默覆盖），再跑原来的两段编译。
时间线节拍的时间码必须与配方动作段一一对应；对不上会直接报错。也可以分步：

```bash
python scripts/recipe_expand.py ep1-导演生产稿.md --out build/ep1-expanded.md
python scripts/compile_script_plan.py build/ep1-expanded.md --episode 1 \
  --shot-ledger build/shot_ledger.json --out build/script_plan.json
python scripts/compile_prompts.py build/ep1-expanded.md --episode 1 --out build/prompts.json
```

### 4. 校验配方库

```bash
python scripts/audit_recipes.py
```

检查 id 唯一、必填字段、占位符闭合、至少一个可用输出。

### 5. 查验证状态

`recipe-status.json` 记录哪些配方真跑过；`recipe_lookup.py` 每条会标「已验证/未验证」。
已验证目前只有 5 个，其余一律按未验证对待，别把「结构没坏」当成「出片能用」。

### 6. 资产对账

```bash
python scripts/audit_recipe_usage.py ep1-导演生产稿.md --project <项目目录>
```

把 `recipe_vars` 里的角色/道具/产品名与 `project.json` 的实际登记表对账；不在表里直接 FAIL。
场景锚只做包含匹配，匹配不到是 WARN（因为 `scene_anchor` 常带描述，不是纯场景名）。

### 7. 推荐配方

```bash
python scripts/recipe_suggest.py --text "两人隔案对峙，女主把婚书拍在桌上"
python scripts/recipe_suggest.py --text "开场打脸" --layer combo
python scripts/recipe_suggest.py --text "古风情绪片" --layer project
```

输出 Top N + 命中标签/同义词/分词/相近词；**只是建议，不会自动改生产稿**。
打分用配方标签词表做正向最长匹配分词（不依赖第三方分词库），另有 25 组口语同义词。

验证状态会在出片后自动回写：`compile_with_recipes.py` 写 `build/recipe_usage.json`，
`run_videos.py` 每镜成功后把对应配方标为已验证（`--no-auto-verify` 可关）。

### 8. 组合/项目配方展开

```bash
python scripts/recipe_plan.py --id combo_face_slap
python scripts/recipe_plan.py --id project_period_emotion --out build/plan.md
python scripts/recipe_plan.py --id combo_face_slap --emit-draft build/ep1-骨架.md
```

组合输出镜头骨架表（配方/时长/景别/动作链/变量清单）；项目输出步骤+闸门。
加 `--emit-draft` 会再写一份**生产稿骨架**：`recipe：` 已写好、`recipe_vars` 全是「待填」，
填完变量并补齐场景/台词后才能编译（直接编译会得到占位文本）。

### 9. 资产卡渲染

```bash
python scripts/render_asset_card.py --id asset_character_six --name 沈昭 \
  --category character --vars-file vars.json
python scripts/render_asset_card.py --id asset_character_six --name 沈昭 \
  --category character --vars-file vars.json --project <项目目录> --apply
```

默认输出可直接粘贴的 `description`；加 `--json` 输出 patch。
加 `--apply` 才真的写进 `project.json`：先备份成 `project.json.bak`，只改该资产的 `description`，其余字段不动。

### 10. 静态自测与标记验证

```bash
python scripts/self_test_recipes.py
python scripts/mark_recipe_verified.py --id shot_food_closeup --note "项目/镜头/结果"
```

自测会用 dummy 变量**真跑 `recipe_expand`**（包括「镜头内部时间线」动作列同步），但不跑媒体；
`--no-expand` 可退回纯字段检查。标记验证只该在真跑过之后用；`run_videos.py` 会自动做。

## 二-B、快切档（≤4s，v3.6.123）

fast 档项目单镜 2–4s；旧配方库多为 2–5s / 3–6s / 3–7s，硬套会挤。
v3.6.123 新增 20 条 `shot_fast_*`，`duration` 上限 ≤4s：

| 类型 | 配方 |
|---|---|
| 反应 / 对话 | `reaction_listen` / `dialogue_ots` / `face_to_face` / `stare_silence` / `crowd_reaction` |
| 动作 / 走位 | `turn_away` / `step_in` / `sit_down` / `walk_follow` / `snap_look` |
| 手部 / 道具 | `hand_prop` / `handoff` / `desk_detail` / `phone_screen` |
| 空间 / 转场 | `door_open` / `wipe_transition` / `empty_beat` / `pull_reveal` |
| 情绪 | `push_peak` / `eye_exchange` |

选配方时先看 `duration` 上限是否 ≤ 本镜时长；`audit_recipe_usage.py` 会在展开后检查动作时间码是否超出本镜时长。

## 三、新增配方

原子配方字段：

```json
{
  "id": "shot_xxx",
  "name": "中文名",
  "when": "什么时候用",
  "duration": [3, 6],
  "shot": {"size": "近景", "camera": "固定", "lens": "85mm"},
  "action_chain": ["起", "变", "落"],
  "template": {
    "scene": "{{character}}，{{wardrobe}}；{{scene_anchor}}；{{light}}",
    "action": "0–{{t1}}s：{{action1}}；{{t1}}–{{t2}}s：{{action2}}",
    "composition": {"shot_type": "Close-up", "lighting": "{{light}}", "ambiance": "{{ambiance}}"},
    "avoid": "画面文字、字幕、水印、Logo"
  },
  "required_assets": ["character", "scene"],
  "tags": ["近景", "反转"]
}
```

规则：

- 模板用 `{{变量}}`，不要写死具体角色名。
- 不抄案例原句；只提炼结构。
- `required_assets` 里的变量必须在模板里出现。
- 加完跑 `audit_recipes.py`。

## 四、组合配方

```json
{
  "id": "combo_xxx",
  "name": "段落名",
  "when": "什么时候用",
  "total_duration": [5, 9],
  "beats": [
    {"recipe": "shot_over_shoulder_confrontation", "duration": [2, 3]},
    {"recipe": "shot_close_reversal", "duration": [2, 3]}
  ],
  "note": "节拍顺序/禁忌",
  "tags": ["组合"]
}
```

## 五、项目配方

```json
{
  "id": "project_xxx",
  "name": "路线名",
  "when": "适合什么项目",
  "workflow": ["步骤1", "步骤2"],
  "gates": ["audit_xxx"],
  "note": "边界/代价",
  "tags": ["项目"]
}
```

## 六、边界（别把案例当本机能力）

- `{{Mixed N}}` / `{{Portrait N}}` 是 LibTV 语法，不照搬；ArcReel 用 `@[名称]`。
- ArcReel 的 `reference_video` **不是 v2v**，不能直接继承原视频动作。
- 超分、字幕擦除、对口型：先确认本机有没有；没有就写明，不要假装支持。
- 配方只接手 `action`（含时间线动作列）；`scene` / `composition` 仍按原 exec 字段。
