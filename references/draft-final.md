# 草稿 → 选版 → 正片（v3.6.45）

> **只给关键镜用**：开场钩子、情绪高点、结尾钩子。每集最多 3 镜。
> 依据：LibTV《GAEA》用 80 条 `star-video2.5-draft` + 17 条正片；我们本地没有独立草稿模型，
> 用「低分辨率 + 少步数」模拟草稿，选版后再出正片。

---

## 一、前置条件（缺一不可）

1. **shim 空闲**：

```bash
python scripts/shim_preflight.py --require-idle
```

2. **没有正在跑的批次**。批次在跑时**绝不重启 shim**（踩坑 #40：内存队列会丢任务）。
3. 关键镜已经选定（开场 / 高潮 / 结尾），不是整集都做草稿。

---

## 二、进入草稿模式

Windows 启动 shim 前设置环境变量（和 `start-shim.bat` 同一个窗口）：

```bat
set SHIM_RESOLUTION=704x384
set SHIM_NUM_STEPS=10
set SHIM_IMAGE_RESOLUTION=512x512
start-shim.bat
```

- **不设置 = 原行为**（视频 704x1280 / 20 步），向后兼容。
- 覆盖是**进程级**的：shim 运行期间所有任务都走草稿参数。所以草稿要单独开一个窗口跑完，再恢复。
- 启动日志会打印：`草稿覆盖：video=704x384 image=512x512 steps=10`。

---

## 三、出 2 版草稿

对**单个关键镜**提交两次（每次 `force=True` 会新增一个版本）：

```python
generate_videos(project=P, script="episode_1.json", force=True,
                target={"scope": "scene", "ids": ["E1S01"]})
# 等批次 done，再提交第二次
generate_videos(project=P, script="episode_1.json", force=True,
                target={"scope": "scene", "ids": ["E1S01"]})
```

⚠️ **一次只提交一镜**（踩坑 #41：整批提交会把排队时间算进 3600 秒超时）。

---

## 四、看版本、选版

```bash
# 列关键镜的全部版本（只读）
python scripts/video_versions.py --project <项目名> --key-shots --prompt

# 生成联系表（抽帧，免费）
inspect_video_units(project=P, unit_ids=["E1S01"], version=1)
inspect_video_units(project=P, unit_ids=["E1S01"], version=2)
```

选版标准：

1. 动作完成度（该做的动作有没有做完）
2. 角色一致性（脸/发型/服装有没有漂）
3. 物理反馈（重量/惯性/碰撞/脚底接触）
4. 构图与运镜是否服务这一镜的目的

选定：

```bash
python scripts/video_versions.py --project <项目名> --select E1S01=2
```

这条会调用 MCP `select_video_version`，把 current 切到 v2。**不写数据库、不改文件**。

---

## 五、恢复正片参数

1. 关闭草稿窗口（或 `unset` / `set SHIM_RESOLUTION=`）。
2. 重新启动 `start-shim.bat`。
3. 确认启动日志**没有**「草稿覆盖」字样。
4. 对选中的关键镜重新出正片：

```python
generate_videos(project=P, script="episode_1.json", force=True,
                target={"scope": "scene", "ids": ["E1S01"]})
```

5. 再次 `video_versions.py --key-shots` 确认 current 指向正片版本。

---

## 六、成本口径

| 项目 | 实测/估算 |
|---|---|
| 正片 8s | ~26 分钟 |
| 正片 10s | ~45 分钟 |
| 正片 12s | ~52 分钟 |
| 草稿（704×384 / 10 步） | **未实测**；按像素与步数估算约为正片的 1/5–1/4 |
| 每集草稿预算 | 3 镜 × 2 版 = 6 条草稿；**不要整集做草稿** |

> ⚠️ 草稿模式是**新代码，未真跑过**。第一次用先拿 1 镜 5s 做端到端验证，记录实际耗时，再决定是否值得批量。

---

## 七、自检

- [ ] `shim_preflight.py --require-idle` 通过？
- [ ] 没有正在跑的批次？
- [ ] 只选了 3 个关键镜？
- [ ] 草稿窗口的启动日志有「草稿覆盖」？
- [ ] 选版后 current 版本号正确？
- [ ] 恢复窗口的启动日志**没有**「草稿覆盖」？
- [ ] 正片重出后 current 指向正片？
