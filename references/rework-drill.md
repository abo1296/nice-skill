# 单镜返工闭环（实测手册）

> 目标：成片里只有一镜不对时，**只重生这一镜**，不重跑全链、不重跑整集。
> 这条链在 v3.6.40 之前只查清了机制、没真重生过；本文件记录实测过程与结果。

## 一、信号在哪（别找错字段）

| 动作 | 返回字段 | 含义 |
|---|---|---|
| `patch_episode_script` 改某镜提示词 | **`regeneration_required_ids`** | 这一镜已 stale，需要重生 |
| `get_workflow_plan` | `needs_replan_ids` | ⚠️ 是 `reference_video` 用的，**不是**这条链的信号 |
| `generate_videos` 不带 `force` | `total: 0` | stale 的不会自动排！ |
| `generate_videos(force=True)` | 批次 member = 目标镜 | 只排这一镜 |

## 二、六步操作

```python
# 0. 先确认成片/分镜已存在；改完不会自动重生
# 1. 只改这一镜的提示词（fields 必须是嵌套对象）
r = patch_episode_script(project=P, script="episode_1.json",
                         base_revision=rev,
                         operations=[{"op": "update", "id": "E1S05",
                                      "fields": {"image_prompt": {...},
                                                 "video_prompt": {...}}}])
assert "E1S05" in r["script_patch"]["regeneration_required_ids"]

# 2. 确认不带 force 不排（这是预期的，不是 bug）
r0 = generate_videos(project=P, script="episode_1.json",
                     target={"scope": "scene", "ids": ["E1S05"]})
assert r0["generation_batch"]["counts"]["total"] == 0

# 3. 带 force 只排这一镜
r1 = generate_videos(project=P, script="episode_1.json", force=True,
                     target={"scope": "scene", "ids": ["E1S05"]})
assert r1["generation_batch"]["members"][0]["unit_id"] == "E1S05"

# 4. 轮询 get_generation_batch 到 done
# 5. 确认 versions/videos 多了一条新版本，且 current_version 指向它
# 6. 回写生产稿/compile 产物，保持账本一致（否则下次审计会抓出来）
```

## 三、实测记录

（2026-10-19，`reborn-revenge-v3`，E1S01）

- 分镜图：`generate_storyboards(segment_ids=["E1S01"])` → 成功（约 3 分钟）。
- 视频：`generate_videos(target={"scope":"scene","ids":["E1S01"]})` → 预检 `submittable=true`，9s / `custom-1` 本地模型 / 估算 0 美元。
- 待视频出片后，执行「改提示词 → 看 `regeneration_required_ids` → 无 force 验证 total=0 → force 重生 → 对比版本」并在此回填结果。

## 四、坑

1. **改完不会自动重生**：必须显式 `force=True`。
2. **不带 force 连 stale 都不排**：实测 `total: 0`。
3. **`needs_replan_ids` 不是这个信号**：它在 `workflow_plan` 里，服务 reference_video。
4. **一次只提交 1 条视频**：本地单卡，批量提交会把排队时间算进 3600s 超时。
5. **改完提示词要同步生产稿**：否则 `audit_shot_plan` / `audit_artifacts` 会报不一致。
