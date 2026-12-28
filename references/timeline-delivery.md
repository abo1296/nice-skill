# 剪辑出口：导演层设计 → ArcReel 剪辑时间线

> **这是此前最大的结构性缺口。**
> v5.2 导演层有 `transitions.md` / `cutting-grammar.md` / `scene-rhythm.md`，契约层把它们编译成剧本时**全部丢掉了** —— 因为 ArcReel 的**剧本格式里没有对应字段**。
> 结果是：14 个镜头按顺序拼起来、**全长一样、全硬切**，导演层的节奏设计和转场设计一个字都没落地。
>
> **本文件是那个出口。**

---

## 一、为什么要单独一层

ArcReel 的设计是**分阶段**的：

```
剧本（内容）→ 分镜图 → 视频 → 剪辑时间线（节奏/转场/音乐）→ 成片
                                 ↑
                    节奏与转场在这里，不在剧本里
```

所以剪辑层**必须单独交付**，用 `edit_timeline` 打在时间线上，不能指望写进剧本就自动生效。

---

## 二、ArcReel 剪辑支持的 12 种操作（全表）

> ⚠️ **最后一列「脚本」指 `apply_timeline.py` 能不能落地** —— 它只实现了 **8 种**。
> 带 ❌ 的 4 种**设计稿里写了也不生效**（`build_ops` 里没有对应分支），要用手动 `edit_timeline` 调。

| 操作 | 作用 | 我们的用法 | 脚本 |
|---|---|---|---|
| `set_transition` | **转场**（19 种） | 导演层的 `transitions.md` 设计 | ✅ `transitions` |
| `set_trim` | 裁剪入出点 | 节奏：该快的切短、该停的留长 | ✅ `trims` |
| `set_hold` | **尾部定格** 0–10s | 情绪落点、悬念定格 | ✅ `holds` |
| `set_volume` | 原声音量 0–1 | 解说覆盖处压低原声 | ✅ `volumes` |
| `set_reason` | 标注剪辑理由 | 给人看的剪法说明 | ✅ `reasons` |
| `place_narration` | **放置解说** | 旁白落到承载它的片段 | ✅ `narration` |
| `insert_bgm` | **配乐（插入）** | 情绪轨 | ✅ `bgm` |
| `delete` | 删片段 | **删掉不改局势的场次** | ✅ `delete` |
| `set_bgm` | 改已有 BGM 段 | 调音量/裁切 | ❌ 手动 |
| `delete_bgm` | 删 BGM 段 | — | ❌ 手动 |
| `move` | 移动片段 | 调顺序 | ❌ 手动 |
| `insert` | 插入片段 | 插空镜/补镜 | ❌ 手动 |

⚠️ **op 名不带 `_clip` 后缀** —— 写成 `delete_clip` 会被 schema 拒收（**踩坑 #32**）。
只有配乐那三个带 `_bgm`。

**19 种转场**：`dissolve`、`fade_black`、`fade_white`、`push_left/right/up/down`、`wipe_left/right/up/down`、`circle`、`curtain_horizontal/vertical`、`mosaic`、`blur`、`radial`、`gradient_wipe`、`squeeze`。
（**硬切不在词表里** —— 不设转场就是硬切。）

---

## 三、转场怎么选（对应 v5.2 `transitions.md` 的七种标点）

| 意图 | 转场 | duration |
|---|---|---|
| 同一场次内连续动作 | **不设**（硬切） | — |
| 场次切换、时间流逝 | `dissolve` | 0.5–0.8 |
| 段落结束 / 章节收束 | `fade_black` | 0.6–1.0 |
| 闪回 / 记忆插入 | `fade_white` | 0.4–0.6 |
| 空间并列 / 对比 | `push_left` / `wipe_left` | 0.4–0.6 |
| 情绪骤停 / 冲击 | `blur` / `radial` | 0.3–0.5 |
| 悬念定格 | **不换转场，用 `set_hold`** | — |

**硬规则**：
- **同场次内不要加转场**（连续动作被转场切开就断了）
- 只在 **`segment_break = true`** 的位置加场次转场
- 一部片子**转场种类不超过 3 种**，否则像贴纸册

---

## 四、设计稿 → 时间线的交付格式

交给 `scripts/apply_timeline.py` 的 JSON：

```json
{
  "timeline": "tl-7b059570",
  "transitions": { "E1S03": {"type": "dissolve", "duration": 0.6} },
  "trims":       { "E1S03": {"source_in": 0.5, "source_out": 4.5} },
  "holds":       { "E1S14": 1.5 },
  "volumes":     { "E1S01": 0.8 },
  "delete":      ["E1S07"],
  "reasons":     { "E1S02": "老赵的调侃是全场唯一的暖点，别切碎" },
  "bgm": [
    {"bgm_id": "bgm-xxxxxxxx", "start": 0, "source_in": 0, "source_out": 30,
     "volume": 0.25, "fade_in": 2, "fade_out": 3}
  ],
  "narration":   ["E1S01", "E1S05"]
}
```

