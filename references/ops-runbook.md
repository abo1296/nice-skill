# 暂停 / 恢复 / 僵尸任务处理（运维 runbook）

> 2026-10-19 实测踩坑后写成。**暂停不是「关掉窗口」**：shim 停了，ArcReel 仍会把任务显示为「进行中」，
> 直到轮询超时；而直接改数据库又可能把库写坏。

## 一、先记住三个硬事实

1. **`cancel_generation_batch` 只取消排队中的任务**；执行中的任务会返回在 `skipped_running` 里，API 拒绝取消。
2. **停掉 shim 不会让 ArcReel 的任务立刻结束**：ArcReel 仍在轮询 provider，视频任务最长可挂到 `video_poll_timeout_seconds`（本机常设 10800 秒）。
3. ⛔ **ArcReel 运行时不要直接写 `arcreel.db`**。Windows bind mount + WAL 下，宿主机直写会写坏数据库（实测：一条任务的多个字段变成 `\x00`，整个库报 `database disk image is malformed`）。**要写库，先停容器。**

## 二、状态检查

```bash
python <skill>/scripts/project_ops.py status \
  --project <项目名> \
  --db "<WORK_ROOT>/ArcReel/deploy/projects/arcreel.db"
```

输出：任务统计、在途任务、shim 端口 8210、health。

## 三、暂停（推荐一条命令）

```bash
python <skill>/scripts/project_ops.py pause \
  --project <项目名> \
  --db "<WORK_ROOT>/ArcReel/deploy/projects/arcreel.db" \
  --stop-shim --stop-arcreel --restart-arcreel
```

它按顺序做：

1. 按批次调 `cancel_generation_batch`（只取消排队中的）；
2. 如果有 running 任务，**先停 ArcReel 容器**（释放数据库锁）；
3. 把 running 任务落 `failed`，原因写「用户暂停」；
4. 停掉监听 8210 的 shim；
5. 重新拉起 ArcReel 容器并等 `/health` 返回 200。

**如果不想让 ArcReel 重新起来**：去掉 `--restart-arcreel`，UI 会离线，直到你手动 `docker start deploy-arcreel-1`。

**dry-run**：

```bash
python <skill>/scripts/project_ops.py pause ... --stop-shim --stop-arcreel --dry-run
```

## 三-B、并发资产生成卡死：`sqlite3 unable to open database file`

**症状**（2026-10-22 `reversal-triptych` 实测）：

- `generate_assets` 一次提交十几张图，部分任务在 `batch_tasks` 里显示 `failed`，`problem` 却是 `null`；
- 数据库里 `tasks.error_message` 写着 `(sqlite3.OperationalError) unable to open database file`；
- 同时另有几条任务长期 `running`，GPU 空闲，shim 也收不到新 job——批次被卡住。

**原因**：ArcReel 并发写 SQLite + Windows bind mount/WAL，偶尔打不开库；不是模型或资产描述的问题。

**处置**（不要直写 DB）：

1. `project_ops.py pause --project ... --db ... --stop-arcreel --restart-arcreel`：停容器释放锁 → running 落 failed → 重启容器；
2. 检查已落盘的资产（`characters/`、`scenes/`、`props/`），只补真正缺的；
3. 补生成时 **一张一张来**（`generate_assets type=... names=[...]`），不要一次并发十几张；
4. 每张完成后再提交下一张，直到齐。

**预防**：大批量资产分小批（建议 ≤3 张/批）或逐张提交；出现 `failed + problem=null` 先查 `tasks.error_message`，不要盲目重跑整批。

## 四、恢复

```bash
python <skill>/scripts/project_ops.py resume \
  --project <项目名> \
  --db "<WORK_ROOT>/ArcReel/deploy/projects/arcreel.db"
```

如果 shim 没起，它会打印：

1. 双击 `<WORK_ROOT>\arcreel-h3-shim\start-shim.bat`（**不要用 `Start-Process cmd /c`**，会绕过 token 注入）；
2. `python <skill>/scripts/shim_preflight.py`；
3. 再跑一次 `resume`，确认 health ok 并看 `next_action`。

⚠️ **暂停时落 failed 的任务不会自动重试**。恢复后按 `get_workflow_plan` 的 `next_action` 重新提交；已生成的资产/分镜会复用。

## 五、任务卡在 running 怎么办

先判断 shim 是否真的在跑：

```bash
python <skill>/scripts/shim_preflight.py
```

- shim 在跑 → 用 `project_ops.py pause` 正常收口；
- shim 不在、UI 还显示「进行中」→ 僵尸任务，走 `pause`（会停 ArcReel → 落 failed → 再拉起）。

## 六、数据库写坏后的恢复（最后手段）

1. `docker stop deploy-arcreel-1`；
2. 备份 `arcreel.db`（**不要再写它**）；
3. 用 sqlite3 CLI 逐表导出/恢复（`.dump` 若以 `ROLLBACK; -- due to errors` 结尾，说明 dump 不完整，改用逐表 `CREATE + INSERT SELECT`）；
4. 新库跑 `pragma integrity_check` 和 `pragma foreign_key_check`；
5. 替换 `arcreel.db`，`docker start deploy-arcreel-1`；
6. 用 `list_projects` / `get_workflow_plan` 验证。

> 实测损失：只有 1 条被直写损坏的任务行；其余 829 条任务、228 个批次、用户与自定义端点均恢复。
> **教训：暂停流程里，停容器是写库的前置条件，不是可选项。**

## 七、恢复后自检清单

- [ ] `project_ops.py status`：在途 0
- [ ] `shim_preflight.py`：health ok、在途 0
- [ ] `project_ops.py resume`：health ok、`next_action` 正常
- [ ] `list_projects` 能看到项目
- [ ] `get_workflow_plan` 的 `script_item_count` 没变
- [ ] 已生成的资产/分镜仍在（`storyboards/`、`characters/` 等目录）
