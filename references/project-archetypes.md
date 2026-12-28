# 项目原型路由（v3.6.44）

> **开项目第一步不是写剧本，是判断这是哪一种片。**
> 依据：LibTV 首页 10 个公开画布里，只有 1 个（猫咪vlog）用了剧本节点；
> 其余是资产参考图驱动、参考视频换人、音乐/对口型、3D/宫格流。
> 把所有项目都套进剧本流水线，会浪费时间，也会把不需要台词的片写满台词。

---

## 一、五种原型

| archetype | 中文 | 输入 | 必产 | 是否用剧本/镜头账本 |
|---|---|---|---|---|
| `script_driven` | 剧本驱动 | 完整剧本 | 故事包 → 镜头账本 → 生产稿 → 提示词 | ✅ 全用 |
| `asset_driven` | 资产参考图驱动 | 角色/场景设定、参考图 | 资产板 → 关键帧 → 视频 | 可跳过剧本医生；**保留镜头账本** |
| `reference_video` | 参考视频驱动 | 原视频 + 人物/场景参考 | 参考视频清单 → 换人/续接视频 | 不用剧本；**不用镜头账本** |
| `audio_driven` | 音乐/对口型驱动 | 歌曲/TTS 音频 + 角色图 | 音频段落表 → 对口型视频 | 不用剧本；用**音频段落表** |
| `grid_3d` | 3D/宫格流 | 原画/宫格图 | 宫格 → 拆格 → 视频片段 | 不走分镜表；用**宫格清单** |

---

## 二、决策表

按顺序回答，**第一个命中就是原型**：

1. 输入里有**一条要换人的原视频**，且要求保留原动作/背景/音乐/卡点 → `reference_video`
2. 输入里有**歌曲或完整配音音频**，画面要对口型/跟节拍 → `audio_driven`
3. 输入是**成套原画/宫格/3D 素材**，不是剧本 → `grid_3d`
4. 有完整剧本，且台词/因果是主要内容 → `script_driven`
5. 只有角色/场景设定和视觉参考，没有剧本 → `asset_driven`

> 不确定时**问用户**，不要默认 `script_driven`（用户明确要求过：不推默认值）。

---

## 二-B、第二维：生产画像（v3.6.46）

`archetype` 回答「输入怎么来」，`production_profile` 回答「这是哪一种片」。两者正交，可以组合：

| 项目 | archetype | production_profile |
|---|---|---|
| 都市复仇短剧 | `script_driven` | `short_drama` |
| 产品 TVC | `script_driven` / `asset_driven` | `commercial_tvc` |
| 3D 角色短片 | `grid_3d` / `asset_driven` | `animation` |
| 中式美学氛围片 | `asset_driven` | `period_style` |
| 古风剧情短剧 | `script_driven` | `short_drama` 或 `period_style` |

四画像、指标、`workflow_shape` 与可借/不可借，见 [`production-profiles.md`](production-profiles.md)。开项目时先定 archetype，再定 profile；不确定就问用户「剧情片、广告、动画还是风格片」。

---

## 三、`build/project_profile.json`

**必须显式写**，不许省略原型与画幅：

```json
{
  "archetype": "script_driven",
  "production_profile": "short_drama",
  "workflow_shape": ["image_to_video", "audio_driven"],
  "aspect_ratio": "9:16",
  "target_duration_seconds": 120,
  "narration_delivery": "use_tts",
  "artifacts": {
    "story_package": "build/story_package.json",
    "shot_ledger": "build/shot_ledger.json",
    "production_script": "ep1-导演生产稿.md",
    "visual_refs": null,
    "reference_video": null,
    "audio_track": null,
    "audio_segments": null,
    "grid_images": []
  }
}
```

**字段规则**

| 字段 | 规则 |
|---|---|
| `archetype` | 必须是上表五值之一 |
| `aspect_ratio` | `9:16` / `16:9` / `21:9` / `1:1` / `4:3` |
| `target_duration_seconds` | 正整数；先问“硬限制还是目标”（见 `duration-policy.md`） |
| `narration_delivery` | `use_tts` / `post_production` / `none`；`use_tts` 时建议同时写 `audio_backend` |
| `artifacts` | 只填本原型必需的；不用的填 `null` |

