#!/usr/bin/env python
"""把视频/音频里的「人声」与「环境声/伴奏」分开（v3.6.70）。

为什么要有：
  H3 会把 `action` 里的台词/动作描述过度诠释成原生人声，混进视频自带的 AAC。
  不能简单静音原声（环境声也是成片要的），正确做法是**去人声、留环境声**。

依赖：
  - `audio-separator`（python-audio-separator）；本机在
    `<WANGP_ROOT>\\env_venv\\Scripts\\python.exe`，脚本会自动切过去。
  - 首次运行会下载模型到 `AUDIO_SEPARATOR_MODEL_DIR` 或
    `%LOCALAPPDATA%\\nice-skill\\audio-separator-models`（Roformer 约几百 MB）。

用法：
  # 处理一条视频，产出 vocals.wav + no_vocals.wav
  python scripts/separate_vocals.py --video E1S01.mp4

  # 直接替换视频音轨，产出去人声版
  python scripts/separate_vocals.py --video E1S01.mp4 --remux

  # 只处理音频
  python scripts/separate_vocals.py --audio source.wav --out-dir build/sep

  # 换模型
  python scripts/separate_vocals.py --video in.mp4 --model UVR-MDX-NET-Voc_FT.onnx
"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys

KNOWN_PYTHONS = [
    p for p in (
        os.environ.get("WANGP_PYTHON"),
        os.path.join(os.environ["WANGP_ROOT"], "env_venv", "Scripts", "python.exe")
        if os.environ.get("WANGP_ROOT") else None,
    ) if p
]
DEFAULT_MODEL = "model_bs_roformer_ep_317_sdr_12.9755.ckpt"


def log(msg):
    print(msg, flush=True)


def default_model_dir():
    env = os.environ.get("AUDIO_SEPARATOR_MODEL_DIR")
    if env:
        return env
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.cache")
    return os.path.join(base, "nice-skill", "audio-separator-models")


def ensure_runtime():
    """当前解释器没有 audio_separator 时，自动切到已知虚拟环境。"""
    try:
        import audio_separator  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        pass
    me = os.path.abspath(sys.executable)
    for py in KNOWN_PYTHONS:
        if os.path.isfile(py) and os.path.abspath(py) != me:
            log("↪ 当前 Python 没有 audio-separator，切换到：%s" % py)
            return subprocess.call([py, os.path.abspath(__file__)] + sys.argv[1:])
    log("❌ 找不到 audio-separator。请用装了它的 Python 运行，例如：")
    log("   <WANGP_ROOT>\\env_venv\\Scripts\\python.exe scripts/separate_vocals.py ...")
    log("   或先 pip install audio-separator")
    return 1


def run(cmd):
    log("$ " + " ".join(cmd))
    return subprocess.call(cmd)


def extract_audio(video, out_wav):
    return run(["ffmpeg", "-y", "-i", video, "-vn", "-ac", "2", "-ar", "44100",
                "-c:a", "pcm_s16le", out_wav])


def remux(video, instrumental, out_mp4):
    return run(["ffmpeg", "-y", "-i", video, "-i", instrumental,
                "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k", out_mp4])


def probe_channels(path):
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "a:0",
             "-show_entries", "stream=channels", "-of", "default=nw=1:nk=1", path],
            text=True, encoding="utf-8", errors="replace").strip()
        return int(out.splitlines()[0])
    except Exception:  # noqa: BLE001
        return 0


def fallback_track(wav, out_dir, mode):
    """分离不可用时的降级：center=中置抵消（只对立体声有效），mute=静音。"""
    out = os.path.join(out_dir, "no_vocals_fallback.wav")
    if mode == "center":
        channels = probe_channels(wav)
        if channels and channels < 2:
            log("❌ 音轨是单声道（%d ch），center 抵消会把声音一起消掉；"
                "请改用 --fallback mute，或装上 audio-separator 做真分离。" % channels)
            return None
        log("⚠️ 降级 center：用中置声道抵消压掉居中人声")
        filt = "pan=stereo|c0=0.5*c0-0.5*c1|c1=0.5*c1-0.5*c0"
        if run(["ffmpeg", "-y", "-i", wav, "-af", filt, out]) != 0:
            return None
        return out
    if mode == "mute":
        log("⚠️ 降级 mute：整条音轨静音（会连环境声一起丢）")
        dur = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", wav], text=True).strip()
        if run(["ffmpeg", "-y", "-f", "lavfi", "-i",
                "anullsrc=r=44100:cl=stereo", "-t", dur, out]) != 0:
            return None
        return out
    return None


def main():
    ap = argparse.ArgumentParser(description="人声/环境声分离（去人声留环境）")
    ap.add_argument("--video", help="输入视频（自动抽音轨）")
    ap.add_argument("--audio", help="输入音频（与 --video 二选一）")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--model-dir", default=None)
    ap.add_argument("--remux", action="store_true",
                    help="用去人声轨替换原视频音轨，输出 *_novocal.mp4")
    ap.add_argument("--discard-vocals", action="store_true",
                    help="删掉分离出的 vocals.wav（默认保留，便于核对）")
    ap.add_argument("--fallback", choices=("none", "center", "mute"), default="none",
                    help="分离失败/无网络时的降级：center=中置抵消，mute=静音")
    args = ap.parse_args()

    if bool(args.video) == bool(args.audio):
        ap.error("--video / --audio 必须且只能给一个")
    src = os.path.abspath(args.video or args.audio)
    if not os.path.isfile(src):
        log("❌ 文件不存在：%s" % src)
        return 1

    rc = ensure_runtime()
    if rc is not True:
        return rc

    out_dir = os.path.abspath(args.out_dir or os.path.join(
        os.path.dirname(src), "vocals_split"))
    os.makedirs(out_dir, exist_ok=True)

    wav = src
    if args.video:
        wav = os.path.join(out_dir, "source_audio.wav")
        if extract_audio(src, wav) != 0:
            log("❌ 抽音轨失败")
            return 1

    model_dir = os.path.abspath(args.model_dir or default_model_dir())
    os.makedirs(model_dir, exist_ok=True)
    log("模型目录：%s" % model_dir)
    log("模型：%s（首次运行会下载）" % args.model)

    outputs = []
    try:
        from audio_separator.separator import Separator
        sep = Separator(output_dir=out_dir, model_file_dir=model_dir,
                        output_format="WAV")
        sep.load_model(model_filename=args.model)
        model_path = os.path.join(model_dir, args.model)
        if os.path.isfile(model_path):
            h = hashlib.sha256()
            with open(model_path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            digest = h.hexdigest()
            sidecar = model_path + ".sha256"
            expected = (os.environ.get("AUDIO_SEPARATOR_MODEL_SHA256") or "").strip().lower()
            if not expected and os.path.isfile(sidecar):
                with open(sidecar, "r", encoding="utf-8") as fh:
                    expected = fh.read().strip().lower()
            if expected and digest != expected:
                log("❌ 分离模型 sha256 不匹配（拒绝加载）：%s" % model_path)
                return 1
            if not expected:
                with open(sidecar, "w", encoding="utf-8") as fh:
                    fh.write(digest + "\n")
        outputs = sep.separate(wav)
    except Exception as exc:  # noqa: BLE001
        log("⚠️ 分离失败：%s" % exc)
        if args.fallback == "none":
            log("   可加 --fallback center 或 --fallback mute 降级。")
            return 1
        instrumental = fallback_track(wav, out_dir, args.fallback)
        if not instrumental:
            return 1
        vocals = None

    if outputs:
        vocals = instrumental = None
        for p in outputs:
            # audio-separator 可能返回相对路径；统一落到 out_dir，避免后续 remux 找不到
            if not os.path.isabs(p):
                p = os.path.join(out_dir, p)
            low = os.path.basename(p).lower()
            if "instrumental" in low or "no_vocals" in low:
                instrumental = p
            elif "vocal" in low:
                vocals = p
    else:
        vocals = None  # 降级路径已在 except 里给出 instrumental

    if not instrumental:
        log("❌ 没找到 instrumental 输出；模型可能只有 vocals 单轨。")
        log("   输出：%s" % outputs)
        return 1
    if vocals:
        log("人声：%s" % vocals)
    log("环境声/伴奏：%s" % instrumental)

    if args.discard_vocals and vocals:
        try:
            os.remove(vocals)
            log("已删除人声轨")
        except OSError:
            pass

    if args.remux:
        if not args.video:
            log("❌ --remux 需要 --video")
            return 1
        out_mp4 = os.path.splitext(src)[0] + "_novocal.mp4"
        if remux(src, instrumental, out_mp4) != 0:
            log("❌ 替换音轨失败")
            return 1
        log("去人声视频：%s" % out_mp4)

    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
