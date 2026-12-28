# 全免费模式（绕过云端文本与 TTS）

> **状态**：2026-10-16 在 `sheet-lab` 项目上**端到端实测通过**（成片出得来、旁白是本地音频有铁证）。
> ⚠️ **这是应急通道，不是日常路径。** 它手改 ArcReel 的内部文件，**升级就可能失效**。
> 日常仍走正常流程（云端文本 + 云端 TTS）；只有在"一分钱不想花"或"云端不可用"时才用。

---

## 零、为什么需要

**配置层面无解**，有实证：

```
GET /api/v1/system/config  →  options.text_backends   = ark/doubao-* ×4 + dashscope/qwen* ×6   ← 全云端
                               options.audio_backends = dashscope/qwen3-tts-flash                ← 只有 1 个，云端
GET /api/v1/system/config/model-candidates  →  顶层桶只有 image / video
```

**自定义 provider（`custom-1` = WanGP 本地）只注册 image / video 两类**，文本与音频**没有任何自定义入口**。
WanGP 本身也只是扩散模型运行器，不跑 LLM。

所以绕法必须发生在**文件层** —— 好在 ArcReel **从磁盘读**，改完即生效（不需要重启）。

---

## 零-B、⭐ 完整链路 —— 「分镜/提示词/生成/旁白全本地」的执行顺序

> **这一节回答「本地跑到底是几步、每步谁干、哪些验过」。** 下面是**一条完整流程**，不是零散技巧。

| # | 做什么 | 谁做 | 工具 | 验过吗 |
|---|---|---|---|---|
| 0 | **导演生产稿**（.md：总账/档案锚/走表/逐镜块+exec） | **我**（SOP①） | — | ✅ 已有产物 `duangong/ep1-导演生产稿.md` |
| 1 | 生产稿 → `script_plan.json` | 脚本 | `compile_script_plan.py` | ✅ 18 镜 / 2 镜**编译**过（18 镜没投递） |
| 2 | 投递成正式脚本 | **正式 API** | **`upload_source`** → `open_draft` → `promote_draft` → `confirm_script_review` | ✅ **`smoke-test` 真投递过**（正式脚本已生成，见 §1.1） |
| 3 | 生产稿 → `prompts.json`（`image_prompt`/`video_prompt`） | 脚本 | `compile_prompts.py` | ✅ 18 镜 / 2 镜**编译**过 |
| 4 | 灌进正式脚本 | **正式 API** | `patch_episode_script` | ✅ **`smoke-test` 真灌过**（`problems: []`） |
| 5 | **出资产图 / 分镜图 / 视频** | ArcReel → `custom-1` | — | ✅ **`smoke-test` 真出过**：资产 3 张 + 分镜 2 张 + 视频 2 条 |
| 6 | 造旁白 wav（24kHz/单声道） | 脚本 | `make_voice.py`（IndexTTS 2.5） | ✅ **9–10 秒/句 + 情感标签生效** |
| 7 | 替进项目 + 物化 | ⚠️ **手改内部文件** | §二「四处同改」+ `GET /presentations/videos/{unit}?variant=use_tts` | ✅ **`smoke-test` E1S01 物化成功**；digest 用容器内算法核算**逐字一致** |
| 8 | **造 BGM** | 脚本 | `make_bgm.py`（`stable_audio3`） | ✅ **`smoke-test`：12s 曲 + ArcReel 自动算增益 2.0893** |
| 9 | **建时间线 + 摆 BGM / 转场** | **正式 API** | `create_timeline(from="script")` → `edit_timeline(insert_bgm …)` | ✅ **`smoke-test` 跑过**（`tl-f36f1c3a`，BGM 0→10.33s） |
| 10 | **渲染 + 响度质检** | ArcReel + 脚本 | `render_final_cut(burn_subtitles=false)` → `vendor/ffmpeg-skill` 的 `loudness.py` | ✅ **出片 1080×1920 / 10.33s；−19.5 → −14.3 LUFS** |

**四条要点**：
1. **步骤 2 / 4 / 9 走的是正式 API，不是改文件** → **升级不会坏**；只有**步骤 7** 是手改内部文件（脆）。
2. **图 / 视频 / BGM / 旁白 / 分镜 / 提示词 全是本地免费**；`text_backends` 与 `audio_backends` 那两项云端配置**根本不会被用到**（因为我们绕过了对应的工具）。
3. **`smoke-test`（1 场 2 镜）已把步骤 0–10 全部串起来跑通**，成片见
   `smoke-test/renders/episode_1/tl-f36f1c3a/final_cut.with_narration.no_subtitles_loudnorm.mp4`。
