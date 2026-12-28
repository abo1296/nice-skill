# 导演规划账本（Toonflow「导演规划」阶段）

> 来源：`HBAI-Ltd/Toonflow-app` 的 `v118workflow/references/directorPlan.md`
> 与 `knowledge/shotCraft.md`「分场与表演依据」。只取方法，不复制画布代码。

## 定位

在**故事审计/剧本医生之后、镜头规划之前**，先做一份逐场可审阅的导演规划。
它只分场、统计台词、标情绪和表演依据、写场间过渡，**不拆镜头、不写提示词**。

## 产物

`build/director_plan.json`：

```json
{
  "episode": 1,
  "scenes": [
    {
      "scene_id": "E1S01",
      "location": "豪宅门口·雨夜",
      "characters": ["连若若（前世）", "苏可心", "周霁安"],
      "dialogue_lines": 0,
      "dialogue_chars": 0,
      "emotion_start": 4,
      "emotion_end": 2,
      "emotion_note": "还有一丝希望 → 被系统拒绝",
      "performance_anchors": ["刷卡两次都红灯", "抓住门柱，指节发白"],
      "transition_to_next": "hard_cut",
      "transition_note": "从雨中冷到室内更冷",
      "proposed_transition": false
    }
  ]
}
```

## 字段规则

| 字段 | 规则 |
|---|---|
| `scene_id` | 与场景账本一一对应 |
| `location` | 剧本场标里的地点·时间 |
| `characters` | 本场有谁；只闻其声也写（如 `连母（OS）`） |
| `dialogue_lines` | 台词/OS/VO 的条数，纯文字信息也算 |
| `dialogue_chars` | 去掉标点后的字数，必须与场景账本一致 |
| `emotion_start/end` | 0–10；**必须不同**，相同说明这场没有变化 |
| `emotion_note` | 一句话情绪基调，如“试探→失望→决断” |
| `performance_anchors` | 可见的表演依据：下颌、呼吸、视线、手、姿态；不写“很悲伤” |
| `transition_to_next` | `hard_cut / match_action / match_eye / sound_bridge / occlusion / light_match / dissolve / fade_out / whip_pan / none` |
| `transition_note` | 为什么这样接；`hard_cut` 可省 |
| `proposed_transition` | 新增过场必须为 `true`，等待确认 |

## 分场依据（汉森）

地点或时间转变、增减人物、**改变戏剧目的**——满足一项就算新场。  
不为了凑场数拆，也不把两个戏剧目的塞进一场。

## 表演依据（把情绪变成可见动作）

| 表演目标 | 可见依据 | 不要替代成 |
|---|---|---|
| 克制愤怒 | 下颌绷紧、握持渐紧、视线不移、出声前短停顿 | 无依据摔物、怒吼 |
| 悲伤但强忍 | 眨眼变慢、呼吸中断、嘴唇收紧、低头避开对视 | 每镜流泪 |
| 试探与迟疑 | 话前看对方、手势停在半途、重心未前移 | 新增一轮对白 |
| 决意 | 视线稳定、动作收束、语尾落定 | 空写“坚毅” |
| 轻蔑 | 已确认的冷笑、抬颏、短暂斜视 | 把既有冷笑改成“即将扬嘴角” |

## 审计

```bash
python scripts/audit_director_plan.py \
  --plan build/director_plan.json \
  --scene-ledger build/scene_ledger.json
```

**有 FAIL → 不许进入镜头规划和分镜表。**
