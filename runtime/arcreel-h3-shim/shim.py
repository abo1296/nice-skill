"""ArcReel <-> WanGP MiniMax H3 桥接服务。

把 WanGP 的进程内 Python API（``shared/api.py``）暴露成 ArcReel「自定义调用端点」
所需的 HTTP 提交 + 轮询协议。

ArcReel 侧契约为两段式，视频与图像各一套：
    POST {base_url}/videos          -> {"id": "<task_id>"}
    GET  {base_url}/videos/{id}     -> {"status": "...", "video_url": "http://..."}
    POST {base_url}/images          -> {"id": "<task_id>"}
    GET  {base_url}/images/{id}     -> {"status": "...", "image_url": "http://..."}
    GET  {base_url}/files/{name}    -> 产物字节流（上面两个 URL 都指向这里）

图像走 H3 的 still-image 模式（``image_mode: 1``）：不生成音频、不涉及时长与帧数。

设计约束：
  * WanGP 同一时刻只允许一个 active job，所以这里必须串行化（单工作线程）。
  * WanGP 会话加载 21GB 权重需数分钟，所以懒加载 + 状态报 "loading"。
  * 生成文件名含中文与标点（来自 prompt），URL 不可靠，故落盘后复制成纯 ASCII 名。

启动：
    <WANGP_ROOT>\\env_venv\\Scripts\\python.exe shim.py
"""

from __future__ import annotations

import base64
import json
import msvcrt
import os
import queue
import re
import shutil
import sys
import tempfile
import threading
import time
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# --------------------------------------------------------------------------- #
# 配置
# --------------------------------------------------------------------------- #

WAN_GP_ROOT = Path(os.environ.get("SHIM_WAN_GP_ROOT", str(Path.home() / "WanGP")))
PORT = int(os.environ.get("SHIM_PORT", "8210"))
TOKEN = (os.environ.get("SHIM_TOKEN") or "").strip()
OUTPUT_DIR = Path(os.environ.get("SHIM_OUTPUT_DIR", str(WAN_GP_ROOT / "arcreel_out")))
PUBLIC_BASE = os.environ.get("SHIM_PUBLIC_BASE", "").rstrip("/")
# 任务记录落盘目录：每个 job 一个 JSON。重启后据此恢复（排队任务重新入队，
# 被中断的 running/loading 任务标记 failed），ArcReel 不会再对不存在的 job 轮询 404。
STATE_DIR = Path(os.environ.get("SHIM_STATE_DIR", str(Path(__file__).resolve().parent / "state")))
JOBS_DIR = STATE_DIR / "jobs"
LOCK_FILE = STATE_DIR / "shim.lock"
MAX_JOB_RECORDS = int(os.environ.get("SHIM_MAX_JOB_RECORDS", "500"))
MODEL_TYPE = os.environ.get("SHIM_MODEL_TYPE", "minimax_h3_fl2va_pruned")
NUM_STEPS = int(os.environ.get("SHIM_NUM_STEPS", "20"))
CONSOLE_OUTPUT = os.environ.get("SHIM_CONSOLE_OUTPUT", "0") == "1"
# 参考图上限。FL2VA 声明 one_image_ref_only（实际只吃 1 张）；Ref2VA 最多 9 张。
MAX_REFS = int(os.environ.get("SHIM_MAX_REFS", "5"))

# 图像模型：Qwen Image 2.1（7B）。与视频模型解耦，ArcReel 图像模型行的 model_id
# 必须写成这个 WanGP 认得的名字，shim 按它分派参数集。
IMAGE_MODEL = os.environ.get("SHIM_IMAGE_MODEL", "qwen_image_21_7B")

# 步数分两档 —— 判据是提示词里有没有「资产图」这个标记（ArcReel 的资产 sheet 模板
# 三种类型都会写「…的资产图。」，分镜图模板不会）。
#
# 为什么要分开：
#   * 分镜图的唯一用途是当**视频模型的首帧**，而视频模型只吃 480x864、成片再升到 1080x1920。
#     在 704x1280 上多跑的步数会被这一层降采样吃掉，属于纯浪费 → 20 步足够。
#   * 资产图会被反复引用、直接决定角色的「长相」，不该降质 → 保持 40 步。
QWEN_IMAGE_STEPS = int(os.environ.get("SHIM_QWEN_IMAGE_STEPS", "20"))
QWEN_IMAGE_ASSET_STEPS = int(os.environ.get("SHIM_QWEN_IMAGE_ASSET_STEPS", "40"))
ASSET_SHEET_MARK = os.environ.get("SHIM_ASSET_SHEET_MARK", "资产图")
QWEN_IMAGE_GUIDANCE = float(os.environ.get("SHIM_QWEN_IMAGE_GUIDANCE", "4.0"))
QWEN_IMAGE_CUSTOM = {"qwen21_kv_cache": "Disabled", "rgba": "Disabled"}
MAX_IMAGE_REFS = int(os.environ.get("SHIM_MAX_IMAGE_REFS", "10"))

# 图像分辨率：Qwen Image 官方的量级是约 1024 像素，故比视频那套大。
IMAGE_RESOLUTION_BY_ASPECT = {
    "9:16": "704x1280",
    "16:9": "1280x704",
    "1:1": "1024x1024",
}
DEFAULT_IMAGE_RESOLUTION = "1024x1024"