4. ⚠️ **只验过 2 镜**；`>2` 镜（比如 16 镜一集）**没真跑过** —— 首次真拍仍建议先拿 3–5 镜小样。

---

## 一、文本层：绕过 `generate_script_plan` 与 `generate_episode_script`

### 1.1 手写 script_plan

**目标文件**：`{项目}/drafts/episode_{N}/script_plan_normalized_script.json`

```json
{
  "title": "第1集 标题",
  "scenes": [
    {
      "scene_id": "E1S01",
      "duration_seconds": 6,
      "segment_break": true,
      "characters_in_scene": ["角色A"],
      "scenes": ["场景名"],
      "props": ["道具名"],
      "scene_description": "<与原文连续重叠 <8 汉字的画面描述>",
      "utterances": [
        {"kind": "voiceover", "speaker": null, "text": "旁白文本"},
        {"kind": "dialogue",  "speaker": "角色A", "text": "台词"}
      ],
      "source_text": "<对应的原文片段，台词写成 `旁白：xxx` / `角色A：xxx` 的扁平格式>"
    }
  ]
}
```

**⭐ 实测顺序（6 步 · 2026-10-16 smoke-test）**：

| # | 调用 | 说明 |
|---|---|---|
| 1 | `upload_source(role="episode", source_kind="screenplay")` | ⭐ **排在最前，必须有** —— 本集派生源文 `source/episode_1.txt` 由它产出，第 5 步 promote 会回来读它 |
| 2 | 写 `drafts/episode_{N}/script_plan_normalized_script.json` | 即上面那份（我们自己编译出来的） |
| 3 | `open_draft(doc_type="drama_script_plan")` → 拿 `revision` | ✅ 实测**不需要先有 episode ledger**：项目 `episode_count=0` 时也能正常开草稿，返回 `violations: []` |
| 4 | `patch_project(table="characters"/"scenes"/"props", entries={名称: {description: ...}})` | 登记本集用到的资产（不登记，第 5 步报 `unregistered_asset`） |
| 5 | `promote_draft(base_revision=<revision>)` | 登记成正式脚本。❌ 缺第 1 步会报「未找到本集派生源文 `.../source/episode_1.txt`；请先运行分集规划工具（`plan_episodes`）…」——**正是这个报错反推出第 1 步是必须的** |
| 6 | `confirm_script_review()` | ✅ 实测返回「script_plan 已确认并整份转为正式脚本，全部分镜待编写，prompt_authoring 视觉生成已放行（status=confirmed）」 |

> ⭐ **`plan_episodes` 不需要。** 它只服务**整本源文**（`whole_source`）的自动分集；
> 这里第 1 步 `role="episode"` **已经直接建好了这一集**，根本不用再分集。
> ⚠️ 第 5 步那条报错文案会**叫你去跑 `plan_episodes`** —— **别照做**，回去补 `upload_source` 才对。
> ⚠️ **覆盖已有集时 `upload_source` 必须带 `episode_id=N`**（实测 2026-10-19）：不带会**新建一集**
> （`reborn-revenge-v3` 误建 episode 2）；删掉用 REST `POST /api/v1/projects/{name}/episodes/{id}/delete`
> （先返回 `confirmation_required` + `impact.revision`，再带 revision 重调）。

**三个坑**：

| 现象 | 原因 | 处置 |
|---|---|---|
| `promote_draft` 报 `unregistered_asset` | 引用的角色/场景/道具没在项目里登记（**实测一次报 6 处**：2 镜 ×（角色 / 场景 / 道具）） | 先 `patch_project{table:"characters"/"scenes"/"props", entries:{...}}` 登记，再 promote |
| `confirm_script_review` 报 `待处置: *.invalid.json` | `promote_draft` 失败会留下隔离文件 | 删掉 `drafts/episode_{N}/*.invalid.json*`（含 `.lock`），重来 |
| `confirm_script_review` 报 `formal script_plan artifact is not registered` | 只写文件不够，要**登记** | 必须走 `promote_draft` 登记，不能只放文件 |

> ⚠️ `open_draft` **不能凭空开草稿** —— `script_plan` 草稿文件不存在时它报 `draft_source_missing`。
> 这正是**第 2 步（写文件）要排在第 3 步（open_draft）之前**的原因。
> 但它与「要不要有 episode ledger」无关 —— 账本为空（`episode_count=0`）也能开，见上表第 3 步。

### 1.2 手写提示词

