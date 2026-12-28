# 时间预算与镜头数（Toonflow 口径）

> 来源：`HBAI-Ltd/Toonflow-app` 的 `v118workflow`：
> `SKILL.md`（13 步主流程）、`directorPlan.md`、`storyboardTable.md`、
> `knowledge/shotCraft.md`。只取方法，不复制画布代码。

## 一、顺序不能反

Toonflow 的顺序是：

```
剧本 → 导演规划（分场 + 台词统计 + 情绪 + 表演依据 + 过渡）
     → 分镜表（场 → 片段 → 镜）
     → 画布节点 → 分镜图/视频
```

**不是先定镜头数，再塞内容。** 镜头数是时间预算算出来的结果。

## 二、时长公式（硬口径）

```
台词秒数 = 台词字数 ÷ 语速
         + 标点停顿（每处 0.3–0.5s）
         + 首尾安全余量（合计约 1s）
动作秒数 = 动作拍数 × 2–3s
片段/镜头需求 = max(最低时长, 台词秒数, 动作秒数 + 留白)
```

语速档位：

| 语气 | 语速 | 用途 |
|---|---|---|
| 急促、争执 | 约 4 字/秒 | 默认执行层粗估 |
| 正常陈述、日常对白 | 约 3 字/秒 | 给自然发音和句尾留空间 |
| 深情、悲伤、沉思 | 约 2 字/秒 | 给呼吸、停顿和反应时间 |

**动作密度**：2–3 秒约 1 拍；4–6 秒约 2 拍；7 秒以上约 3 拍。  
**片段上限**：15 秒与当前模型上限取较小者。

## 三、超预算怎么处理

先跑：

```bash
python scripts/audit_rhythm_plan.py --rhythm build/rhythm_plan.json --preset <档位>
python scripts/plan_shots.py --ledger build/scene_ledger.json \
  --rhythm-plan build/rhythm_plan.json --min-generation-seconds 4 \
  --out build/shot_ledger.json
```

如果 `total_seconds > target + 2`：

1. **先砍内容**：删动作拍、删留白、合并重复信息、删非必要台词；
2. **不许改语速硬凑**，不许删字后假装还是原台词；
3. 如果内容确实不可删，**改目标时长**（例如 120s → 160s），并在项目里记录原因；
4. 砍完重新跑，直到总时长落在目标 ±2 秒；
5. 镜头数以最后一次 `shot_ledger.json` 为准，**不许手改数字**。

## 四、长台词

- 超过 20 字的连续台词/VO：在语义停顿处拆连续镜头；
- 改变景别或切听者反应镜，声音仍归原说话者；
- 不可切断的语义可以保留一镜，用表情/肢体/运镜承载；
- 不让模型每镜重复念整句。

## 五、镜头数是什么

镜头数 = `rhythm_plan.json` 的镜数（`shot_ledger.json` 只是派生物）。  
它由**参考密度、`rhythm_preset`、故事节拍数**决定；目标时长和模型上限只影响单镜容量，不单独决定镜数。  
这些输入不变，镜头数就不变；要改镜头数，先改配方，再重建下游。

## 六、与 ArcReel 的对应

- ArcReel storyboard 模式：**1 场 = 1 分镜图 = 1 视频**。
- 因此 `shot_ledger` 里的每一个 shot 必须能落成一个 ArcReel 场；
- Toonflow 的“片段”层如果包含多镜，在 ArcReel 里必须显式拆成多个场，不能指望一个视频内部自动剪。