# 生成分辨率档位（H3 要求 32 对齐）。按项目画面比例挑，缺省竖屏 704x1280。
# 2026-10-16 提高：原 480x832 → 704x1280。
#   * 原值让 H3 输出 864x480，成片再放大约 2.2 倍到 1080p，画面明显发糊；
#   * 现在与分镜图同尺寸（分镜图就是 704x1280），成片基本 1:1，不再放大。
#   * 代价：像素面积 2.26 倍 → 更吃显存、出片更慢。若 OOM，退回 576x1024。
RESOLUTION_BY_ASPECT = {
    "9:16": "704x1280",
    "16:9": "1280x704",
    "1:1": "1024x1024",
}
DEFAULT_RESOLUTION = "704x1280"

# 草稿模式（v3.6.45）：显式覆盖分辨率；不设置时行为与原来完全一致。
#   SHIM_RESOLUTION=704x384 / SHIM_IMAGE_RESOLUTION=512x512 / SHIM_NUM_STEPS=10
# 用途：关键镜先出低清草稿选版，再恢复正常环境重出正片。
RESOLUTION_OVERRIDE = os.environ.get("SHIM_RESOLUTION", "").strip()
IMAGE_RESOLUTION_OVERRIDE = os.environ.get("SHIM_IMAGE_RESOLUTION", "").strip()

DATA_URI_RE = re.compile(r"^data:[^;,]+;base64,(.*)$", re.S)
NAME_SAFE_RE = re.compile(r"[^A-Za-z0-9._-]")
# WanGP 的 prompt 模板引擎把 {xxx} 当变量占位符，未定义即报错（shared/utils/prompt_parser.py）。
# ArcReel 的参考生视频脚本却用 {台词} 标记台词，两者直接冲突。这里剥掉花括号、保留文字。
# 代价：台词退化为普通叙述文字，模型不保证真把它念出来。
PROMPT_BRACE_RE = re.compile(r"[{}]")
# ArcReel 的“声音特征”声明行：本地 H3 不吃参考音频（max_reference_audio_count=0），
# 这些「名字：描述」行既帮不上音色，又会像字幕说话人标签一样诱导烧字，直接剥掉。
VOICE_DECL_RE = re.compile(r"^<[^>]+>的声音特征：.*(?:\n|$)", re.MULTILINE)
# ArcReel 的角色台词记号：<角色名>说 {台词}（见 prompt_render.py:353）
SPOKEN_MARK_RE = re.compile(r"<(?P<name>[^>]+)>说\s*\{(?P<text>[^}]*)\}")
# ArcReel storyboard（分镜图生视频）模式的台词块，与上面的记号形式不同：
#   Dialogue:
#   - Speaker: 老赵
#     Line: 都这光景了还看书。
STORYBOARD_DIALOGUE_BLOCK_RE = re.compile(
    r"^Dialogue:[ \t]*\n(?:[ \t]*-[ \t]*Speaker:.*\n[ \t]*Line:.*\n?)+", re.MULTILINE
)
STORYBOARD_DIALOGUE_LINE_RE = re.compile(
    r"-[ \t]*Speaker:[ \t]*(?P<name>[^\n]+)\n[ \t]*Line:[ \t]*(?P<text>[^\n]+)"
)