`confirm_script_review` 之后正式脚本里 `image_prompt` / `video_prompt` 是 `null`（`pending_authoring`）。
用 `patch_episode_script` 灌进去：

```python
ops = [{"op": "update", "id": "E1S01", "fields": {
    "image_prompt": {
        "scene": "@[角色A]……",
        "composition": {"shot_type": "Medium Close-up",
                        "lighting": "……（约 5000K）",
                        "ambiance": "……"}},
    "video_prompt": {"action": "……", "camera_motion": "Static", "ambiance_audio": "……"}
}}]
patch_episode_script(project, script="episode_1.json", base_revision=rev, operations=ops)
```

**两个坑**：

- ⛔ **`fields` 必须是嵌套对象**。写成点号路径 `{"image_prompt.scene": "..."}` 会报 `operation_invalid`
  （尽管工具描述里写着"嵌套字段用点号路径" —— **描述与实际不符**）。
- ⛔ `image_prompt.composition.lighting` 等是 **schema 必填**，缺了报 `schema_invalid`（错误信息会指到具体路径）。

### 1.2-B ⛔ 工具参数名不一致 —— 动手前先 `tools/list` 拿 schema

实测（2026-10-16 smoke-test）：同一条链路里，**取「哪一集」这个参数的名字竟然不统一**，照直觉写必错。

| 工具 | 取集参数 | 实测要点 |
|---|---|---|
| `open_draft` / `promote_draft` / `confirm_script_review` / `generate_assets` | **`episode_id`** | 传集号（如 `1`） |
| `get_episode_script` / `generate_storyboards` | **`script`** | 传**剧本文件名**，如 `"episode_1.json"` |
| `generate_videos` | **`script`** + `target={"scope":"episode","episode_id":1}` | ⚠️ **实测试了 4 次参数才对** —— 光给 `script` 不够，还要一个 `target` 对象 |

⭐ **建议：动手前先 `tools/list` 拿 schema，别猜参数名。**
「带 `episode_id` 的」和「带 `script` 的」两组工具混着调，是最容易卡住的地方（同一件事两种叫法）。

### 1.3 别忘了

`image_prompt` / `video_prompt` 的写法仍要守 `arcreel-contract.md` 的规矩（禁术语、禁空泛词、禁搬运）。
**绕开的是"谁来写"，不是"怎么写"。**

---

## 二、TTS 层：用本地音频替掉云端 TTS

### 2.0 ⭐ 先造音频 —— `make_voice.py`（IndexTTS 2.5，2026-10-16 实测通过）

**不用再拿 Windows Huihui 凑合了**（那个音质像导航语音）。WanGP 里有 **IndexTTS 2.5**：
中文原生 + **情感引导** + 语速控制 + 音色克隆。

```bash
"<WANGP_ROOT>/env_venv/Scripts/python.exe" "<CLAUDE_CONFIG_DIR>/skills/nice-skill/scripts/make_voice.py" \
  --text "[sadness]她把信纸折好，放回信封，指尖在封口上停了一会儿。" \
  --ref "<WORK_ROOT>/ArcReel/deploy/projects/projects/duangong/audio/segment_E1S01.wav" \
  --out-dir "<WORK_ROOT>/_voiceout"
```

**实测数据（2026-10-16）**：

| | |
|---|---|
| **单句耗时** | **9–10 秒**（对比：视频 25 分钟/条） |
| 输出 | WanGP 原出 22050 Hz → 脚本自动转 **24000 Hz / 单声道 / pcm_s16le** ✅ |
| 权重 | 首次自动下：`IndexTTS25_GPT_bf16`（**1.63 GB**）+ 若干小文件 |
| 显存 | 会起自己的 WanGP 会话，**与 shim 抢** —— 跑前确认 shim 空闲 |

**参考音色从哪来**：项目里**已有的云端旁白**就行 —— `{项目}/audio/segment_*.wav`
（实测用 `duangong/audio/segment_E1S01.wav`：24 kHz / 单声道 / 3.52 s，够用）。
⭐ 这样**音色与之前的云端版本一致**，切换时成片听感不跳。

**情感标签**（IndexTTS 独有 —— 云端 `qwen3-tts-flash` 没有这个）：

- 行内写 `[sadness]`，**持续到下一个标签**（`[happy] 你好。[calm] 我们有时间。`）
- 实测真的会识别（它加载了 `qwen_emo_model` 专做这件事）：
  ```
  >> detected emotion from keywords: 'sadness' -> {'happy': 0.0, 'angry': 0.0, 'sad': 1.0, ...}
  ```
