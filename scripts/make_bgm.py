# -*- coding: utf-8 -*-
"""造 BGM 并登记进 ArcReel —— 补上「配乐轨落不了地」那个洞。

链路（三段，全部本地/免费）：
    ① WanGP `stable_audio3_small` 造器乐   → .wav
    ② ArcReel `POST /upload/bgm` 登记      → 服务端**自动**算 EBU R128 增益，统一到 −16 LUFS
    ③ （另一步）`edit_timeline` 的 `insert_bgm` 摆放 —— 走 `apply_timeline.py` 的设计稿 `bgm` 段

⚠️ 响度**不需要**我们自己做 —— 实测上传回执里带 `gain`（如 1.258925），那是 ArcReel 按
   `integrated_lufs` 折算出来的，渲染时套用。`ffmpeg-skill` 的 `loudness.py` 在这条链上是多余的。

⚠️ **与 shim 抢显存**：本脚本会起**自己的** WanGP 会话（shim 是另一个进程，单线程）。
   两者同时跑会抢显存 / 互相排队。**跑之前确认 shim 空闲**（`curl 127.0.0.1:8210/health` 且没有在途任务）。
   权重首次使用时从 HuggingFace 下（`DeepBeepMeep/TTS`，约 876MB），之后走缓存。

用法:
    # 只造，不上传
    python make_bgm.py --brief "克制的弦乐 + 慢钢琴固定音型，小调，稀疏，无鼓" --duration 30

    # 造完直接登记进项目，打印 bgm_id
    python make_bgm.py --brief "..." --duration 60 --project lao-zhang-pension

    # 批量：一集按情绪段落造几条（每条一个 brief）
    python make_bgm.py --briefs-file briefs.json --project lao-zhang-pension
"""
import argparse
import io
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

WAN_GP_ROOT = Path(os.environ.get("WANGP_ROOT", str(Path.home() / "WanGP")))
MODEL_TYPE = os.environ.get("BGM_MODEL", "stable_audio3_small")
ARCREEL = os.environ.get("ARCREEL_BASE", "http://localhost:1241").rstrip("/")

NEGATIVE = "poor quality, distorted, noisy, clipping, vocals, speech"

#: 短剧配乐的情绪段落 → 英文 brief 骨架。
#: 中文 brief 也吃得下，但英文模型对 genre/tempo/instrument/mood 四要素更敏感。
MOOD_TEMPLATES = {
    "钩子冷": "Cold sparse ambient, sustained low strings, no melody, unsettling stillness, slow",
    "钩子日常": "Warm gentle piano, everyday calm, light and unassuming, slightly off, slow",
    "铺垫暖": "Warm intimate strings and soft piano, tender, slow, no percussion",
    "引爆转折": "Sudden cold dissonant swell, high sustained strings, tension spike, no resolution",
    "余韵回忆": "Distant nostalgic piano with warm reverb, fading, reflective, very slow",
    "紧张": "Low pulsing drone with ticking percussion, restrained tension, no melody, steady",
    "追逐": "Fast driving percussion and rising strings, urgent, escalating tempo",
    "揭晓": "Single sustained note blooming into soft strings, revelation, still, wide",
    "片尾": "Quiet resolving piano figure, bittersweet, fading out, slow",
}


def log(msg):
    print(msg, flush=True)


# --------------------------------------------------------------------------- #
# ① 造曲
# --------------------------------------------------------------------------- #
def generate(brief, duration, out_dir, seed, steps):
    if str(WAN_GP_ROOT) not in sys.path:
        sys.path.insert(0, str(WAN_GP_ROOT))
    from shared.api import init  # noqa: PLC0415  重依赖，延迟导入

    out_dir.mkdir(parents=True, exist_ok=True)
    log("初始化 WanGP 会话（首次会下载 ~876MB 权重）…")
    t0 = time.time()
    session = init(root=WAN_GP_ROOT, output_dir=out_dir, console_output=True)
    log("会话就绪（%.0fs）" % (time.time() - t0))

    settings = {
        "model_type": MODEL_TYPE,
        "prompt": brief,
        "audio_prompt_type": "",
        "duration_seconds": int(duration),
        "num_inference_steps": int(steps),
        "guidance_scale": 1.0,
        "audio_scale": 0.9,
        "negative_prompt": NEGATIVE,
        "sample_solver": "pingpong",
        "seed": int(seed),
    }
    log("提交：%s（%ss, %s 步）" % (brief[:60], duration, steps))
    t1 = time.time()
    result = session.submit_task(settings).result()
    if not result.success or not result.generated_files:
        errs = "; ".join(getattr(e, "message", str(e)) for e in (result.errors or []))
        raise SystemExit("❌ 造曲失败: %s" % (errs or "无产物"))
    src = Path(result.generated_files[-1])
    log("✅ 造好：%s（%.1f MB，%.0fs）" % (src.name, src.stat().st_size / 1048576, time.time() - t1))
    return src


