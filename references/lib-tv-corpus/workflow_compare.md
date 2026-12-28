# LibTV 案例工作流对照：短剧 / 广告 TVC / 动画 / 古风

数据源：`<LIBLIB_EXPORT>\batch50\cases_full.json`；每类 10 个案例，共 40 个。

说明：部分案例跨类（例如《窃丹》既是古风也是短剧），按**主要生产形态**归类，表中保留标签供复核。

## 四类总览

| 维度 | 短剧 | 广告 TVC | 动画 | 古风 |
|---|---|---|---|---|
| 平均视频节点 | 191.4 | 22.1 | 44.8 | 22.6 |
| 中位视频节点 | 164.5 | 18.5 | 25.5 | 17.5 |
| 中位节点数 | 403.0 | 68.0 | 135.0 | 65.0 |
| 中位单镜时长(s) | 12.0 | 9.5 | 17.5 | 5.0 |
| 使用脚本表的案例 | 0 | 1 | 1 | 0 |
| 使用宫格的案例 | 2 | 2 | 1 | 0 |
| 有音频节点的案例 | 7 | 5 | 5 | 0 |
| 含 draft 模型的案例 | 2 | 1 | 1 | 0 |
| 含放大模型的案例 | 3 | 3 | 4 | 3 |
| 提示词含时间码(≥50%) | 0 | 0 | 1 | 0 |
| 提示词含参考图标记(≥50%) | 10 | 5 | 9 | 4 |
| 提示词含负面约束(≥50%) | 3 | 4 | 5 | 1 |
| 提示词均长(字) | 1670.0 | 856.0 | 1721.0 | 885.0 |

## 短剧（10 个）

| 案例 | 视频 | 节点 | 中位秒/镜 | 主画幅 | 参考图 min/med/max | 主模型链 | 脚本/宫格 | 关键连线 |
|---|---|---|---|---|---|---|---|---|
| 降解师 | 402 | 1377 | 8.0 | 21:9 | 0/1.0/9 | nebula-ultra → star-video2 → lib-image-2 → star-video2-fast | - / 宫格2 | image->image×695, image->video×462, video->video×25 |
| 幕Scene | 293 | 617 | 10.0 | 21:9 | 0/2/9 | star-video2.5-draft → star-video2.5 → lib-image-2.5-s → topaz-video-upscaler | - | image->video×798, video->video×224, image->image×185 |
| 非妖哉-哑女小荷 | 207 | 684 | 5.0 | 4:3 | 0/1/9 | star-video2 → lib-image-2 → nebula-ultra → kling-v3-omni | - / 宫格1 | image->image×442, image->video×284, video->image×72 |
| 长生无忌第20集 | 205 | 400 | 15.0 | 16:9 | 0/6/15 | star-video2 → star-video2.5 → lib-image-2.5-s → nebula-ultra | - | image->video×1173, audio->video×431, image->image×54 |
| 抵达之前 before arrive | 165 | 406 | 9.0 | 16:9 | 1/3/6 | star-video2.5 → doubao-seedream-5-0-pro → lib-image-2.5-s → seed-audio-1.0 | - | image->video×486, image->image×45, audio->audio×9 |
| 《窃丹-求水》 | 164 | 476 | 15.0 | 16:9 | 0/4.0/10 | lib-image-2 → star-video2.5 → star-video2 → seed-audio-1.0 | - | image->video×673, audio->video×177, image->image×79 |
| 我东北丫头在日本我还能让你欺负了?《东北子涵整治日本高中》 | 124 | 255 | 14.0 | 16:9 | 0/3.0/6 | star-video2-fast → star-video2.5 → volcano-subtitle-eraser → lib-image-2 | - | image->video×389, audio->video×166, video->image×17 |
| 微恐短片《回魂》 | 120 | 294 | 10.0 | 16:9 | 0/3.0/9 | star-video2.5 → star-video2-fast → star-video2 → kling-v3-omni | - | image->video×415, audio->video×86, video->video×29 |
| 过道生人 | 119 | 211 | 20.0 | 16:9 | 0/8/18 | star-video2.5 → lib-image-2.5-s → star-video2.5-draft → lib-image-2 | - | image->video×879, image->image×55, video->video×8 |
| 《弥寿计划》Ⅴ | 115 | 180 | 25.0 | 21:9 | 0/8/12 | star-video2.5 → lib-image-2 → mj-v8.2 → lib-image-2.5-s | - | image->video×659, video->video×112, video->image×4 |