- **8 种**：`happy` / `angry` / `sad` / `afraid` / `disgusted` / `melancholic` / `surprised` / `calm`
- ⭐ **这正好是短剧旁白要的** —— 「她强忍眼泪」不再只能靠语气描述，可以直接标 `[sad]`

**接入时 `versions.json` 写什么**（§2.1 ③ 那个 JSON）：

```json
"tts_provider_id": "local", "tts_model_id": "index-tts-25",
"tts_voice": "<参考音频的标识>", "tts_speed": null
```

⚠️ ⭐ **digest 只由 5 个值决定**（源码 `lib/speech/narration_delivery.py:75`）：
`text` / `provider_id` / `model_id` / `voice` / `speed` ——
**写什么名字都行，只要两处一致**（`versions.json` 里写的 == 算 digest 时传的 settings）。
**这就是换本地 TTS 不用改 ArcReel 任何代码的原因。**

---

**渲染时真正读的是 `versions/audio/<unit>_v1_<时间戳>.wav`**，不是 `audio/`。四处要同时改，缺一处就报
`narration_missing`（blocking，只阻断 with_narration 版本）或渲染期 `final_cut_presentation_unavailable`。

### 2.1 四处一起改

**① `audio/segment_<unit>.wav`** —— 当前文件。格式 **24 kHz / 单声道 / pcm_s16le**：

```bash
ffmpeg -i 你的音频 -ar 24000 -ac 1 -c:a pcm_s16le audio/segment_E1S01.wav
```

**② `versions/audio/<unit>_v1_<本地时间戳>.wav`** —— 版本快照（**渲染真正读这个**）。文件名时间戳用本地时间，形如 `20261016T114940`。

**③ `versions/versions.json` 的 `audio.<unit>`**：

```json
{"current_version": 1,
 "versions": [{
   "version": 1,
   "file": "versions/audio/E1S01_v1_20261016T114940.wav",
   "prompt": "<旁白文本，须与 script_plan 里的一致>",
   "created_at": "<UTC ISO>Z",
   "tts_provider_id": "local", "tts_model_id": "windows-sapi-huihui",
   "tts_voice": "Microsoft Huihui Desktop", "tts_speed": null,
   "tts_basis_digest": "<见 2.2>",
   "artifact_episode": 1,
   "artifact_audio_basis": {"kind": "narration-delivery/tts-audio",
                            "kind_version": 1, "digest": "<同一个 digest>"},
   "tts_actual_duration_seconds": <⚠️ 逐条 ffprobe 实测，别照抄上一条>,
   "execution_script_file": "episode_1.json",
   "_previous_current_version": 0}]}
```

⚠️ **`tts_actual_duration_seconds` 必须逐条实测**（实测 2026-10-16 smoke-test 踩到）：
两条旁白都被填成 `4.4`（照抄第一条），实测其实是 **3.425 / 0.998** →
`GET /presentations/videos/{unit}?variant=use_tts` 报 **422「旁白已超出实际媒体边界」**。改成实测值后立刻成功。

```bash
ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 <那个 wav>
```

⚠️ **没有旁白的镜（只有 `dialogue`）不需要做 `use_tts` 物化** —— 它本来就不适用
（smoke-test 的 E1S02 只有台词「够了。」→ 报 422 是**正确的**）。
判据：`read_timeline` 返回的 `clips[].narration` 是不是 `null`。

**④ `.arcreel_artifacts.json` 的 `entries`**：

```python
key = 'artifact-key-v1:' + base64.urlsafe_b64encode(
    json.dumps(['episode-audio', <集id>, '<unit>'], separators=(',', ':')).encode()
).decode().rstrip('=')
entries[key] = {"artifact_path": f"audio/segment_{unit}.wav", "basis_digest": "<同一个 digest>"}
```

### 2.2 ⛔ 两个致命细节

**（a）artifact key 的 base64 必须用紧凑 JSON**

```python
json.dumps(parts, separators=(',', ':'))    # ✅  ["episode-audio",1,"E1S01"]
json.dumps(parts)                            # ❌  ["episode-audio", 1, "E1S01"] —— 带空格
```

带空格的 key 会被判 **`invalid key`**，**整个 manifest 读不了** —— 连 `get_generation_batch` 都报
`internal_error: artifact manifest contains an invalid key`，项目直接不可用。

> 验算法：`duangong` 的真实 key 是 `artifact-key-v1:WyJlcGlzb2RlLWF1ZGlvIiwxLCJFMVMwMSJd`
> （紧凑版），**不是** `...IiwgMSwgIkUxUzAxIl0`（带空格）。**别手抄，用代码算。**