# --------------------------------------------------------------------------- #
# ② 登记进 ArcReel
# --------------------------------------------------------------------------- #
def _token():
    """登录取 JWT。凭据在 deploy/.env（AUTH_USERNAME / AUTH_PASSWORD）。"""
    env = Path(os.environ.get("ARCREEL_DEPLOY", os.path.join(os.path.expanduser("~"), "ArcReel", "deploy"))) / ".env"
    if not env.is_file():
        raise SystemExit("❌ 找不到 %s，无法取凭据" % env)
    cfg = {}
    for line in io.open(env, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            cfg[k.strip()] = v.strip()
    data = urllib.parse.urlencode(
        {"username": cfg["AUTH_USERNAME"], "password": cfg["AUTH_PASSWORD"]}
    ).encode()
    req = urllib.request.Request(
        ARCREEL + "/api/v1/auth/token", data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())["access_token"]


def upload(project, wav, name=None):
    """multipart 上传；返回服务端回执（含 bgm_id 与自动算出的 gain）。"""
    tok = _token()
    boundary = "----arcreelbgm%d" % int(time.time() * 1000)
    fname = (name or wav.stem) + wav.suffix
    body = b"".join([
        ("--%s\r\n" % boundary).encode(),
        ('Content-Disposition: form-data; name="file"; filename="%s"\r\n' % fname).encode(),
        b"Content-Type: audio/wav\r\n\r\n",
        wav.read_bytes(),
        ("\r\n--%s--\r\n" % boundary).encode(),
    ])
    req = urllib.request.Request(
        "%s/api/v1/projects/%s/upload/bgm" % (ARCREEL, urllib.parse.quote(project)),
        data=body,
        headers={
            "Authorization": "Bearer " + tok,
            "Content-Type": "multipart/form-data; boundary=%s" % boundary,
        },
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read().decode())


def main():
    ap = argparse.ArgumentParser(description="造 BGM 并登记进 ArcReel")
    ap.add_argument("--brief", help="音乐描述（英文最好，含 genre/tempo/instrument/mood）")
    ap.add_argument("--mood", choices=sorted(MOOD_TEMPLATES), help="用内置情绪模板代替 --brief")
    ap.add_argument("--briefs-file", help="批量：[{name, brief|mood, duration, seed}, ...]")
    ap.add_argument("--duration", type=int, default=30, help="秒（模型上限 120），默认 30")
    ap.add_argument("--seed", type=int, default=-1, help="默认 -1 随机；固定值可复现")
    ap.add_argument("--steps", type=int, default=8, help="推理步数，默认 8")
    ap.add_argument("--out-dir",
                    default=os.environ.get("NICE_SKILL_BGM_OUT", os.path.join(os.path.expanduser("~"), "_bgmout")))
    ap.add_argument("--project", help="给了就上传登记进该项目")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    jobs = []
    if args.briefs_file:
        for item in json.load(io.open(args.briefs_file, encoding="utf-8")):
            brief = item.get("brief") or MOOD_TEMPLATES[item["mood"]]
            jobs.append((item.get("name") or item.get("mood") or "bgm",
                         brief, item.get("duration", args.duration), item.get("seed", args.seed)))
    else:
        brief = args.brief or MOOD_TEMPLATES.get(args.mood)
        if not brief:
            raise SystemExit("❌ 要么给 --brief，要么给 --mood，要么给 --briefs-file")
        jobs.append((args.mood or "bgm", brief, args.duration, args.seed))

    for name, brief, dur, seed in jobs:
        log("\n===== %s =====" % name)
        wav = generate(brief, dur, out_dir, seed, args.steps)
        if args.project:
            r = upload(args.project, wav, name=name)
            b = r.get("bgm", {})
            log("✅ 已登记 %s：id=%s 时长=%.1fs 自动增益=%.4f" % (
                args.project, b.get("id"), b.get("duration") or 0, b.get("gain") or 0))
            log("   → 摆放时把它写进设计稿的 bgm 段："
                '{"bgm":[{"bgm_id":"%s","start":0.0}]}' % b.get("id"))
        else:
            log("（未给 --project，只造不上传：%s）" % wav)


if __name__ == "__main__":
    main()