**该类共同点**

- 平均 **191 个视频节点**（中位 164），四类里最重；`image->video` 是主链，常见 `image->image` 做分镜变体、`audio->video` 接口播/对白、`video->video` 做延长/接续。
- 中位单镜 **12 秒**；参考图中位 1–8 张；10 个案例里 **0 个用脚本表**，剧本多在画布外完成。
- `star-video2.5` 是主力，`star-video2`/`kling` 做补充；角色/场景资产图承担跨镜一致性。

## 广告 TVC（10 个）

| 案例 | 视频 | 节点 | 中位秒/镜 | 主画幅 | 参考图 min/med/max | 主模型链 | 脚本/宫格 | 关键连线 |
|---|---|---|---|---|---|---|---|---|
| 600年鸭界顶流，出单曲了 | 64 | 241 | 5.0 | 16:9 | 1/2.0/7 | lib-image-2.5-s → kling-v3-omni → star-video2.5-draft → star-video2-mini | - | image->image×150, image->video×138, video->video-clip×3 |
| 运动相机TVC广告 | 44 | 238 | 5.0 | 16:9 | 1/1.0/3 | nebula-2-flash → kling-v3-omni → kling-video-o3 → nebula-ultra | 脚本41行/14列 / 宫格31 | image->image×69, image->video×42, script->group×5 |
| 超写实电影级人像旅拍VLOG | 27 | 58 | 6.0 | 16:9 | 2/2/3 | star-video2 → lib-image-2 → nebula-ultra → star-video2.5 | - | image->video×55, image->image×2 |
| 《小米空调·巨省电》电商广告TVC案例｜附含主图详情案例 | 19 | 130 | 11.0 | 16:9 | 4/12/12 | aurora-3-prime → star-video2.5 → lib-image-2 → nebula-ultra | - | image->video×195, image->image×63, video->video×18 |
| 呱比的悲催时刻 | 19 | 78 | 15.0 | 16:9 | 0/0/5 | nebula-ultra → star-video2 → aurora-3-prime → lib-image-2 | - | image->image×30, image->video×23, image->text×20 |
| 首尔有点甜 | 18 | 49 | 15.0 | 16:9 | 2/4.0/7 | star-video2-fast → lib-image-2 → star-video2.5 | - | image->video×69, audio->video×27, image->image×6 |
| 智能穿戴产品 TVC 尝试｜高级感 | 16 | 129 | 7.0 | 16:9 | 0/0.0/6 | nebula-ultra → kling-v3-omni → nebula-2-flash → aurora-3-prime | - / 宫格16 | image->image×89, image->video×21 |
| 《火了之后》 | 9 | 29 | 8.0 | 9:16 | 1/1/1 | lib-image-2 → cvlm-5.5 → star-video2.5 → nebula-ultra | - | image->video×9, video->video×9, text->video×9 |
| 展示类服装工作流 | 3 | 11 | 12.0 | 9:16 | 0/0/3 | aurora-3-prime → volcano-video-upscaler → star-video2-fast → volcano-subtitle-eraser | - | image->video×3, image->text×2, video->video×2 |
| 007版时装TVC / Takemaru | 2 | 7 | 30.0 | 16:9 | 3/3.5/4 | star-video2.5 | - | image->video×7 |

**该类共同点**

