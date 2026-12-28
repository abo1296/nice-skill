# LibTV 案例语料（v3.6.46）

> 这里放 **50 个广度样本** 的轻量数据（元数据 + 指标 + 提示词分析），不放大图/视频。
> 原始画布（103 个 `{uuid}.json` / `{uuid}.detail.json`，约 154MB）在 `<LIBLIB_EXPORT>\batch50\`，不进 skill 仓库。

## 三层关系

| 层 | 数量 | 用途 | 文件 |
|---|---|---|---|
| 全量抓取 | **103** | 有公开画布且已有成片的案例索引 | `cases_meta_all.json` |
| 广度分析 | **50** | 看模型/时长/画幅/参考图/提示词分布 | `50-case-index.md`、`analysis50.md`、`analysis50.json` |
| 深度对照 | **40** | 短剧/广告 TVC/动画/古风各 10 个，提炼生产画像 | `../lib-tv-40-case-study.md`、`workflow_compare.md` |

## 文件说明

| 文件 | 内容 |
|---|---|
| `50-case-index.md` | 50 案例聚合统计 + 逐案表（视频/节点/模型/时长/画幅/参考图/脚本/宫格/标签） |
| `analysis50.md` | 50 案例逐案表 + 模型/时长/画幅统计 + 每案最长视频提示词（1500 字截断） |
| `analysis50.json` | 50 案例结构化指标（脚本分析产物） |
| `cases_meta_50.json` | 50 案例元数据（uuid/名称/作者/标签/成片/封面/节点数） |
| `cases_meta_all.json` | 103 案例元数据（全量索引） |
| `workflow_compare.md` | 40 案例四类工作流对照（短剧/广告/动画/古风） |
| `workflow_compare.json` | 40 案例对照的结构化数据 |

## 怎么用

1. **选画像**：先看 `../production-profiles.md` 的四画像；需要更多样本时查 `50-case-index.md`。
2. **写提示词**：从 `analysis50.md` 找同类案例的最长提示词，看它如何写风格/参考图/动作/负面约束；只取结构，不抄原句。
3. **做工作流对照**：看 `workflow_compare.md` 的四类差异（时长、参考图、音频、宫格、脚本表）。
4. **查单案**：用 uuid 到 `<LIBLIB_EXPORT>\batch50\{uuid}.json` 读原始 nodes/edges；`{uuid}.detail.json` 里有成片/封面/标签。
5. **不要**把这里的云端模型名（star-video2.5 / kling / mj 等）当成本机依赖；它们只是案例事实。

## 数据口径

- 节点/连线来自 `snapshotData`；视频节点只统计 `type=video` 且 `action=video_generate`。
- 提示词长度是**完整渲染 prompt**（Style + Reference_Images + Scene + Composition + Avoid）；`audit_production_profile.py` 用 `scene+action` 近似，带宽见 `../production-profiles.md`。
- 参考图数量取 `params.imageList / mixedList`；不含「上一分镜图」。
- 时长/画幅取 `params.settings`；部分 30s 节点可能不是单镜。
- 50 个案例是 103 个中的广度样本；40 个深对照是另一套选择，两者有重叠但不完全相同。
