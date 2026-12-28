# 快速开始（QUICKSTART）

照这 5 步走，第一次跑通一条最小流程。

## 0. 准备

- **ArcReel**：按它的官方说明用 Docker 部署好，浏览器能打开 `http://localhost:1241`。
- **Python 3.11+**、**ffmpeg**（在 PATH 里）。
- 可选：本地模型（WanGP + MiniMax H3），不做本地生成可以跳过，用云端供应商。

## 1. 安装 skill

```bash
git clone https://github.com/abo1296/nice-skill.git ~/.claude/skills/nice-skill
```

Windows 也可以直接把仓库复制到 `%USERPROFILE%\.claude\skills\nice-skill`。

装好后在 Claude Code 里说「奈斯 skill」应该能命中。

## 2. 配置路径（环境变量）

先自检，看哪些变量没设：

```bash
cd ~/.claude/skills/nice-skill
python scripts/nice_doctor.py
```

按输出设置环境变量（Windows PowerShell 示例，写入你的用户环境变量）：

```powershell
setx ARCREEL_PROJECTS_ROOT "D:\ArcReel\projects\projects"
setx ARCREEL_DEPLOY        "D:\ArcReel\deploy"
setx ARCREEL_BASE_URL      "http://127.0.0.1:1241"
setx ARCREEL_TOKEN         "<你的 ArcReel 口令>"
# 可选：本地模型
setx WANGP_ROOT            "D:\WanGP"
setx WANGP_PYTHON          "D:\WanGP\env_venv\Scripts\python.exe"
```

设置完重开终端再跑一次 `python scripts/nice_doctor.py`，确认没有 FAIL。

> 也可以不改环境变量，直接改各脚本顶部的默认路径（搜 `os.environ.get` 就能找到）。

## 3. 可选：启动本地模型 shim

只走云端可以跳过这一步。

1. 把 `runtime/arcreel-h3-shim/` 复制到你的 `SHIM_DIR`（如 `D:\arcreel-h3-shim`）
2. 把 `.token.txt.example` 复制为 `.token.txt`，写一个随机口令（与 ArcReel 里该供应商的 `api_key` 一致）
3. 双击 `start-shim.bat`，窗口保持开着
4. 浏览器打开 `http://127.0.0.1:8210/health`，看到 `{"status":"ok",...}` 即成功

ArcReel 补丁（`runtime/arcreel-local-patches/`）是可选的，只有做本地模型高级玩法时才需要，见 `runtime/README.md`。

## 4. 跑最小流程

在 Claude Code 里进入一个工作目录，说：

```
用 nice-skill 写一集 60 秒的短剧：……
```

skill 会按 `SKILL.md` 的 SOP 走：生成成品剧本 → 投递 ArcReel → 之后每一步看 ArcReel 的 `get_workflow_plan` 返回的 `next_action`。

也可以先手跑闸门单测确认环境：

```bash
python -m unittest discover -s tests -p "test_*.py"
```

## 5. 常见问题

| 现象 | 处理 |
|---|---|
| 脚本报找不到路径（`W:\...`、`D:\...`） | 对应环境变量没设；看 README「环境变量」表 |
| `nice_doctor.py` 报 Python FAIL | 装 Python 3.11+ 并确保 `python` 指向它 |
| `make_bgm.py` / `make_voice.py` 报缺 `diffusers` 等 | 用 WanGP 自带的 python 跑（`WANGP_PYTHON`） |
| ArcReel 连不上本地 8210 | shim 没起，或 Windows 防火墙拦了；看 `runtime/arcreel-h3-shim/README.md`「排错」 |
| 本地生成很慢 | 正常：H3 约 1.25 分钟/秒视频，首次还要加载 21GB 权重 |
| 文档里出现 `<WORK_ROOT>` 等占位符 | 那是原作者的目录约定，换成你的实际路径 |

## 下一步

- 主规则：`SKILL.md`
- 逐版历史：`references/changelog.md`
- 最新版本变更：看 `git tag` / Releases
