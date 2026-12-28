# -*- coding: utf-8 -*-
"""造本地旁白（IndexTTS 2.5）—— 把「旁白必然走云端付费」这个洞堵上。

链路：
    ① WanGP `index_tts25` 用**参考音色**念旁白文本 → wav（中文；支持情感标签）
    ② 转码成 ArcReel 硬要求的 **24 kHz / 单声道 / pcm_s16le**
    ③ 接进项目走 `references/free-mode.md` §二 的「四处同改」（本脚本不做，见文件末尾）

⭐ 为什么是 IndexTTS 2.5：
  - 中文原生；**情感引导**（`[sadness]` / `[happy]` / `[fear]`，行内标注，持续到下一个标签）
  - **语速控制**（`speech_speed` 0.5–2.0）、文本归一化（数字读法）
  - 音色克隆：给一段参考音频即可（`audio_prompt_type="A"`）
  - 双人对白：`AB2`（两个 speaker 参考音频）+ `Speaker 1:` / `Speaker 2:` 标签

⚠️ **与 shim 抢显存** —— 本脚本起自己的 WanGP 会话，跑之前确认 shim 空闲
   （`curl 127.0.0.1:8210/health` 且没有在途任务）。
⚠️ 权重首次使用自动下（HF `DeepBeepMeep/TTS`，主模型约 1.63 GB + 若干小文件）。

用法:
    # 单条：念一句，用参考音频克隆音色
    python make_voice.py --text "老张把那沓钱塞进信封。" --ref 参考.wav

    # 带情感：标签行内标注，持续到下一个标签
    python make_voice.py --text "[sadness]她把信纸折好，放回信封。" --ref 参考.wav

    # 批量：一集的旁白（每条一个 unit）
    python make_voice.py --lines-file lines.json --ref 参考.wav --out-dir <WORK_ROOT>/_voiceout

lines.json 形如：
    [{"name": "E1S01", "text": "旁白一"}, {"name": "E1S02", "text": "[calm] 旁白二"}]
"""
import argparse
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

WAN_GP_ROOT = Path(os.environ.get("WANGP_ROOT", str(Path.home() / "WanGP")))
MODEL_TYPE = "index_tts25"

#: ArcReel 真正读的音频格式（free-mode.md §2.1 ①）—— 转错了会报 narration_missing
TARGET_AR = "24000"
TARGET_AC = "1"
TARGET_CODEC = "pcm_s16le"


def log(msg):
    print(msg, flush=True)