**（b）`tts_basis_digest` 不是文件 hash**

它是「按 (旁白文本 + TTS settings) 算出的**确定性依据**」，由
`lib/artifacts/artifact_version_provenance.py::build_narration_audio_basis_from_canonical_text(text, settings)`
算出。校验逻辑在 `_validated_audio_basis`：`basis != expected or tts_basis_digest != expected.digest` 就拒。

**在容器里调它算**（容器 python 是 `/app/.venv/bin/python`，不是 `/usr/local/bin/python`）：

```python
# gen_basis.py
import sys; sys.path.insert(0, '/app')
from lib.artifacts.artifact_version_provenance import (
    build_narration_audio_basis_from_canonical_text, TtsSynthesisSettings, ArtifactBasisDescriptor)
s = TtsSynthesisSettings(provider_id='local', model_id='windows-sapi-huihui',
                         voice='Microsoft Huihui Desktop', speed=None)
d = ArtifactBasisDescriptor.from_basis(
        build_narration_audio_basis_from_canonical_text(text, s))
print(d.digest)
```

```bash
docker cp gen_basis.py deploy-arcreel-1:/tmp/
docker exec deploy-arcreel-1 /app/.venv/bin/python /tmp/gen_basis.py
```

### 2.3 物化呈现（**必做，否则渲染失败**）

改完上面四处，时间线的 `issues` 会清空、`narration.end` 会正确填上 —— **但渲染仍会失败**：

```
final_cut_presentation_unavailable: media version lacks typed presentation provenance
```

因为还缺 `presentations/<key>.use_tts.json` 与 `subtitles/<key>.use_tts.json`。
它们**不会自动生成**，要调这个**只读端点**（免费、会持久化）：

```
GET /api/v1/projects/{项目}/presentations/videos/{unit}?variant=use_tts
```

不带 variant 默认是 `post_production`；`use_tts` 版本需要 audio 版本齐备才算得出来。
调用成功后 `presentations/episode_1/` 下会出现 `*.use_tts.json`。

> 对照：`duangong` 有 `*.use_tts.json` + `*.post_production.json` 两套；
> 手工放完 audio 若只跑过默认 variant，就只有 `post_production` 那套 → 渲染必失败。

---

## 三、怎么证明"真的用了我的音频"（铁证实验）

**光看内容对不出来** —— 云端和本地会念同一句文本。用**因果实验**：

1. 把某一条的音频换成**等长静音**（**不要动 `prompt`**，否则 digest 变、会被校验拒）
2. 重跑 2.3 的物化 + 重渲染
3. 比对比成片该段的 **RMS**：

| | 换静音那段 (0–4.4s) | 没动的那段 (11.0–13.5s) | 无旁白对照段 |
|---|---|---|---|
| 真音频 | **1570.2** | 1532.6 | 78.3 |
| 换静音 | **14.8** | 1532.7 | 78.3 |

**换哪个文件的音频，成片那段就跟着变** → 证明渲染读的确实是放进去的文件。

```bash
# 抽段算 RMS
ffmpeg -ss <起点> -t <时长> -i 成片.mp4 -f s16le -ac 1 -ar 24000 - | python -c "
import sys,numpy as np; a=np.frombuffer(sys.stdin.buffer.read(),dtype=np.int16).astype(np.float32)
print((a**2).mean()**.5)"
```

---

## 四、代价（诚实，别只讲收益）

| | |
|---|---|
| **文本** | 每个分镜的 `image_prompt`/`video_prompt` 要**手写**。3 镜好办，`duangong` 那种 16 镜是大工作量。质量取决于写的人（v5.2 框架仍在，不会更差）。 |
| **TTS** | ✅ **已解决**（2026-10-16 实测）：WanGP **`index_tts25`** —— **9–10 秒/句**，中文 + **情感标签** + 音色克隆 + 语速控制，格式自动转好。见 §2.0。**零安装兜底**仍是 Windows 自带 `Microsoft Huihui Desktop`（PowerShell `System.Speech`），但音质像 2010 年导航语音。 |
| **脆** | 手改 `versions.json` / `artifacts.json` 是**绕过内部 API**。ArcReel 升级换了 schema 就废。 |
| **不可混用** | 同一集的旁白**要么全云端要么全本地**（`tts_basis_digest` 的 settings 决定）。混着来会让 digest 对不上。 |

**结论**：适合"验证机制 / 应急 / 不差时间差钱"的场景。**日常交付仍走云端** —— 文本和 TTS 那点钱，
买的是"不用手写、不用管内部文件、升级不会坏"。
