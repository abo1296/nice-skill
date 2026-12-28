# runtime —— 运行环境资产

> ⚠️ **这里是「权威副本」，不是运行位置。**
> 实际跑的东西还在原处（见下表）。本目录收一份是为了 **skill 自包含** ——
> 换机器/重建时，从这里照表拷回去就能恢复整套环境。

---

## 为什么是副本，不是搬过来

**搬走会立刻弄坏东西**：

| 资产 | 谁在引用它 | 搬走的后果 |
|---|---|---|
| `arcreel-local-patches/` | `deploy/docker-compose.yml` 的 **7 条相对路径挂载** | **7 个补丁全失效**（容器回上游默认） |
| `arcreel-h3-shim/` | `start-shim.bat` + 桌面快捷方式（**相对路径启动**） | 下次启动 shim 找不到脚本 |

所以：**skill 存副本，运行位置不动。**

---

## 三份资产

### ① `arcreel-h3-shim/` —— 本地模型接入层

**实际位置**：`<WORK_ROOT>\arcreel-h3-shim\`

**是什么**：一个宿主机进程（端口 **8210**），把 WanGP 的本地模型包成 ArcReel 能吃的 endpoint。
**没有它，ArcReel 用不了本地模型，只能回云端付费。**

| 文件 | 作用 |
|---|---|
| `shim.py` | 主体（模型转发 + 首尾帧物化 + 台词翻译） |
| `h3-local.json` | 视频 endpoint 定义（i2v，**声明了 `last_frame` 才收得到尾帧**） |
| `h3-local-image.json` | 图像 endpoint 定义 |
| `h3-local-r2v.json` | 参考生视频 endpoint 定义 |
| `.token.txt.example` | 访问口令模板。首次使用复制为 `.token.txt` 并写入随机口令（**切勿提交真实口令**） |
| `start-shim.bat` | 启动脚本（**双击它，不要用 Start-Process 绕过**） |

**关键常量**（改这里，改完**重启 shim**）：
- `RESOLUTION_BY_ASPECT` —— 视频生成分辨率。当前 `9:16 → 704x1280` / `16:9 → 1280x704`。
  **1920×1080 需要大显存，8 GB 卡上 704×1280 已实测可用（显存 4.5/8.2 GB）。**
- 分辨率必须是 **32 的倍数**（H3 硬要求）。

### ② `arcreel-local-patches/` —— ArcReel 源码补丁（7 个）

**实际位置**：`<WORK_ROOT>\ArcReel\deploy\local-patches\`

通过 `docker-compose.yml` 的 bind-mount **覆盖镜像内同名文件**，容器重建/镜像升级后依然生效。
每个补丁干什么 → 见该目录下的 `README.md`。

### ③ `video_dispatcher.py` / `alice_video_dispatcher.py` —— 批量出片调度器

**实际位置**：`<WORK_ROOT>\`

用途：批量跑视频时自动补位（ArcReel 一次提交多个任务，队尾会超时）。
用法：`python video_dispatcher.py <项目> <集id> [间隔秒]`

---

## ⭐ 外部依赖（**不**在本目录，但恢复环境时必须一起装）

上面三份是「我们改的」，下面这些是「别人做的、我们依赖的」：

| 依赖 | 位置 | 大小 | 作用 |
|---|---|---|---|
| **`img-gen-prompts`** | `<CLAUDE_CONFIG_DIR>\skills\img-gen-prompts\` | 53K | **写画面描述前的参考检索** —— 从 21168 条真实提示词 + 35900 张成品图里查「这个镜头该有什么具体元素」。⚠️ **只取画面元素，不抄它的提示词文本**（含 ArcReel 禁用的空泛词）。见 SKILL.md SOP ② / 踩坑 #29#30 |
| **`open-image-prompts`**（数据） | `<CLAUDE_CONFIG_DIR>\open-image-prompts\` | **535 M** | 上面那个 skill 的**数据集**。来源 <https://github.com/NanmiCoder/open-image-prompts> |
| **`OIP_REPO_ROOT`** 环境变量 | `<CLAUDE_CONFIG_DIR>\settings.json` 的 `env` 段 | — | 指向数据仓库。⚠️ 本机 `CLAUDE_CONFIG_DIR=<CLAUDE_CONFIG_DIR>`，改配置要重启；**SOP ② 的命令里已带 `cd` 兜底**，不依赖它是否生效 |
| `ffmpeg-skill` / `ai-image-qc` 等 | `skills/nice-skill/references/vendor/` | 含在 skill 内 | ✅ **这些已经收进来了**，不用单独装 |

**验证外部依赖还活着**：
```bash
cd "<CLAUDE_CONFIG_DIR>/open-image-prompts" && python "<CLAUDE_CONFIG_DIR>/skills/img-gen-prompts/scripts/oip.py" search --intent "突出手部 极近特写 侧光" --limit 3
# 期望：返回 JSON，parsed_intent.must_tags 里有 composition:close-up 之类
```

---

## 恢复整套环境（换机器时）

```
1. skill/scripts/mcp.py          →  已在 skill 内，无需拷（脚本按同目录找它）
2. runtime/arcreel-h3-shim/      →  拷到 <WORK_ROOT>\arcreel-h3-shim\   然后双击 start-shim.bat
3. runtime/arcreel-local-patches/ →  拷到 <WORK_ROOT>\ArcReel\deploy\local-patches\
                                     并在 docker-compose.yml 里恢复 7 条挂载（见该目录 README）
4. runtime/video_dispatcher.py   →  拷到 <WORK_ROOT>\
```

⚠️ **顺序有讲究**：先起 shim，ArcReel 才有后端可用。shim 没起时 ArcReel 会报连不上 `host.docker.internal:8210`。

---

## 副本会漂移 —— 记住谁是权威

**改了运行位置的那份，这里不会自动跟着变。**

- **权威 = 实际运行位置**（上表「实际位置」列）
- 本目录是**快照**，用于恢复，不是日常编辑对象

改了运行位置的 shim/patch 之后，**回来把这里同步一遍**（或者至少知道它已经旧了）。