def to_arcreel_format(src: Path, dst: Path) -> Path:
    """转成 24kHz / 单声道 / pcm_s16le。ArcReel 的 audio/segment_<unit>.wav 就是这个规格。"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
         "-ar", TARGET_AR, "-ac", TARGET_AC, "-c:a", TARGET_CODEC, str(dst)],
        check=True,
    )
    return dst


def _ensure_wangp_python():
    """IndexTTS 依赖 WanGP 的 venv；用系统 Python 直接跑时自动切过去。"""
    try:
        import diffusers  # noqa: F401, PLC0415
        return
    except ImportError:
        pass
    venv_py = WAN_GP_ROOT / "env_venv" / "Scripts" / "python.exe"
    if venv_py.exists() and Path(sys.executable).resolve() != venv_py.resolve():
        print("切到 WanGP venv：%s" % venv_py, flush=True)
        os.execv(str(venv_py), [str(venv_py), str(Path(__file__).resolve())] + sys.argv[1:])
    raise SystemExit("❌ 当前 Python 缺 diffusers；请用 %s 运行本脚本。" % venv_py)


def generate(text, ref, out_dir, duration, speed, mode, seed, temperature):
    _ensure_wangp_python()
    if str(WAN_GP_ROOT) not in sys.path:
        sys.path.insert(0, str(WAN_GP_ROOT))
    from shared.api import init  # noqa: PLC0415  重依赖，延迟导入

    out_dir.mkdir(parents=True, exist_ok=True)
    log("初始化 WanGP 会话（首次会下载 IndexTTS25 权重约 1.63GB）…")
    t0 = time.time()
    session = init(root=WAN_GP_ROOT, output_dir=out_dir, console_output=True)
    log("会话就绪（%.0fs）" % (time.time() - t0))

    settings = {
        "model_type": MODEL_TYPE,
        "prompt": text,
        "model_mode": mode,            # ZH / ZHEN（中英混）/ EN / JA / ES / AR
        "audio_prompt_type": "A",       # A = Voice cloning (1 reference audio)
        "audio_guide": str(ref),        # ← 必填：Speaker reference voice
        "duration_seconds": int(duration),
        "temperature": float(temperature),
        "top_p": 0.8,
        "top_k": 30,
        "custom_settings": {
            "speech_speed": float(speed),       # 0.5–2.0
            "text_normalization": "Yes",        # 数字读法（「3 块」→「三块」）
        },
        "seed": int(seed),
    }
    log("提交：%s" % text[:60])
    t1 = time.time()
    result = session.submit_task(settings).result()
    if not result.success or not result.generated_files:
        errs = "; ".join(getattr(e, "message", str(e)) for e in (result.errors or []))
        raise SystemExit("❌ 生成失败: %s" % (errs or "无产物"))
    src = Path(result.generated_files[-1])
    log("✅ 造好：%s（%.2f MB，%.0fs）" % (src.name, src.stat().st_size / 1048576, time.time() - t1))
    return src


def main():
    ap = argparse.ArgumentParser(description="用 IndexTTS 2.5 造本地旁白")
    ap.add_argument("--text", help="单条旁白文本（可带 [sadness] 这类情感标签）")
    ap.add_argument("--lines-file", help="批量：[{name, text}, ...]")
    ap.add_argument("--ref", required=True, help="参考音色音频（必填，克隆用）")
    ap.add_argument("--out-dir",
                    default=os.environ.get("NICE_SKILL_VOICE_OUT", os.path.join(os.path.expanduser("~"), "_voiceout")))
    ap.add_argument("--duration", type=int, default=30, help="秒（上限 600），默认 30")
    ap.add_argument("--speed", type=float, default=1.0, help="语速 0.5–2.0，默认 1.0")
    ap.add_argument("--mode", default="ZH", choices=["ZH", "ZHEN", "EN", "JA", "ES", "AR"])
    ap.add_argument("--temperature", type=float, default=0.8)
    ap.add_argument("--seed", type=int, default=-1, help="默认 -1 随机；固定值可复现")
    ap.add_argument("--skip-convert", action="store_true",
                    help="不转码（默认会转成 ArcReel 要的 24kHz/单声道/pcm_s16le）")
    args = ap.parse_args()

    ref = Path(args.ref)
    if not ref.is_file():
        raise SystemExit("❌ 找不到参考音频 %s" % ref)

    jobs = []
    if args.lines_file:
        for item in json.load(io.open(args.lines_file, encoding="utf-8")):
            jobs.append((item.get("name") or "voice", item["text"]))
    elif args.text:
        jobs.append(("voice", args.text))
    else:
        raise SystemExit("❌ 要么给 --text，要么给 --lines-file")

    out_dir = Path(args.out_dir)
    for name, text in jobs:
        log("\n===== %s =====" % name)
        src = generate(text, ref, out_dir, args.duration, args.speed,
                       args.mode, args.seed, args.temperature)
        if args.skip_convert:
            log("（跳过转码：%s）" % src)
            continue
        dst = out_dir / ("segment_%s.wav" % name)
        to_arcreel_format(src, dst)
        log("✅ ArcReel 格式：%s" % dst)
        log("   → 接入走 references/free-mode.md §二「四处同改」"
            "（audio/ + versions/audio/ + versions.json + .arcreel_artifacts.json），"
            "tts_provider_id 写 'local' / tts_model_id 写 'index-tts-25'，"
            "digest 用同一个 settings 在容器里算。")


if __name__ == "__main__":
    main()
