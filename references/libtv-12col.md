# LibTV 12 列分镜工作流 + 英文 AI 提示词（2026-10-30 用户指定）

用户投喂的 LibTV「影视顶级分镜脚本生成」工作流。**剧情/故事板项目默认按这张表写生产稿**，
不要只写中文画面描述。

## 12 列

| # | 列 | 写什么 | 落到生产稿 exec |
|---|---|---|---|
| 1 | 镜号 | `01`… | 分镜块标题 |
| 2 | 景别 | 远景/全景/中远景/中景/中近景/近景/特写/大特写 | `shot：<景别>，<运镜>，<焦段>` |
| 3 | 镜头角度 | 平视/略俯/俯视/略仰/仰视/过肩/侧拍 | `angle：…` |
| 4 | 运镜 | 固定/缓推/缓拉/左摇/右摇/上摇/下摇/跟拍/手持 | `shot：景别，<运镜>，焦段` |
| 5 | 构图 | 三分法/居中/对称/前景遮挡/过肩/框架构图 | `composition：…`（同时写进 `scene_anchor`） |
| 6 | 画面内容 | 可拍的中文事实（谁·在哪·做什么·看哪） | `action：…` + `subject：…` |
| 7 | 台词 | 原文，逐字 | `dialogue：…` |
| 8 | 音效 | 环境声/动作声 | `ambiance：…` |
| 9 | 光效 | 光源+方向+色温 | `light：…` |
| 10 | **AI 英文提示词** | 直接送图的英文描述 | `ai_prompt_en：…` |
| 11 | 时长 | 秒 | 分镜块标题 |
| 12 | 导演备注 | 为什么这么拍 | `note：…` |

## AI 英文提示词列（硬要求）

- **英文**，写清：主体 + 站位 + 朝向 + 视线落点 + 镜头角度 + 构图 + 光效 + 焦段 + 画幅（`9:16 vertical`）。
  `audit_storyboard_design.py` 会查：去掉角色名后英文 <12 字母或中文 >8 字 → **FAIL**（说明还在用中文组装）。
- 中文只保留**角色名**做参考图绑定，例如 `Lin Chuan (林川)`；其余全英文。
  编译器两条路径都会把 `@[角色]` 转成纯名字（ArcReel 会把锚渲染成「图1」，本地 Qwen Image 会当分格编号 → 上下两格/黑边）；参考图由 `characters_in_scene` 挂。
- 画面里出现谁，就必须在 `characters_in_scene` 里挂谁，哪怕只是背影/过肩；提示词写清前景是谁、中景是谁。
- 人物不能看镜头：写 `looking at each other, not at the camera` / `looking off-screen`；机位在轴线一侧。
- 不写 `text / sign / logo / label / caption / watermark` 等词；纸、本、牌、箱写 `plain / blank / solid cover`。
  中文同理：正向画面不写「文字/字幕/招牌/标签/logo/水印」（「包装」不算，正常道具可以写）。
- 空镜写具体物件和距离（`85mm macro, 0.8m`），不要只写环境。
- 约束块（`character_lock` 等）在英文路径自动追加**英文短语**，不混中文；审计接受中英任一种。

## 视频动作列（FL2VA，本地 H3）

- `video_prompt.action` 用 **英文**：`action_en：…`；中文动作会被 H3 念出来。
  角色名也只用英文（`Zhao`），**不要写成 `Zhao (老赵)`**——括号里的中文会被闸门判「含中文」。
- 台词仍走 `utterances`，由 shim 转成 `<d>[Chinese] …</d>`；不要在 action 里写台词。
- 无声镜写 `The subject stays silent, lips closed.` + 英文环境声。
- action 不内嵌 `Avoid:`（渲染器统一加；闸门不区分大小写）；也不写文字类词。
- 本地 shim `render_official_fl2va` 负责把 `Action/Camera_Motion/Ambiance_Audio/Dialogue`
  转成 H3 官方三段式；不要把中文 `Action:` 直接发给 H3。

## 生产中怎么用

1. 先在 `build/shot_table_12col.md` 把 12 列填完（或直接写进生产稿 exec 的 `ai_prompt_en/action_en`）。
2. `compile_prompts.py`：有 `ai_prompt_en` 时直接用它做 `image_prompt.scene`；
   有 `action_en` 时用它做 `video_prompt.action`。两条路径都转纯名字，并按语言追加中/英约束短语。
3. 编译后跑 `audit_storyboard_design.py`（人/参考图/视线/文字诱导词）和
   `audit_fl2va_action.py`（中文动作 FAIL）。
4. 先出 1–4 镜小样，人工确认后再批量；不要一次排几十镜。
