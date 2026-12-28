"""本地参考生视频调度器：分批提交 + 周期补位，直到该集视频齐全。

为什么需要它：ArcReel 的视频准入按容量表判定（占用量含 pending < capacity），
一次提交太多会被拒（`generation_enqueue_failed`）。而本地 shim 本来就是单线程串行，
一次全排进去也没有收益。所以改成「提交能进的，过一会儿再补」。

用法：
    python video_dispatcher.py <project> <episode_id> [轮询间隔秒]

例：
    python video_dispatcher.py proj-19e5ecca 3 180
"""

import json
import sys
import time

import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
for _p in (_os.environ.get("NICE_SKILL_SCRIPTS"),
           _os.path.join(_os.path.dirname(_HERE), "scripts"),
           _os.getcwd()):
    if _p and _os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)

from mcp import call  # noqa: E402

PROJECT = sys.argv[1] if len(sys.argv) > 1 else "proj-19e5ecca"
EPISODE = int(sys.argv[2]) if len(sys.argv) > 2 else 1
INTERVAL = int(sys.argv[3]) if len(sys.argv) > 3 else 180
SCRIPT = f"episode_{EPISODE}.json"
MAX_ROUNDS = 200


def video_state() -> tuple[list[str], int]:
    r = call("get_workflow_plan", {"project": PROJECT, "episode_id": EPISODE})
    st = json.loads(r.get("_text", "{}"))["workflow_plan"]["status"]
    vids = st.get("artifacts", {}).get("videos") or {}
    missing = list(vids.get("missing_ids") or [])
    return missing, len(vids.get("current_ids") or [])


def main() -> int:
    print(f"调度 {PROJECT} 第 {EPISODE} 集（{SCRIPT}），间隔 {INTERVAL}s", flush=True)
    for rnd in range(MAX_ROUNDS):
        missing, current = video_state()
        print(f"\n=== 第 {rnd + 1} 轮  {time.strftime('%H:%M:%S')}  已有 {current}，缺 {len(missing)} ===", flush=True)
        if not missing:
            print("全部完成 ✅", flush=True)
            return 0

        res = call("generate_videos", {
            "project": PROJECT, "script": SCRIPT,
            "target": {"scope": "selected", "ids": missing},
        })
        d = json.loads(res.get("_text", "{}"))
        b = d.get("generation_batch") or d
        counts = b.get("counts") if isinstance(b, dict) else None
        if counts:
            ok = counts.get("queued", 0) + counts.get("running", 0)
            print(f"  本轮受理 {ok} 条，拒绝 {counts.get('failed', 0)} 条", flush=True)
        else:
            print(f"  返回: {json.dumps(d, ensure_ascii=False)[:220]}", flush=True)

        time.sleep(INTERVAL)

    print("达到轮次上限，退出", flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
