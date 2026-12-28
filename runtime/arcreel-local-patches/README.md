# local-patches —— 本机对 ArcReel 镜像的定制

这些文件**不属于上游**，是本机改的。通过 `../docker-compose.yml` 的 volumes 挂载进容器，
覆盖镜像内同名文件。这样改动在**容器重建、镜像升级后依然生效**（之前靠 `docker cp`，重建即丢）。

`/app` 不是挂载卷（烤在镜像里），所以只能逐个文件挂，不能挂父目录。

| 本地文件 | 覆盖容器内 | 来源 | 干什么 |
|---|---|---|---|
| `layout_character.md` | `lib/prompts/prompt_templates/templates/partials/asset/sheet/layout/character.md` | 自写 | 角色设定图版面：**3×3 九宫格**（第 1 行全身三视图 + 后 2 行 6 个中近景头部角度）。与画幅比例无关，横竖版通用 |
| `guard_character.md` | `…/partials/asset/sheet/guard/character.md` | 自写 | 配套一致性约束：9 格同一张脸，不得换脸/改脸型 |
| `guard_character_derivative.md` | `…/partials/asset/sheet/guard/character_derivative.md` | 自写 | 角色衍生编辑守住 3×3 九宫格版式与同一张脸（原版写的是三视图，已与本机补丁不一致） |
| `layout_scene.md` | `…/partials/asset/sheet/layout/scene.md` | 自写 | 场景 2×2 四机位：正面 / 左前 45° / 右前 45° / 最深处向外 |
| `guard_scene.md` | `…/partials/asset/sheet/guard/scene.md` | 自写 | 四格同一场景、同一光时；四格都无人物/人影/倒影 |
| `layout_prop.md` | `…/partials/asset/sheet/layout/prop.md` | 自写 | 道具 3×2 六视图：正前/正左/俯视 + 正后/正右/仰视 |
| `guard_prop.md` | `…/partials/asset/sheet/guard/prop.md` | 自写 | 六格同一件道具、材质/颜色/尺寸一致；无人物/手/场景/文字 |
| `generation_input.py` | `lib/artifacts/generation_input.py` | 容器内已打补丁的版本 | 资产图比例跟随项目（原为硬编码 `ASSET_SHEET_CANVAS_RATIO = "16:9"`） |
| `formal_image_commit.py` | `server/services/tasks/formal_image_commit.py` | 容器内已打补丁的版本 | 同上，另一处调用点 |
| `declarative_image_backend.py` | `lib/custom_provider/declarative_image_backend.py` | 容器内版 + 改一个常量 | **图片轮询超时 1800 → 7200 秒**。本机图像后端是本地 WanGP shim（单线程，一张分镜图约 7 分钟），ArcReel 一次并发提交多个任务时，队尾等待 = 并发数 × 单张耗时，30 分钟窗口不够 → `TimeoutError: custom-1 任务超时`，且重试继续堵队列。放到 2 小时可容忍约 17 个任务排队。回滚 = 删本文件 + compose 里对应挂载 |
| `reference_image_numbering.py` | `lib/prompts/reference_image_numbering.py` | 自写 | 分镜图**跨镜连续性**：上一镜的参考图描述由「只参考构图与色调」改为「作为上一镜的直接延续：构图与色调保持一致，且**人物位置、姿态、朝向、光源方向须与上一镜吻合**」。2026-10-15 加 |
| `generate-storyboard_SKILL.md` | `agent_runtime_profile/.claude/skills/generate-storyboard/SKILL.md` | 自写 | 同上，配套改 3 处「只参考构图与色调」的表述。2026-10-15 加 |

## 注意

- **行尾必须是 LF**。宿主机 `<WORK_ROOT>\ArcReel\lib\...` 那份仓库是 CRLF，直接挂进去会把 `\r`
  混进渲染出的提示词（`Avoid:` 行的正则只吃空格与制表符，`\r` 会破坏解析）。所以这里用的是
  从容器取出的 LF 版本，不要用仓库那份覆盖。
- 宿主机仓库（`<WORK_ROOT>\ArcReel\lib`、`server`）与运行中的镜像**不是同一版**，151 个模板文件里
  有 94 个 hash 不同 —— 但差异**纯粹是行尾**（CRLF vs LF），内容同版。所以**不要整目录挂载**。
- 改完这里的文件后必须 `docker restart deploy-arcreel-1` 才生效（提示词模板在模块导入时加载）。
- 只在“重建/升级容器”时才需要动 compose。日常改版面只改本目录 + restart。
- 回滚：删掉 compose 里对应的 4 行挂载再 `docker compose up -d`；原版模板备份在
  `<WORK_ROOT>\arcreel-sheet-experiment\original\`。