---

## 四、各原型的必产与闸门

### 4.1 `script_driven`

**必产**：`story_package` → `shot_ledger` → `production_script`

**闸门顺序**

```text
check_project_profile.py --stage plan
  → audit_story.py
  → audit_rhythm_plan.py
  → rhythm_to_scene_ledger.py
  → plan_shots.py --rhythm-plan
  → audit_shot_plan.py
  → audit_performance_beats.py
  → compile_script_plan.py / compile_prompts.py
  → audit_constraints.py
  → audit_artifacts.py
```

**说明**：这是当前完整 SOP；不要为了“省一步”跳过故事包或镜头账本。

### 4.2 `asset_driven`

**必产**：`shot_ledger`（可以有，只是不写台词）+ `visual_refs`（角色/场景/关键帧清单）

**可以跳过**：`story_package` 的完整节拍表、`script-doctor`、`audit_fidelity`（没台词可对）。

**仍然必过**：

- `audit_shot_intent.py`（每镜要有目的与信息点）
- `audit_performance_beats.py`（有动作节拍的镜头）
- `audit_continuity.py`（相邻镜轴线/视线/光向）
- `audit_artifacts.py` + `audit_constraints.py`

**适合**：灾难/动作/氛围/产品/舞蹈等“画面主导、台词很少”的片。

### 4.3 `reference_video`

**必产**：`reference_video`（原视频路径）+ 人物参考图 + `reference_units` 清单

**不产**：故事包、镜头账本、生产稿、image_prompt（如果用参考视频模式）。

**前置验证**：ArcReel 的 `reference_video` 模式目前**未端到端跑通**（见 `reference-video-mode.md`）。
**先跑 1 条 10s 的换人测试**，确认：背景/动作/音乐/卡点保留，人物替换成功，再批量。

### 4.4 `audio_driven`

**必产**：`audio_track`（歌曲或完整配音）+ `audio_segments`（每段起止/歌词/口型点）+ 角色参考图

**关键约束**：

- 视频节点必须能接收音频输入；**先查 ArcReel 自定义 endpoint 是否支持 `audio` 输入**。
- 不支持就**明确告诉用户走云端/外部工具**，不要在本地硬做无声对口型。
- 口型约束块用 `lip_sync`（见 `constraint-blocks.md`）。

### 4.5 `grid_3d`

**必产**：`grid_images`（非空）+ 每格对应的动作/运镜说明

**规则**：

- 宫格只作**预演/拆分源**，最终视频必须用拆出的单格图，不能直接拿宫格当视频首帧（分辨率只剩 1/4）。
- 拆格后的每一格仍要过 `audit_shot_intent.py` 与 `audit_continuity.py`。
- 不套 14 列剧本表。

---

## 五、原型与现有 SOP 的对应

| SOP 步骤 | script | asset | reference_video | audio | grid_3d |
|---|---|---|---|---|---|
| ⓪ 故事引擎 | ✅ | 可选（只写视觉母题） | ❌ | ❌ | ❌ |
| ① 导演规划 | ✅ | ✅ | 参考视频分析 | 音频段落分析 | 宫格分析 |
| ①-A 镜头账本 | ✅ | ✅ | ❌ | 用音频段落 | 用宫格清单 |
| ② 设计/提示词 | ✅ | ✅ | ❌ | ✅（口型） | ✅（每格） |
| ④⑤ 编译 | ✅ | ✅ | 参考视频路径 | 音频路径 | 拆格后编译 |
| ⑧ 质检 | ✅ | ✅ | 保留度检查 | 口型/节拍检查 | 拆格完整度 |

---

## 六、自检

- [ ] `build/project_profile.json` 是否存在？
- [ ] `archetype` 是否显式写出，而不是默认成 `script_driven`？
- [ ] `production_profile` 是否显式写出（或明确接受旧项目 WARN）？
- [ ] `workflow_shape` 是否与 archetype 一致（reference_video / audio_driven / grid_3d）？
- [ ] `aspect_ratio` 是否问过用户？
- [ ] 该原型的必产是否齐全？
- [ ] 不属于本原型的闸门，是否明确跳过并说明原因？
- [ ] `reference_video` / `audio_driven` 是否先做过 1 条端到端验证？