- 平均 **22 个视频节点**（中位 18.5），四类里最轻；`image->image`（产品图变体）与 `image->video` 并重，产品特写/功能镜集中。
- 中位单镜 **9.5 秒**；全部 16:9；参考图中位 1–4 张，但《小米空调》用到 12 张。
- 纯 TVC 样本只有 6 个，本组另补了品牌向/旅拍/服装展示 4 个相邻案例；宫格 2/10。

## 动画（10 个）

| 案例 | 视频 | 节点 | 中位秒/镜 | 主画幅 | 参考图 min/med/max | 主模型链 | 脚本/宫格 | 关键连线 |
|---|---|---|---|---|---|---|---|---|
| 繁城之下 | 206 | 381 | 11.0 | 16:9 | 0/2.0/8 | star-video2.5 → topaz-video-upscaler → lib-image-2.5-s → seed-audio-1.0 | - | image->video×453, video->video×91, audio->video×89 |
| 东方曜/《查无此人》难道人只能为他人而活？ | 71 | 136 | 24.0 | 21:9 | 0/5/9 | star-video2.5 → seedream-4 → star-video2 → lib-image-2 | - | image->video×317, video->image×9, image->image×3 |
| 《妲己·缘起》｜一念初生，万物有情 | 38 | 93 | 20.0 | 16:9 | 1/3.0/6 | star-video2.5 → doubao-seedream-5-0-pro → star-video2.5-draft → nebula-ultra | - | image->video×129, image->image×3, video->image×2 |
| 大象｜L’ELEFANTE | 34 | 134 | 26.0 | 16:9 | 0/4.0/8 | lib-image-2.5-s → star-video2.5 → lib-image-2 → topaz-video-upscaler | - | image->video×122, image->image×49, video->video×10 |
| 王与刃 | 26 | 249 | 22.0 | 16:9 | 0/4.0/12 | star-video2.5 → lib-image-2 → topaz-image-upscaler → media-platform | - / 宫格1 | image->video×85, image->image×48, video->image×15 |
| 《山海奇都之听月楼惊变》 | 25 | 157 | 21.0 | 21:9 | 0/8/15 | lib-image-2.5-s → star-video2.5 → lib-image-2 → nebula-ultra | - | image->video×183, image->image×82, video->video×28 |
| 第1集:《当混的姐成了全省第一》 | 14 | 45 | 14.0 | 16:9 | 4/6.0/6 | star-video2.5 | - | image->video×77 |
| 《铁兵小队》一键出片工作流+角色裂变 | 14 | 84 | 15.0 | 16:9 | 1/1.0/1 | lib-image-2 → star-video2 → mj-niji7 → cvlm-5.5 | - | image->image×43, image->video×14, text->video×13 |
| 《猫镇外送指南》01 | 13 | 47 | 12.0 | 21:9 | 1/5/7 | star-video2.5 → star-video2-fast → aurora-3-prime | - | image->video×61, audio->video×11, video->image×8 |
| 武松 | 7 | 273 | 10.0 | 16:9 | 2/3/5 | star-video2-fast → aurora-3-prime → kling-v3-omni → nebula-ultra | 脚本37行/14列 | image->video×22 |

**该类共同点**

- 平均 **45 个视频节点**（中位 25.5）；`image->video` + `image->image` + `video->video` 三链并存。
- 中位单镜 **17.5 秒**，四类最长；参考图中位 2–8 张；**4/10 用放大模型**；draft→final 与宫格/角色裂变是特色。
- 动画类的角色设计/3D 资产节点占比高，动作镜常靠 `star-video2.5` + `kling` 组合。

## 古风（10 个）

