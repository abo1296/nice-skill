# nice-skill（奈斯 skill）

**ArcReel 视频生产一站式 skill** —— 从剧本到成片，含运行环境资产。

把一句「我要做一集短剧」变成 ArcReel 里的成品视频。五层链路，层层有闸门，**失败关闭**：

```mermaid
flowchart LR
    A[一句话创意/剧本] --> B[编剧层<br/>麦基+救猫咪]
    B --> C[导演层<br/>v5.2 分镜/节奏]
    C --> D[设计层<br/>表演/摄影/运镜]
    D --> E[契约层<br/>编译成 ArcReel 成品剧本]
    E --> F[品控层<br/>几十道 audit_* 闸门]
    F --> G[投递 ArcReel]
    G --> H[资产/分镜/视频生成]
    H --> I[时间线合成/成片/QA]
```

> 主文件是 **`SKILL.md`**（约 1800 行，规则 + SOP + 闸门清单），先读它。本 README 只做导览。
> 想马上跑起来 → 看 **[QUICKSTART.md](QUICKSTART.md)**。

## 目录结构

```
nice-skill/
├─ SKILL.md            # 主文件：规则 + SOP + 闸门清单（先读）
├─ scripts/            # 近 90 个脚本：
│                      #   · arcreel_tools.py / workflow_status.py —— ArcReel 官方能力薄封装
│                      #   · audit_*.py —— 几十道「失败关闭」硬闸门（资产/节奏/参考图/字幕…）
│                      #   · timeline_to_cut_map.py / review_footage.py —— 时间线与成片验收
│                      #   · make_voice.py / make_bgm.py / separate_vocals.py —— 声音
│                      #   · nice_doctor.py —— 环境自检
├─ references/         # 40+ 份方法论与手册（导演、分镜、节奏、提示词写法、资产卡、声音…）
│  ├─ changelog.md     # 版本历史（v3.x 逐版变更）
│  ├─ pipeline-sop.md  # 动作说明书
│  └─ vendor/          # 收录的第三方技能原文 + PROVENANCE.md（来源/版本/许可证台账）
├─ runtime/            # 运行环境资产副本：本地模型 shim、ArcReel 源码补丁、批量调度器
├─ tests/              # 单元测试（145 项，Python unittest）
├─ QUICKSTART.md       # 快速开始
├─ LICENSE             # 非商用许可（保留所有权利；vendor 第三方不在范围内）
└─ .gitignore
```

## 触发词

「奈斯 skill」「奈斯」「ArcReel 剧本」「写一集剧本」「成品剧本」「投进 ArcReel」「跑一遍 ArcReel」「剧本转分镜并投递」等。

## 运行前置

| 依赖 | 必需性 | 说明 |
|---|---|---|
| ArcReel 部署 | 必需 | 视频生产平台（Docker 部署，默认 `http://localhost:1241`），本 skill 的投递目标 |
| Python 3.11+ | 必需 | 脚本主要用标准库；少数脚本有额外依赖，见各脚本文件头 |
| ffmpeg / ffprobe | 必需 | 成片与音频处理 |
| WanGP + MiniMax H3 本地模型 | 可选 | 本地免费出图/出视频；通过 `runtime/arcreel-h3-shim/` 接入，见 `runtime/README.md` |
| open-image-prompts 数据 | 可选 | 写画面描述前的参考检索（`OIP_REPO_ROOT`） |

### 环境变量

脚本里自带的默认路径是**原作者本机路径**，换机器请用环境变量覆盖（也可以改各脚本顶部的默认值）。
先跑 `python scripts/nice_doctor.py` 看缺什么。

| 环境变量 | 作用 |
|---|---|
| `ARCREEL_PROJECTS_ROOT` | ArcReel 项目根目录（包含各项目的 characters/scenes/props） |
| `ARCREEL_DEPLOY` | ArcReel 的 deploy 目录（含 `.env`、`docker-compose.yml`） |
| `ARCREEL_BASE_URL` / `ARCREEL_BASE` | ArcReel API 地址，如 `http://127.0.0.1:1241` |
| `ARCREEL_TOKEN` | ArcReel API 口令（或写入 `~/.arcreel_token`） |
| `WANGP_ROOT` / `WANGP_PYTHON` | WanGP 安装目录 / 它自带的 `python.exe` |
| `SHIM_DIR` / `SHIM_PATH` / `SHIM_TOKEN` / `SHIM_PORT` | 本地模型 shim 的目录、脚本路径、口令、端口（默认 8210） |
| `NICE_SKILL_SCRIPTS` | 含 `mcp.py` 的目录（批量调度器 import 用） |
| `NICE_SKILL_VOICE_OUT` / `NICE_SKILL_BGM_OUT` | 语音 / BGM 输出目录 |
| `OIP_REPO_ROOT` | open-image-prompts 数据仓库目录（可选） |

### 文档里的路径占位符

`SKILL.md`、`references/`、`runtime/` 中的示例命令使用占位符，**按你的实际路径替换**：

| 占位符 | 原意 |
|---|---|
| `<WORK_ROOT>` | 放置 ArcReel 项目、输出物的工作根目录 |
| `<CLAUDE_CONFIG_DIR>` | Claude Code 配置目录（内含 `skills/`、`settings.json`） |
| `<WANGP_ROOT>` | WanGP 安装目录 |
| `<SHIM_DIR>` | `arcreel-h3-shim` 运行目录 |
| `<LIBLIB_EXPORT>` | LibTV 画布导出数据目录（仅语料分析用，非必需） |

## 测试与自检

```bash
python scripts/nice_doctor.py                                 # 环境自检
python -m unittest discover -s tests -p "test_*.py"           # 145 项单元测试
python scripts/run_gates.py --project <项目路径> --stage all   # 项目闸门体检
```

## 第三方内容声明

`references/vendor/` 下收录了若干第三方技能/方法的原文，来源、版本、许可证与取舍理由逐条记录在
**`references/vendor/PROVENANCE.md`**。使用或再分发前请先读该文件：

- 标注 **MIT / Apache-2.0** 的条目遵循各自许可证；
- 标注 **未声明许可证** 的条目，版权归原作者所有，本仓库仅作学习研究收录；如原作者要求，可联系删除。

本仓库自有部分（`SKILL.md`、`scripts/`、`runtime/`、`tests/`、自有 `references/`）采用 **非商用许可（保留所有权利）**：可免费用作个人学习、研究与非商业项目；**禁止任何商业用途**，商业授权请联系作者。全文见 [LICENSE](LICENSE)。

## 版本

当前版本 **v3.6.125**（2026-11-05）。逐版变更见 `references/changelog.md`。

English: [README.en.md](README.en.md)
