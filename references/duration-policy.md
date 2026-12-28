# 时长政策：故事优先还是平台优先

> 解决一个反复出现的问题：**到底该压到 120 秒，还是让内容自己决定长度？**
> 答案不是固定的，而是一个**先定政策、再算镜头**的 SOP。

## 一、两个政策

| 政策 | 什么时候用 | 目标时长 | 镜头数 |
|---|---|---|---|
| **story_first（故事优先）** | 平台没有硬性时长上限，或上限很宽 | 内容自然时长 N | `rhythm_plan` 按参考密度决定；`plan_shots` 只派生 |
| **platform_first（平台优先）** | 平台硬性要求 ≤ C 秒 | C | 先砍内容到 C，再按同一密度缩放镜数 |

**默认规则：**
- 用户没说平台硬限制 → **story_first**
- 用户明确说“必须 120 秒/60 秒/180 秒以内” → **platform_first**
- 两者冲突时，**先问一句“这是平台硬限制还是目标？”**，不要自己替用户压。

## 一-B、生产画像的默认节奏（v3.6.46）

| profile | 中位单镜 | 时长档位 | 说明 |
|---|---|---|---|
| `short_drama` | 12s | 5–15s | 剧情/台词驱动，动作镜可到 15s |
| `commercial_tvc` | 9.5s | 3–12s | 产品特写可短，卖点镜集中 |
| `animation` | 本地 10–15s | 5–15s | LibTV 数据 17.5s；本地不跟进 20–30s |
| `period_style` | 5s | 3–8s | 氛围/风格片，短镜为主 |

> ⚠️ v3.6.103 起镜头数由 `rhythm_plan.json` 决定；生产画像只作单镜容量和提示词带宽参考，**不再传给 `plan_shots.py`**。
> 内容型短片的节奏仍以 `rhythm_preset` 为准（见 [`rhythm-plan.md`](rhythm-plan.md)）。
>
> ⚠️ **这张表是「生产画像」的中位镜头时长，不等于所有题材。** 思维案例 / 反转故事 / 知识口播
> 用 `rhythm_preset=fast`（2–4s，见 [`shot-rhythm.md`](shot-rhythm.md)），不要套 `short_drama` 的 12s；
> 否则会把快切内容排成 13 秒一镜到底。

## 二、算法

```
N = Σ 每场需求时长
每场需求 = max(最低时长, 台词字数/语速 + 标点停顿 + 首尾余量, 动作拍数×2–3s + 留白)
```

- `story_first`：目标 = N；超过档位上限才拆镜；不砍内容。
- `platform_first`：
  - N ≤ C + 2 → 目标 = C，正常规划；
  - N > C + 2 → **先出砍内容清单**（删动作拍/留白/重复信息），确认后再算；不许改语速硬凑。

## 三、命令

镜头数只能从配方派生；政策决定的是**目标时长和内容取舍**，不是镜数算法。

```bash
# 1) 先按目标时长/参考密度写配方，并过配方闸门
python scripts/audit_rhythm_plan.py \
  --rhythm build/rhythm_plan.json --preset <fast|standard|drama>

# 2) 由配方派生场次，再派生镜头账本
python scripts/rhythm_to_scene_ledger.py \
  --rhythm build/rhythm_plan.json --out build/scene_ledger.json
python scripts/plan_shots.py \
  --ledger build/scene_ledger.json --rhythm-plan build/rhythm_plan.json \
  --min-generation-seconds 4 --out build/shot_ledger.json
```

`platform_first` 的做法是：先确认硬上限，再砍内容或调整配方里的镜头分配；**不要把长台词塞进少镜头来“凑时长”**。

## 四、怎么应用到其他项目

### 1. 先问三个问题
1. 平台有没有**硬性时长上限**？是多少？
2. 这一集是**情绪/人物驱动**还是**强钩子/投流驱动**？
3. 内容自然时长 N 是多少？

### 2. 按决策表选政策

| 平台上限 | 内容自然时长 | 政策 | 做法 |
|---|---|---|---|
| 无 / 很宽 | 任意 | **story_first** | 按 N 规划，不砍 |
| 120s | ≤122s | platform_first | 按 120 规划，微调留白 |
| 120s | >122s | platform_first | 先砍内容，确认清单后再规划 |
| 60s 广告 | 任意 | platform_first | 强钩子优先，砍到 60s |
| 5 分钟系列 | 任意 | story_first | 按集自然时长，集间允许 ±15% |

### 3. 把结果锁进账本
- `rhythm_plan.json` 是镜头数唯一真相源；`shot_ledger.json` 是它的派生物；
- 生产稿、逐镜意图、契约编译全部照抄派生物；
- 想改镜头数 → 改参考密度、政策或内容，再重建下游，不许手改数字。

## 五、当前项目示例

`reborn-revenge-v3`：

| 政策 | 结果 |
|---|---|
| story_first | **19 镜 / 161 秒**（完整内容，呼吸充足） |
| platform_first（120s） | **13 镜 / 120 秒**（紧版，结尾两镜各 5 秒） |

创作初衷见 `build/creative_intent.md`。如果平台没有 120 秒硬限制，**推荐 story_first 的 19 镜版**。