CONTENT_TYPES = {
    ".mp4": "video/mp4",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

# --------------------------------------------------------------------------- #
# 任务状态
# --------------------------------------------------------------------------- #

JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()
JOB_QUEUE: "queue.Queue[dict]" = queue.Queue()
_LOCK_HANDLE = None

_SESSION = None
_SESSION_LOCK = threading.Lock()


def log(msg: str) -> None:
    print(f"[shim] {msg}", flush=True)


def _persist_job_locked(job: dict) -> None:
    """把一条任务记录原子写到 state/jobs/<id>.json（调用方须持有 JOBS_LOCK）。"""
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    path = JOBS_DIR / (str(job["id"]) + ".json")
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(job, fh, ensure_ascii=False)
    os.replace(tmp, path)


def set_job(job_id: str, **fields) -> None:
    with JOBS_LOCK:
        job = JOBS.setdefault(job_id, {"id": job_id})
        job.update(fields)
        job["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        try:
            _persist_job_locked(job)
        except Exception as exc:  # noqa: BLE001  落盘失败不能打断生成
            print(f"[shim] 任务记录落盘失败 {job_id}: {exc}", file=sys.stderr, flush=True)


def get_job(job_id: str) -> dict | None:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        return dict(job) if job else None


def load_jobs() -> None:
    """启动时从 state/jobs 恢复。

    * queued：还没开始，原样重新入队（ArcReel 继续轮询即可拿到结果）；
    * loading/running：GPU 工作已随进程中断，标记 failed，让 ArcReel 立刻知道失败
      并重试，而不是对不存在的 job 轮询 404 直到超时。
    """
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    paths = sorted(JOBS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime)
    if len(paths) > MAX_JOB_RECORDS:
        for old in paths[:-MAX_JOB_RECORDS]:
            try:
                old.unlink()
            except OSError:
                pass
        paths = paths[-MAX_JOB_RECORDS:]

    requeued = interrupted = loaded = 0
    for path in paths:
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(f"[shim] 跳过错任务记录 {path.name}: {exc}", file=sys.stderr, flush=True)
            continue
        job_id = job.get("id")
        if not job_id:
            continue
        JOBS[job_id] = job
        loaded += 1
        status = job.get("status")
        if status == "queued":
            JOB_QUEUE.put({"id": job_id, "kind": job.get("kind", "video"),
                           "payload": job.get("payload") or {}})
            requeued += 1
        elif status in ("loading", "running"):
            set_job(job_id, status="failed",
                    error="shim 重启，任务被中断；请重新提交")
            interrupted += 1

    log(f"恢复任务记录 {loaded} 条（重新入队 {requeued}，标记中断 {interrupted}）")


def acquire_instance_lock() -> None:
    """单实例锁：防止两个 shim 抢 8210 / 重复消费同一批任务。"""
    global _LOCK_HANDLE
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    _LOCK_HANDLE = open(LOCK_FILE, "w")
    try:
        msvcrt.locking(_LOCK_HANDLE.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        print("错误：已有另一个 shim 在运行（state/shim.lock 被锁定）", file=sys.stderr)
        raise SystemExit(2)


# --------------------------------------------------------------------------- #
# WanGP 会话
# --------------------------------------------------------------------------- #


def get_session():
    """懒加载 WanGP 会话；首次调用会阻塞数分钟（加载权重）。"""
    global _SESSION
    with _SESSION_LOCK:
        if _SESSION is None:
            log(f"初始化 WanGP 会话 root={WAN_GP_ROOT} output_dir={OUTPUT_DIR}")
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            if str(WAN_GP_ROOT) not in sys.path:
                sys.path.insert(0, str(WAN_GP_ROOT))
            from shared.api import init  # noqa: PLC0415  (重依赖，延迟导入)

            _SESSION = init(
                root=WAN_GP_ROOT,
                output_dir=OUTPUT_DIR,
                console_output=CONSOLE_OUTPUT,
            )
            log("WanGP 会话就绪")
        return _SESSION


# --------------------------------------------------------------------------- #
# 参数映射
# --------------------------------------------------------------------------- #


def to_number(value, default=None):
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def sanitize_prompt(text: str) -> str:
    """把 ArcReel 的角色台词翻译成 H3 的说话形态，并清掉残余花括号。

    背景：ArcReel 把角色台词渲染为 ``<角色>说 {台词}``
    （``lib/script/reference_video/prompt_render.py:353``），而 WanGP 的 prompt 模板引擎把
    ``{xxx}`` 当变量占位符，直接送会整条失败。

    最简单的解法是剥掉花括号，但那会把台词降级成普通文字 —— 视频模型不再把它当台词念。
    这里改成翻译成 H3 的精确台词语法（``models/minimax_h3/prompt_enhancer.py`` 定义）::

        <角色> says (S1) <d>[Chinese] 台词</d>

    ``(S1)`` 是说话人 ID，``<d>[语言] ...</d>`` 里的才是被念出的内容。ID 按角色在本单元内的
    首次出现顺序分配，保证同单元内不同角色拿到不同 ID（跨单元的稳定性需要参考音频，
    那是另一回事）。
    """
    speaker_ids: dict[str, int] = {}

    def _to_spoken(match: re.Match[str]) -> str:
        # 本地 H3：`<d>`/`(Sx)` 会被当成字幕烧进画面（v3.6.79/80 实测）。
        # 改成纯散文「<角色>说：台词」——ArcReel 侧的台词元数据仍由原生 `{台词}` 记号派生，
        # 这里只负责把它翻译成本地模型不烧字的写法。
        name = match.group("name")
        speaker_ids.setdefault(name, len(speaker_ids) + 1)
        # 台词里的名字不要再带尖括号：`<小李>说：…` 在 H3 眼里像“字幕说话人标签”，
        # 会诱导它把整句做成画面字幕；实测同一 unit 用纯名字 `小李说：…` 是干净的。
        return f"{name}说：{match.group('text')}"

    def _to_spoken_storyboard(match: re.Match[str]) -> str:
        """storyboard 模式的 ``Dialogue:`` 块 —— 逐条 Speaker/Line 转 H3 台词语法。"""
        spoken = []
        for line in STORYBOARD_DIALOGUE_LINE_RE.finditer(match.group(0)):
            name = line.group("name").strip()
            speaker_ids.setdefault(name, len(speaker_ids) + 1)
            spoken.append(f"{name}说：{line.group('text').strip()}")
        return "\n".join(spoken)

    text = STORYBOARD_DIALOGUE_BLOCK_RE.sub(_to_spoken_storyboard, text or "")
    text = SPOKEN_MARK_RE.sub(_to_spoken, text)
    text = VOICE_DECL_RE.sub("", text)
    return PROMPT_BRACE_RE.sub("", text)


def resolution_for(aspect_ratio: str | None) -> str:
    if RESOLUTION_OVERRIDE:
        return RESOLUTION_OVERRIDE
    key = (aspect_ratio or "").strip()
    return RESOLUTION_BY_ASPECT.get(key, DEFAULT_RESOLUTION)


def duration_to_length(payload: dict) -> str | None:
    """把 ArcReel 的 duration 转成 WanGP 认的秒数字符串（走 5+17k 就近取整）。"""
    seconds = to_number(payload.get("duration_seconds"))
    if seconds is None:
        seconds = to_number(payload.get("duration"))
    if seconds is None or seconds <= 0:
        return None
    return f"{seconds:g}s"


def materialize_first_frame(data_uri: str | None, job_id: str) -> str | None:
    """把 data_uri 首帧落成临时文件，返回路径。"""
    if not data_uri or not isinstance(data_uri, str):
        return None
    match = DATA_URI_RE.match(data_uri.strip())
    if not match:
        return None
    raw = base64.b64decode(match.group(1))
    tmp_dir = Path(tempfile.gettempdir()) / "arcreel-h3-shim"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    path = tmp_dir / f"{job_id}_start.png"
    path.write_bytes(raw)
    return str(path)


REF_MAP_RE = re.compile(r"<([^>]+)>@图片(\d+)")
SUBJ_SPEECH_RE = re.compile(r"<Subject (\d+)>说\s*\{([^}]*)\}")
SHOT_MARK_RE = re.compile(r"【镜头\s*(\d+)(?:\s*[|｜]\s*([0-9.]+))?】")
CAST_RE = re.compile(r"^\s*CAST\s*:\s*(.+)$", re.MULTILINE)

# 参考图是角色多视图设定图：不写这条，模型会把同一角色复制成背景里的第二个人。
# 2026-10-25 加首帧条款：E1U13 第一帧整块是 2x2 场景参考图（audit grid=5）。
# 原尾句「视频第一帧就是实拍画面」在 _split_body 里被裁掉，没进 prompt，所以补回英文版。
IDENTITY_GUARD = ("Use the reference images only for identity, wardrobe, and scene style. "
                  "Start directly on live-action footage: the first frame must never be the "
                  "reference sheet, a collage, a grid, a contact sheet, or a multi-panel layout. "
                  "Never render the reference sheet, multi-view layout, or asset sheet itself. "
                  "Only the defined subjects appear, each exactly once; do not duplicate any "
                  "person and do not add extra people or extras. "
                  "Do not render any legible on-screen text, captions, logos, or watermarks.")


def render_official_ref(text: str) -> str:
    """把 ArcReel 参考生视频 prompt 改写成 H3 官方六段式（Ref2VA）。

    H3 用 `<d>[语言] …</d>` 标记“这是说的、不是画面文字”。4 秒实测：
    官方六段式 + `<d>` → 原生说话声完整、画面零字幕。
    """
    text = text or ""
    mapping = []
    for name, idx in REF_MAP_RE.findall(text):
        if name not in [m[0] for m in mapping]:
            mapping.append((name, int(idx)))
    if not mapping:
        return sanitize_prompt(text)

    subject_of = {name: i + 1 for i, (name, _idx) in enumerate(mapping)}

    # 去掉映射行、声音特征行、Style/Avoid、以及“只参考图片…”元指令
    body = REF_MAP_RE.sub("", text)
    body = VOICE_DECL_RE.sub("", body)
    body = re.split(r"\n\s*Style\s*:", body)[0]
    body = re.sub(r"只参考图片[^\n]*", "", body)

    # 名字 → <Subject N>；先长名，避免“老陈/小陈”互相截断
    for name in sorted(subject_of, key=len, reverse=True):
        body = body.replace("<%s>" % name, "<Subject %d>" % subject_of[name])
        body = body.replace(name, "<Subject %d>" % subject_of[name])

    # 可选 CAST 行：CAST: <老陈>=(S1), <房东>=(S2)
    # 让 speaker ID 跨镜头稳定，而不是按“谁先说话”临时分配。
    # 必须在压平换行之前提取，否则 MULTILINE 的 .+$ 会把整段正文吞掉。
    cast_match = CAST_RE.search(body)
    cast_text = cast_match.group(1) if cast_match else ""
    if cast_match:
        body = CAST_RE.sub("", body)
    body = re.sub(r"\s+", " ", body).strip(" 、，。\n")

    speaker_ids: dict[int, int] = {}
    for m in re.finditer(r"<Subject (\d+)>\s*=\s*\(S(\d+)\)", cast_text):
        speaker_ids[int(m.group(1))] = int(m.group(2))

    def _sid_for(subj: int) -> int:
        if subj not in speaker_ids:
            speaker_ids[subj] = max(speaker_ids.values(), default=0) + 1
        return speaker_ids[subj]

    # 中文画面散文**不能进 detailed_description**：H3 会把中文正文逐句念出来
    # （实测把“深夜”“这段镜头对着脸”“不说话嘴唇闭合”都念成了台词）。
    # 只保留：①英文画面提示（不会被配音）②台词 `<d>[Chinese] …</d>`。
    def _speech_of(segment: str) -> list[str]:
        out = []
        for match in SUBJ_SPEECH_RE.finditer(segment):
            subj = int(match.group(1))
            sid = _sid_for(subj)
            out.append("<Subject %d> (S%d) says <d>[Chinese] %s</d>"
                       % (subj, sid, match.group(2)))
        return out

    def _english_only(segment: str) -> str:
        # 去掉台词花括号与中文散文，保留英文提示与 <Subject N> 引用
        seg = re.sub(r"<Subject \d+>\s*说", " ", segment)
        seg = re.sub(r"\{[^}]*\}", " ", seg)
        seg = re.sub(r"[\u4e00-\u9fff]+", " ", seg)
        seg = re.sub(r"\s+", " ", seg).strip(" 、，。.,;；:：")
        return seg

    markers = list(SHOT_MARK_RE.finditer(body))
    if markers:
        # 多镜容器：脚本用【镜头1】【镜头2】…分段，这里转成 [Shot N]。
        # 标记之前只有“场景名 + 时间”，是元信息，不能再当成 [Shot 1]；
        # 否则会出现一个空的 [Shot 1] + 真正的 [Shot 1] 两条，模型会多切一刀。
        pieces = []
        for i, m in enumerate(markers):
            end = markers[i + 1].start() if i + 1 < len(markers) else len(body)
            dur = float(m.group(2)) if m.group(2) else 0.0
            pieces.append((int(m.group(1)), dur, body[m.end():end]))
        shot_lines = []
        elapsed = 0.0
        for num, dur, seg in pieces:
            bits = []
            en = _english_only(seg)
            # 跨镜台词：官方要求 `<scenetrans>` 出现在两个连接点上，且要挨着台词。
            # 脚本里写在镜尾 → 移到该镜台词之后；写在镜首 → 留在台词之前。
            head_trans = en.strip().startswith("<scenetrans>")
            tail_trans = en.strip().endswith("<scenetrans>")
            en_clean = en.replace("<scenetrans>", " ").strip()
            if head_trans:
                bits.append("<scenetrans>")
            if en_clean:
                # _english_only 会削掉句尾标点，补回来，否则台词会和画面描述黏成一句
                if not en_clean.endswith((".", "!", "?")):
                    en_clean += "."
                bits.append(en_clean)
            bits.extend(_speech_of(seg))
            if tail_trans:
                bits.append("<scenetrans>")
            if bits:
                if elapsed <= 0:
                    label = "[Shot %d]" % num
                else:
                    label = "[Shot %d] At %02d:%06.3f," % (
                        num, int(elapsed // 60), elapsed % 60)
                shot_lines.append("%s %s" % (label, " ".join(bits)))
            elapsed += dur
        shot_count = max(num for num, _dur, _seg in pieces)
        body = "\n".join(shot_lines) + "\n" + IDENTITY_GUARD
    else:
        # 单镜：兼容旧脚本
        body = ("A single continuous live-action shot matching the reference images. "
                + " ".join(_speech_of(body))
                + " The action follows the dialogue naturally; the camera favors the speaking "
                  "subject's face, and non-speaking characters stay silent with lips closed. "
                  "Any printed paper or screen content stays out of focus and unreadable. "
                + IDENTITY_GUARD)
        shot_count = 1

    defs = []
    for i, (_name, pic) in enumerate(mapping, 1):
        if i == 1:
            defs.append("<Subject %d> is the environment in <Picture %d>, preserving its architecture, "
                        "materials, grounding, and lighting. It is a reference, not the output frame."
                        % (i, pic))
        else:
            # 2026-10-27：不能一律写 person —— 道具/场景作为第 2 张参考时，模型会
            # 把「空白标签的塑料桶」画成一个人举着纸（wall-door E1U21 实测）。
            defs.append("<Subject %d> is the subject in <Picture %d>; preserve its exact appearance. "
                        "If it is a person: identity, facial features, hair, age, body proportions, "
                        "clothing and footwear. If it is an object: shape, color, material, surface "
                        "details and wear." % (i, pic))
    for subj, sid in sorted(speaker_ids.items()):
        defs.append("<Subject %d> speaks as (S%d); keep this speaker ID stable across all shots."
                    % (subj, sid))
    shot_range = ("[Shot 1]" if shot_count <= 1
                  else "[Shot 1]-[Shot %d]" % shot_count)
    retention = "\n".join(
        "<Subject %d> (appears in %s): fully_preserved - identity, clothing, and visible details "
        "remain consistent and unchanged." % (i, shot_range)
        for i in range(1, len(mapping) + 1))
    if shot_count <= 1:
        summary = ("A single continuous live-action shot matching the reference images; "
                   "the subjects speak in turn with natural reactions.")
    else:
        summary = ("A live-action sequence of %d hard-cut shots matching the reference images; "
                   "the subjects speak in turn, and the camera changes shot size at each cut."
                   % shot_count)

    return (
        "subject_definitions:\n" + "\n".join(defs) + "\n"
        "summary:\n[reference generation] " + summary + "\n"
        "retention_analysis:\n" + retention + "\n"
        "detailed_description:\n" + body + "\n"
        "overall_soundscape: Natural ambience matching the scene; the spoken dialogue is clear; "
        "subtle clothing and movement sounds.\n"
        "non_diegetic_music: N/A\n"
    )


#: FL2VA 官方格式里，中文画面散文会被逐句念出来（同 Ref2VA）。
#: 动作必须使用英文；没有英文动作时退化为通用句，动作信息交给首帧。
_FL2VA_GENERIC_ACTION = (
    "The subject continues the action established in the first frame with "
    "restrained, natural motion."
)

_FL2VA_CAMERA = {
    "static": "The camera holds steady.",
    "fixed": "The camera holds steady.",
    "push in": "The camera pushes in slowly.",
    "push-in": "The camera pushes in slowly.",
    "pull out": "The camera pulls back slowly.",
    "pull-out": "The camera pulls back slowly.",
    "pan left": "The camera pans left slowly.",
    "pan right": "The camera pans right slowly.",
    "tilt up": "The camera tilts up slowly.",
    "tilt down": "The camera tilts down slowly.",
}

#: 环境声也走英文：H3 只把 <d>[Language]</d> 当台词，其它中文正文会被念。
_FL2VA_SOUNDSCAPE = {
    "厂区风声、远处金属碰撞声": "Distant factory wind and the occasional clatter of metal.",
    "电风扇低鸣、纸页翻动声": "A low electric-fan hum and the rustle of paper.",
    "走廊人声、印章落在纸上的闷响": "Muffled corridor voices and the thud of a stamp on paper.",
    "脚步回响、玻璃门合上的轻响": "Echoing footsteps and the soft click of a glass door.",
    "百叶窗外的车声、计算器按键声": "Traffic beyond the blinds and calculator key clicks.",
    "购物车轮子声、门口人流声": "Shopping-cart wheels and the murmur of a crowd at the entrance.",
    "扫码提示音、购物袋摩擦声": "Checkout scanner beeps and rustling shopping bags.",
    "夜市人声、灯串电流声、衣架碰撞声": "A night-market crowd, the buzz of string lights, and hangers clinking.",
}


def render_official_fl2va(text: str) -> str:
    """把 ArcReel storyboard 视频 prompt 改写成 H3 官方 FL2VA 三段式。

    官方契约（WanGP ``models/minimax_h3/prompt_enhancer.py``）::

        integrated_multimodal_description: [Shot 1] … 英文画面 …
        overall_soundscape: …
        non_diegetic_music: N/A

    画面动作必须是英文：H3 会把中文正文逐句念出来。台词只放在
    ``<d>[Chinese] …</d>`` 里，且带稳定的 speaker ID ``(Sx)``。
    """
    action_m = re.search(r"^Action:[ \t]*(.+?)(?=^Camera_Motion:|\Z)",
                         text, re.S | re.M)
    camera_m = re.search(r"^Camera_Motion:[ \t]*(.+)$", text, re.M)
    audio_m = re.search(r"^Ambiance_Audio:[ \t]*(.+)$", text, re.M)
    if not action_m or not camera_m:
        return sanitize_prompt(text)

    action = action_m.group(1).strip().strip("'\" ")
    action = re.sub(r"^\s*Avoid:.*$", "", action, flags=re.M)
    action = re.sub(r"\s+", " ", action).strip(" ，,。'\"")
    if not action or re.search(r"[\u4e00-\u9fff]", action):
        action_en = _FL2VA_GENERIC_ACTION
    else:
        action_en = action

    camera = camera_m.group(1).strip()
    camera_en = _FL2VA_CAMERA.get(camera.lower())
    if not camera_en and not re.search(r"[\u4e00-\u9fff]", camera):
        camera_en = "The camera moves naturally."

    audio = audio_m.group(1).strip() if audio_m else ""
    soundscape = _FL2VA_SOUNDSCAPE.get(audio, "Natural live-action ambience.")

    spoken = []
    speaker_ids: dict[str, int] = {}
    for line in STORYBOARD_DIALOGUE_LINE_RE.finditer(text):
        name = line.group("name").strip()
        sid = speaker_ids.setdefault(name, len(speaker_ids) + 1)
        spoken.append("%s says (S%d) <d>[Chinese] %s</d>"
                      % (name, sid, line.group("text").strip()))

    description = ("[Shot 1] Continue directly from <Picture 1>, preserving the "
                   "subject's identity, clothing, composition, framing and lighting. "
                   + action_en)
    if camera_en:
        description += " " + camera_en
    if spoken:
        description += " " + " ".join(spoken)
    else:
        description += " The subject stays silent, lips closed."

    return (
        "For the target video, at 0.00 seconds into the target video, "
        "<Picture 1> (from [Shot 1]) is fully referenced.\n"
        "integrated_multimodal_description: " + description + "\n"
        "overall_soundscape: " + soundscape + "\n"
        "non_diegetic_music: N/A\n"
    )


def build_settings(payload: dict, job_id: str) -> dict:
    model_type = payload.get("model_type") or MODEL_TYPE
    raw_prompt = payload.get("prompt") or ""
    if "ref2va" in model_type.lower():
        prompt = render_official_ref(raw_prompt)
    elif "fl2va" in model_type.lower():
        prompt = render_official_fl2va(raw_prompt)
    else:
        prompt = sanitize_prompt(raw_prompt)
    settings: dict = {
        "model_type": model_type,
        "prompt": prompt,
        "resolution": resolution_for(payload.get("aspect_ratio")),
        "num_inference_steps": NUM_STEPS,
    }

    duration = duration_to_length(payload)
    if duration:
        settings["video_length"] = duration

    seed = to_number(payload.get("seed"), -1)
    settings["seed"] = int(seed)

    first_frame = materialize_first_frame(payload.get("image_start"), job_id)
    if first_frame:
        settings["image_start"] = first_frame

    # 尾帧：H3 FL2VA 是 First-Last 2 Video+Audio，`image_start` / `image_end` 一起约束
    # 这一镜的起止，中间由模型插值 —— 这才是**镜头之间真正咬合**的手段，比在提示词里
    # 写一句「与上一镜保持一致」强得多（那段文字模型未必听）。
    # ⚠️ 要真正下发，ArcReel 侧须同时满足两条：endpoint 定义声明 ``inputs.last_frame``
    # 且 ``capabilities.last_frame=true``；否则执行层**静默丢弃**尾帧
    # （见 ArcReel ``lib/custom_provider/capabilities.py`` 的 last_frame 过滤）。
    end_frame = materialize_first_frame(payload.get("image_end"), f"{job_id}_end")
    if end_frame:
        settings["image_end"] = end_frame

    # 参考图：ArcReel 的 reference_images 是列表，落到 WanGP 的 image_refs。
    # 必须显式写 video_prompt_type="I"（Use Reference Images）：WanGP 的自动推断取
    # 「第一个含 I 的选项」，在 Ref2VA 上会选中 "KI"——那会让第一张参考图决定输出尺寸，
    # 而 ArcReel 传的首图常是竖版三视图，会把画幅带偏。FL2VA 声明 one_image_ref_only，
    # 故按其上限截断。
    refs = payload.get("reference_images")
    if isinstance(refs, str):
        refs = [refs]
    if isinstance(refs, list):
        paths = []
        for index, ref in enumerate(refs[:MAX_REFS]):
            path = materialize_first_frame(ref, f"{job_id}_ref{index}")
            if path:
                paths.append(path)
        if paths:
            settings["image_refs"] = paths
            settings["video_prompt_type"] = "I"

    return settings


def image_resolution_for(aspect_ratio: str | None) -> str:
    if IMAGE_RESOLUTION_OVERRIDE:
        return IMAGE_RESOLUTION_OVERRIDE
    key = (aspect_ratio or "").strip()
    return IMAGE_RESOLUTION_BY_ASPECT.get(key, DEFAULT_IMAGE_RESOLUTION)


def materialize_refs(refs: list, job_id: str, limit: int) -> list[str]:
    paths = []
    for index, ref in enumerate(refs[:limit]):
        path = materialize_first_frame(ref, f"{job_id}_ref{index}")
        if path:
            paths.append(path)
    return paths


IMAGE_GUARD = os.environ.get("SHIM_IMAGE_GUARD", "1") != "0"
_REF_INDEX_RE = re.compile(r"图\s*\d+")
_SINGLE_FRAME_MARK = "一张完整照片"
_SINGLE_FRAME_RULE = (
    "画面是一张完整照片，纵向构图从上到下填满画布，四周不留黑边；"
    "参考图只用于人物与场景的外观，不要出现在画面里，不要排成多格。"
)


def guard_single_frame_prompt(text: str) -> str:
    """把 ArcReel 的「图1/图2」参考图编号改成普通词，并追加单画面约束。

    背景（2026-10-28 实测）：ArcReel 在 image_prompt 里用 ``图1、图2为角色参考图``
    标记参考图槽位。Qwen Image 2.1 会把「图1、图2」理解成两个画面，输出上下两格，
    或把画面画成方形、上下留黑边（704×688 贴在 704×1280 画布里），视频继承首帧后
    整片出现硬黑边。替换编号并明确「一张完整照片」后，实测恢复为满幅竖构图。
    """
    if not IMAGE_GUARD or not text:
        return text
    text = _REF_INDEX_RE.sub("参考图", text)
    if _SINGLE_FRAME_MARK not in text:
        text = text.rstrip() + "。" + _SINGLE_FRAME_RULE
    return text


def build_image_settings(payload: dict, job_id: str) -> dict:
    """图像生成，按模型分派参数集。

    ``model_type`` 透传自 ArcReel 图像模型行的 model_id，须写成 WanGP 认得的模型名。

    * ``qwen_image_*``：Qwen Image 2.1，guidance 4，参考图经 ``image_refs``（最多 10 张）。
      步数分档：资产图（提示词含「资产图」）40 步，其余（分镜图）20 步。理由见 ``QWEN_IMAGE_STEPS`` 注释。
    * 其它（H3 FL2VA）：still-image 模式，参考图经 ``image_guide``（只吃 1 张）。
    """
    model = (payload.get("model_type") or IMAGE_MODEL).strip()
    prompt = sanitize_prompt(payload.get("prompt"))
    if model.startswith("qwen_image"):
        prompt = guard_single_frame_prompt(prompt)
    settings: dict = {
        "model_type": model,
        "prompt": prompt,
        "resolution": image_resolution_for(payload.get("aspect_ratio")),
        "seed": int(to_number(payload.get("seed"), -1)),
        "image_mode": 1,
    }

    refs = payload.get("reference_images")
    if isinstance(refs, str):
        refs = [refs]
    refs = refs if isinstance(refs, list) else []

    if model.startswith("qwen_image"):
        is_asset_sheet = ASSET_SHEET_MARK in settings["prompt"]
        settings["num_inference_steps"] = QWEN_IMAGE_ASSET_STEPS if is_asset_sheet else QWEN_IMAGE_STEPS
        log(f"图像步数 {settings['num_inference_steps']}（{'资产图' if is_asset_sheet else '分镜图/其它'}）")
        settings["guidance_scale"] = QWEN_IMAGE_GUIDANCE
        settings["custom_settings"] = dict(QWEN_IMAGE_CUSTOM)
        paths = materialize_refs(refs, job_id, MAX_IMAGE_REFS)
        if paths:
            settings["image_refs"] = paths
    else:
        settings["num_inference_steps"] = NUM_STEPS
        paths = materialize_refs(refs, job_id, 1)
        if paths:
            settings["image_guide"] = paths[0]
            settings["video_prompt_type"] = "V"

    return settings


# --------------------------------------------------------------------------- #
# 工作线程
# --------------------------------------------------------------------------- #


def run_job(job: dict) -> None:
    job_id = job["id"]
    kind = job.get("kind", "video")
    set_job(job_id, status="loading")

    session = get_session()
    settings = build_image_settings(job["payload"], job_id) if kind == "image" else build_settings(job["payload"], job_id)

    hidden = {"image_start", "image_guide"}
    log(f"任务 {job_id} ({kind}) 开始生成 settings={ {k: v for k, v in settings.items() if k not in hidden} }")

    set_job(job_id, status="running")
    wgp_job = session.submit_task(settings)
    result = wgp_job.result()

    if not result.success or not result.generated_files:
        errors = "; ".join(getattr(e, "message", str(e)) for e in (result.errors or []))
        raise RuntimeError(errors or "WanGP 未返回任何产物")

    # 多窗口时取最后一个（最终成片）；图像模式只有一个
    src = Path(result.generated_files[-1])
    if not src.is_file():
        raise RuntimeError(f"产物路径不存在: {src}")

    safe_name = f"arcreel_{job_id}{src.suffix.lower() or '.bin'}"
    dst = OUTPUT_DIR / safe_name
    shutil.copy2(src, dst)

    set_job(job_id, status="succeeded", file=safe_name, source_file=str(src))
    log(f"任务 {job_id} 完成 -> {dst}（{dst.stat().st_size} 字节）")


def worker_loop() -> None:
    while True:
        job = JOB_QUEUE.get()
        if job is None:
            return
        try:
            run_job(job)
        except Exception as exc:  # noqa: BLE001  (工作线程必须兜住一切)
            detail = f"{type(exc).__name__}: {exc}"
            set_job(job["id"], status="failed", error=detail)
            log(f"任务 {job['id']} 失败: {detail}")
            traceback.print_exc()


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #


class Handler(BaseHTTPRequestHandler):
    server_version = "arcreel-h3-shim/1.0"
    protocol_version = "HTTP/1.1"

    # -- 工具 ---------------------------------------------------------------

    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        return header == f"Bearer {TOKEN}"

    def _require_auth(self) -> bool:
        if self._authorized():
            return True
        self._send_json(401, {"error": "unauthorized"})
        return False

    def _base_url(self) -> str:
        if PUBLIC_BASE:
            return PUBLIC_BASE
        host = self.headers.get("Host") or f"127.0.0.1:{PORT}"
        return f"http://{host}"

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"请求体不是合法 JSON: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ValueError("请求体必须是 JSON 对象")
        return parsed

    def log_message(self, fmt: str, *args) -> None:
        log(f"{self.address_string()} {fmt % args}")

    # -- 路由 ---------------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]

        if path == "/health":
            self._send_json(200, {"status": "ok", "model_type": MODEL_TYPE})
            return

        if not self._require_auth():
            return

        for prefix, url_field in (("/videos/", "video_url"), ("/images/", "image_url")):
            if path.startswith(prefix):
                job = get_job(path[len(prefix):])
                if job is None:
                    self._send_json(404, {"error": "job not found"})
                    return
                body = {"status": job.get("status", "queued")}
                if job.get("status") == "succeeded" and job.get("file"):
                    body[url_field] = f"{self._base_url()}/files/{job['file']}"
                if job.get("error"):
                    body["error"] = job["error"]
                self._send_json(200, body)
                return

        if path.startswith("/files/"):
            self._serve_file(path[len("/files/"):])
            return

        self._send_json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]

        if not self._require_auth():
            return

        kind = {"videos": "video", "images": "image"}.get(path.lstrip("/"))
        if kind:
            try:
                payload = self._read_json_body()
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return

            if not (payload.get("prompt") or "").strip():
                self._send_json(400, {"error": "prompt 不能为空"})
                return

            job_id = uuid.uuid4().hex
            set_job(job_id, id=job_id, kind=kind, status="queued", payload=payload)
            JOB_QUEUE.put({"id": job_id, "kind": kind, "payload": payload})
            log(f"任务 {job_id} ({kind}) 入队（队列深度 {JOB_QUEUE.qsize()}）")
            self._send_json(200, {"id": job_id})
            return

        self._send_json(404, {"error": "not found"})

    # -- 文件服务 -----------------------------------------------------------

    def _serve_file(self, name: str) -> None:
        safe = NAME_SAFE_RE.sub("", name)
        path = OUTPUT_DIR / safe
        try:
            path.resolve().relative_to(OUTPUT_DIR.resolve())
        except ValueError:
            self._send_json(403, {"error": "forbidden"})
            return
        if not path.is_file():
            self._send_json(404, {"error": "file not found"})
            return

        size = path.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream"))
        self.send_header("Content-Length", str(size))
        self.end_headers()
        with path.open("rb") as fh:
            shutil.copyfileobj(fh, self.wfile, length=1 << 20)


def main() -> int:
    if not TOKEN:
        print("错误：必须设置环境变量 SHIM_TOKEN（与 ArcReel 供应商的 api_key 一致）", file=sys.stderr)
        return 2

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    acquire_instance_lock()
    load_jobs()

    threading.Thread(target=worker_loop, daemon=True, name="wgp-worker").start()

    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    log(f"监听 0.0.0.0:{PORT}  模型={MODEL_TYPE}  输出目录={OUTPUT_DIR}")
    log(f"健康检查 http://127.0.0.1:{PORT}/health")
    if RESOLUTION_OVERRIDE or IMAGE_RESOLUTION_OVERRIDE or os.environ.get("SHIM_NUM_STEPS"):
        log(f"草稿覆盖：video={RESOLUTION_OVERRIDE or '默认'} "
            f"image={IMAGE_RESOLUTION_OVERRIDE or '默认'} steps={NUM_STEPS}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log("收到中断，退出")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