字段都可省略（只提交你要改的）。

### 自动生成裁剪骨架（v3.6.103）

成片目标时长和生成素材时长不同时，不要手算 `trims`：

```bash
python scripts/build_cut_plan.py --shot-ledger build/shot_ledger.json \
  --out-cut-map build/cut_map.json
python scripts/build_cut_plan.py --shot-ledger build/shot_ledger.json \
  --timeline tl-xxxxxxxx --out-cut-map build/cut_map.json \
  --out-design build/timeline_design.json
```

- `cut_map.json`：逐镜 `start/end`，供 `audit_episode_cut` 核对成片总长；
- `timeline_design.json`：每镜 `source_in=0 / source_out=成片目标`，可直接给 `apply_timeline.py`；
- 生成转场、定格、BGM 仍由导演层在自动稿上追加，不要重写 `trims`。

---

## 五、节奏设计的量化参考（v5.2 节奏表 → 剪辑）

| 节奏档 | 建议单镜时长 | 剪辑动作 |
|---|---|---|
| 极快 | 1–2s | `set_trim` 砍到最短 + 硬切 |
| 快 | 2–4s | 硬切 |
| 中 | 4–6s | 硬切 / 轻 dissolve |
| 慢 | 6–10s | 不裁 |
| 极慢 | 10s+ | 不裁 + `set_hold` 定格收尾 |

**卡点**：高潮处**撤掉音乐 + `set_hold` 定格**，比加音乐更狠。

---

## 五-B、入出点取舍（2026-10-17 收 drama-skills `cut-craft.md` / `still-cuts.md`）

> 原文在 `vendor/drama-skills/skills/short-drama-edit/references/`。落地到 ArcReel 的 `set_trim` / `set_hold` / `set_reason` / `place_narration`。

### 入出点怎么定

- **入点**：动作镜从动作**已开始**的位置进；反应 / 等待 / 揭示前停顿可以保留静止。
- **出点**：让观众读到本镜的**结果**，避开后续漂移或无意重复。

### 对白镜的试剪起点（`craft_default`，可调）

| 项 | 起点 |
|---|---|
| 入点 | 开口前约 **0.25s** |
| 出点 | 台词结束后留约 **0.4s** 反应 |
| 整段 | 约 **1.2s** 起试剪，再按句长与表演调整 |

只按属于本句台词的发声区间定位，不被杂音拖长；不要为了换画面把原台词改成两句。

### 两条硬纪律

1. **删短后不机械补齐总秒数**——只有其他段落确实需要更多表演 / 阅读时间才延长。
2. **目标时长区分两种**：创作参考 → 报实际时长与差异即可；用户明确的交付限制 → 继续调或指出缺什么素材才能满足，**不能自行降为参考值**。

### 入出点理由落进 `set_reason`

drama-skills 要求「逐段记录为什么从这里切」。ArcReel 的 `set_reason` 正是这个落点——每条 `set_trim` / `delete` 配一句 `reasons`，写清「这镜砍到 X 秒是只保留动作结果」「这段删掉因为不改局势」，别只提交参数不写取舍。

### 配音跨切（L-cut / J-cut，`still-cuts.md`）

一句台词不必只配一个镜头——**L-cut**：配音在说话人镜头，切到听者镜头时声音不断；**J-cut**：下一镜的人先开口、画面后到。ArcReel 用 `place_narration` 的起点 / 终点实现。⚠️ **别照搬 drama-skills render 的「起负数」语法**——那是它自己的渲染器，ArcReel 侧用 `place_narration` 的 `start` 参数表达，见本文件 §四的 `narration` 字段。

---

## 六、执行

```bash
python <skill目录>/scripts/apply_timeline.py <项目名> <设计稿.json>
```

脚本会：读时间线拿到 `片段ID ↔ 场景ID` 映射 → 按设计稿生成 operations → `edit_timeline` 原子提交 → 回读验证。

**改完必须重新 `render_final_cut`** 才进成片。

---

## 七、这一层的自检

- [ ] 每个 `segment_break` 位置定了转场吗？（同场次内**不要**加）
- [ ] 转场种类 ≤ 3 种吗？
- [ ] 节奏快的镜头裁短了吗？情绪落点有定格吗？
- [ ] 有**不改局势的场次**该删吗？
- [ ] 旁白落到位了吗（`place_narration`）？
- [ ] BGM 的进出点、音量、淡入淡出了吗？（高潮处有没有留白）
- [ ] **改完重渲染成片了吗？**