| 案例 | 视频 | 节点 | 中位秒/镜 | 主画幅 | 参考图 min/med/max | 主模型链 | 脚本/宫格 | 关键连线 |
|---|---|---|---|---|---|---|---|---|
| 大闹天宫 | 63 | 148 | 15.0 | 16:9 | 2/5/11 | star-video2.5 → lib-image-2 → star-video2 → nebula-ultra | - | image->video×351, image->image×2 |
| 《云阙天宫》中式美学 | 36 | 122 | 4.0 | 16:9 | 0/0.5/1 | mj-v8.2 → aurora-3-prime → topaz-video-upscaler → star-video2.5 | - | video->video×34, image->video×18, text->video×18 |
| 二郎显圣真君 | 26 | 60 | 5.0 | 16:9 | 0/1.0/2 | kling-v3-omni → star-video2.5 → MiniMax-Hailuo-H3 → topaz-video-upscaler | - | image->video×25, video->video×3, video->image×1 |
| 国风武侠《江湖》 | 20 | 113 | 4.5 | 16:9 | 1/1.0/1 | mj-v8.2 → nebula-ultra → star-video2.5 → lib-image-2 | - | image->image×27, material-style->image×24, video->video×20 |
| 中式美学丨古风胶片 | 19 | 70 | 5.0 | None | 1/1/1 | mj-v8.2 → kling-video-o3 → aurora-3-prime → mj-v8.1 | - | image->video×19 |
| 知否知否应是绿肥红瘦丨中式美学 | 16 | 107 | 13.5 | 16:9 | 3/5.5/7 | mj-v8.2 → star-video2.5 → lib-image-2 → aurora-3-prime | - | image->video×81, video->video×16, image->image×15 |
| 天宫 | 15 | 22 | 5.0 | 16:9 | 1/1/2 | kling-v3-omni → mj-v8.2 → MiniMax-Hailuo-H3 → star-video2 | - | image->video×16 |
| 东方美学仙宫 | 12 | 45 | 5.0 | 16:9 | 0/0.5/1 | mj-v8.2 → aurora-3-prime → volcano-video-upscaler → kling-v3-omni | - | text->text×6, text->video×6, video->video×6 |
| 古风少女田园生活 | 11 | 25 | 5.0 | 16:9 | 1/1/1 | kling-video-o3 → mj-v8.2 → kling-v3-turbo → kling-v3-omni | - | image->video×11 |
| 中式巨构——云顶仙宫 | 8 | 32 | 4.0 | 16:9 | 1/1.0/1 | mj-v8.2 → star-video2-mini → lib-image-2 | - | image->image×16, image->video×8 |

**该类共同点**

- 平均 **22.6 个视频节点**（中位 17.5）；`image->video` 为主，**0/10 有音频节点**，基本是纯画面风格片。
- 中位单镜 **5 秒**，四类最短；16:9 为主；参考图中位 0.5–1 张，很多是单图反复生成。
- **0 个脚本表、0 个宫格**；靠风格词 + 场景/人物参考图逐镜扩展，适合作为视觉风格与提示词样本库。

## 跨类结论

1. **四类都不是「先写完整剧本再全自动拆镜」**：40 个案例里只有 2 个用脚本表（运动相机 TVC 41 行/14 列、武松 37 行/14 列）。短剧/动画靠资产+镜头链，广告靠产品+卖点，古风靠风格+场景。
2. **模型栈高度集中**：视频 `star-video2.5` 是绝对主力；图片 `lib-image-2/2.5`、`nebula-ultra`、`doubao-seedream`；后期 `topaz` 放大。比我们目前的单模型链更分层。
3. **提示词长度分层**：短剧/动画均长约 **1600–1700 字**，广告/古风约 **850–900 字**；参考图标记覆盖短剧 10/10、动画 9/10，广告 5/10、古风 4/10。
4. **显式时间码并不普遍**：只有 1 个动画案例 ≥50% 的提示词含 `0–4s` 这类时间码；多数案例用长段自然语言动作描述 + 参考图编号。
5. **单镜时长分层**：古风 **5 秒**最短，广告 **9.5 秒**，短剧 **12 秒**，动画 **17.5 秒**最长。
6. **可直接借的**：① 动画类的 draft→final 两段式；② 广告类的产品特写/卖点镜清单；③ 古风类的场景参考图组；④ 短剧类的角色一致性链；⑤ 长提示词里的「风格 + 参考图 + 动作 + 负面约束」四段式。