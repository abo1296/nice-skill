# 约束块库（v3.6.44）

> **来源**：LibTV 首页 10 个公开案例。几乎每个高质量视频提示词都有一大段
> 「不要… / 禁止… / 必须…」，比我们的单行 `Avoid` 细得多。
> 但他们的写法是**动作、台词、音效、负面约束混在一个 prompt 里**；
> 我们只吸收「约束内容」，仍然按 ArcReel 契约分字段。

---

## 一、怎么声明

### 全局默认（生产稿顶部，可选）

```markdown
## 约束配置
- default：character_lock, space_lock, no_bgm
```

### 单镜追加（每镜 `**exec**` 里，可选）

```markdown
**exec**
constraints：one_take, physics_real
```

**合并规则**：单镜 + 全局默认，去重；不写就是没有。
**未知 profile**：编译时告警，审计时 FAIL（防止拼错名字后静默失效）。

---

## 二、九个 profile

| profile | 中文 | 追加到 | 短语（逐字） |
|---|---|---|---|
| `character_lock` | 人物一致性 | 图片 + 视频 | `人物外貌、发型、服装与配饰全程保持一致`；`禁止换脸、复制或分身` |
| `prop_lock` | 道具连续性 | 图片 + 视频 | `关键道具不能消失、换手、变形或改变材质` |
| `space_lock` | 空间连续性 | 图片 + 视频 | `背景结构、机位关系与光位保持不变` |
| `one_take` | 一镜到底 | 视频 | `一镜到底，禁止切镜、跳切、转场与黑场` |
| `lip_sync` | 口型同步 | 视频 | `口型与人声逐字同步，不自行配音、不改台词、不重复、不跳拍` |
| `no_bgm` | 无 BGM | 视频 | `不要 BGM、字幕或额外台词` |
| `physics_real` | 物理写实 | 视频 | `动作具备真实重量、惯性、碰撞反馈与脚底接触` |
| `character_swap` | 参考视频换人 | 视频 | `保留原视频的动作、运镜、背景、音乐与卡点，只替换人物` |
| `product_lock` | 产品一致性 | 图片 + 视频 | `产品外形、logo、配色、材质与比例不得改变` |

> 短语在 `scripts/constraint_profiles.py` 里只有一份；本文档是它的说明，**改短语必须两边一起改**。

---

## 三、按题材选

| 题材/原型 | 建议 profile |
|---|---|
| 剧情/短剧 | `character_lock` + `space_lock` + `no_bgm` |
| 一镜到底/追逐 | `one_take` + `physics_real` + `character_lock` |
| 音乐/对口型 | `lip_sync` + `no_bgm` + `character_lock` |
| 产品/广告 | `product_lock` + `space_lock` + `physics_real` |
| 参考视频换人 | `character_swap` + `prop_lock` |
| 3D/宫格流 | `character_lock` + `space_lock` |

---

## 四、和 `Avoid` 的区别

- **`Avoid`**：ArcReel 官方要求的负向块，固定追加在 `video_prompt.action` 末尾（BGM、字幕、水印、Logo）。
- **约束块**：题材级的具体约束，追加在 `Avoid` **之前**，属于正面动作描述的一部分。
- 两者不重复：`no_bgm` 的「不要 BGM、字幕或额外台词」与 `Avoid: BGM、文字字幕…` 是**双保险**，不是冗余。

---

## 五、硬闸门

```bash
python scripts/audit_constraints.py \
  --production ep1-导演生产稿.md \
  --prompts build/prompts.json
```

- 声明了 profile，但对应短语没出现在 `image_prompt.scene` / `video_prompt.action` → **FAIL**
- profile 名拼错 / 不在九个之内 → **FAIL**
- 没声明任何 profile → 通过（向后兼容旧稿）

---

## 六、自检

- [ ] 这一镜是「一镜到底」吗？声明 `one_take`。
- [ ] 有 BGM 风险吗？声明 `no_bgm`（视频原生音轨仍要抽查）。
- [ ] 有对口型/歌曲吗？声明 `lip_sync`。
- [ ] 多人物同框吗？声明 `character_lock`。
- [ ] 关键道具会换手/消失吗？声明 `prop_lock`。
- [ ] 参考视频换人吗？声明 `character_swap`。
- [ ] 有产品特写吗？声明 `product_lock`。
