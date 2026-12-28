# arcreel-h3-shim

把本地 **WanGP** 的 **MiniMax H3** 接进 **ArcReel** 的桥接服务。

ArcReel 要求视频供应商提供「HTTP + JSON 提交 + 按任务 ID 轮询」的接口，而 WanGP 的公开
API 是进程内 Python 调用（`shared/api.py`），两者不兼容。这个 shim 就是中间那层。

```
ArcReel (Docker 容器)
   │  POST http://host.docker.internal:8210/videos
   ▼
shim.py ──► WanGP 单工作线程队列 ──► shared.api.submit_task()
   ▲                                        │
   │  GET /videos/{id} → video_url          ▼
   └── GET /files/{name} ◄──────── H3 生成的 mp4（480x832，带立体声）
```

## 启动

**最简单：双击 `start-shim.bat`**（口令自动从同目录的 `.token.txt` 读取）。

> 首次使用：把 `.token.txt.example` 复制为 `.token.txt`，写入你自己生成的随机口令（与 ArcReel 供应商的 `api_key` 保持一致）。

窗口要保持开着 —— 关掉就等于停掉服务。

手动启动（等价）：

```bash
cd "<SHIM_DIR>"  # 你放置 shim 的目录
SHIM_TOKEN="<与 ArcReel 供应商 api_key 一致的口令>" \
  "<WANGP_ROOT>/env_venv/Scripts/python.exe" shim.py
```

口令也可从 `.token.txt` 取（该文件末尾有换行，`set /p` 会自动只取第一行）。

必须设 `SHIM_TOKEN`，否则拒绝启动。

## 重启电脑后怎么恢复

| 组件 | 需要做什么 |
|---|---|
| **Docker Desktop** | 无需操作 —— 已设开机自启，等托盘图标变绿（约 1 分钟） |
| **ArcReel 容器** | 无需操作 —— `restart: unless-stopped` 会自动恢复，浏览器开 http://localhost:1241 |
| **本 shim** | ⚠️ **必须手动** —— 双击 `start-shim.bat`，窗口保持开着 |

**验证**：浏览器访问 <http://127.0.0.1:8210/health> 应返回 `{"status": "ok", ...}`。

**不启动 shim 的后果**：ArcReel 本身照常能开，但**出图/出片会失败**（连不上本地网关）。
云端供应商（ark / dashscope）不受影响。

**首次任务会等数分钟** —— shim 要加载 21GB 权重。HTTP 服务在加载期间仍然响应，任务状态报
`loading`（ArcReel 侧映射为 `queued`），不会超时。

## 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `SHIM_TOKEN` | **必填** | Bearer 令牌，须与 ArcReel 供应商的 `api_key` 相同 |
| `SHIM_PORT` | `8210` | 监听端口 |
| `SHIM_WAN_GP_ROOT` | `<WANGP_ROOT>` | WanGP 安装目录 |
| `SHIM_OUTPUT_DIR` | `<WANGP_ROOT>\arcreel_out` | 产物目录 |
| `SHIM_MODEL_TYPE` | `minimax_h3_fl2va_pruned` | 模型 |
| `SHIM_NUM_STEPS` | `20` | 采样步数 |
| `SHIM_PUBLIC_BASE` | 空 | 留空则用请求的 `Host` 头拼 `video_url`（保证与 ArcReel 的 base_url 同源） |
| `SHIM_CONSOLE_OUTPUT` | `0` | 设为 `1` 把 WanGP 的生成日志打到控制台 |

## HTTP 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 免鉴权健康检查 |
| POST | `/videos` | 入队，立刻返回 `{"id":"..."}` |
| GET | `/videos/{id}` | `{"status":"queued\|loading\|running\|succeeded\|failed","video_url":"..."}` |
| POST | `/images` | 入队（H3 still-image 模式），立刻返回 `{"id":"..."}` |
| GET | `/images/{id}` | 同上，产物字段是 `image_url` |
| GET | `/files/{name}` | 流式返回产物（mp4 / png / jpg，按扩展名给 Content-Type） |

## 图像生成（H3 still-image 模式）

走 H3 的 `image_mode: 1`，出一张静止图，不带音频、不涉及时长与帧数。参考图经
`image_guide` + `video_prompt_type: "V"` 传入（实测有效）。

**图像路径忽略请求里的 `model_type`，固定用 `SHIM_MODEL_TYPE`** —— ArcReel 里图像模型行
用的是独立 model_id（与视频行区分），那个 id 不是 WanGP 认得的模型名。

### 已知短板（实测 2026-10-13）

| 项 | 情况 |
|---|---|
| **中文文字** | **必乱码**。聊天截图、标题卡、招牌类画面不可用 |
| 分辨率 | 480×832 偏低（云端 Seedream 是 1080×1920） |
| 参考图 | 上限 **1 张**（ArcReel 分镜通常绑 3 张：角色+场景+道具） |
| 速度 | 约 2 分钟/张 |

**适用**：无文字的画面（人物、场景、氛围）。
**不适用**：靠文字叙事的内容 —— 那类仍应走云端 Seedream。

## 画面比例 → 分辨率

生成分辨率固定按比例映射（要求 32 对齐），视频与图像共用：

| `aspect_ratio` | 分辨率 |
|---|---|
| `9:16` | `480x832` |
| `16:9` | `832x480` |
| `1:1` | `704x704` |
| 其他/缺省 | `480x832` |

## 性能与限制

- **慢**：视频实测约 **1.25 分钟/秒**（4 秒片段约 5.5 分钟）；图像约 2 分钟/张。
- **串行**：WanGP 同一时刻只允许一个任务，shim 用单工作线程排队（**视频与图像共用一条队列**）。
  ArcReel 并发提交只会积压。
- **H3 必产音频**，没有关闭开关；本项目选择保留原声。

## ArcReel 侧已注册的东西

| | 视频 | 图像 |
|---|---|---|
| 端点定义 | `ce-1`（`h3-local.json`） | `ce-2`（`h3-local-image.json`） |
| 供应商 | `custom-1`（`http://host.docker.internal:8210`） | 同左 |
| 模型 | `custom-1/minimax_h3_fl2va_pruned` | `custom-1/minimax_h3_fl2va_pruned_image` |
| 项目级后端字段 | `video_backend` / `video_provider_i2v` | `default_image_backend` / `image_provider_t2i` / `image_provider_i2i` |

重新注册时，按上面「端点定义 / 供应商 / 模型」表格在 ArcReel 的供应商管理页手动添加，或用 HTTP 接口（`/videos`、`/images`、`/health`）对接。

## 排错

| 现象 | 原因 / 处理 |
|---|---|
| 容器内 `curl host.docker.internal:8210/health` 不通 | Windows 防火墙拦了；放行 8210，或改 `SHIM_PUBLIC_BASE` + `base_url` 用宿主局域网 IP |
| 任务长时间停在 `loading` | 正常，模型在加载。看 shim 控制台日志 |
| `WanGP session already has a generation in progress` | 不该出现（已串行化）。若出现说明有别的进程在用同一 WanGP |
| ArcReel 报 `declarative_response_extract_failed` | shim 没返回 `video_url`；确认任务状态是 `succeeded` |
| 生成产物找不到 | 看 `SHIM_OUTPUT_DIR`；shim 会把产物复制成 `arcreel_{job_id}.mp4` |
