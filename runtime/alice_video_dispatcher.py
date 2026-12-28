"""爱丽丝 EP1 视频调度器：分批提交 + 周期补位，直到 26 条齐。

为什么需要它：ArcReel 的视频准入按容量表判定（占用数含 pending < capacity），
一次提交 21 条会被拒掉一部分（`generation_enqueue_failed`）。而本地 shim 本来就是
单线程串行，一次全排进去也没有收益。所以改成「提交能进的，过一会儿再补」。

运行到全部完成或达到时间上限为止。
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

PROJECT = "proj-19e5ecca"
SCRIPT = "episode_1.json"
EPISODE = 1
ROUND_INTERVAL_SEC = 180
MAX_ROUNDS = 120  # 上限 6 小时


def pending_units() -> list[str]:
    """返回还缺视频的单元 id 列表。"""
    r = call("get_workflow_plan", {"project": PROJECT, "episode_id": EPISODE})
    st = json.loads(r.get("_text", "{}"))["workflow_plan"]["status"]
    vids = st.get("artifacts", {}).get("videos") or {}
    return list(vids.get("missing_ids") or [])


def main() -> int:
    for rnd in range(MAX_ROUNDS):
        missing = pending_units()
        done = 26 - len(missing)
        print(f"\n=== 第 {rnd + 1} 轮  {time.strftime('%H:%M:%S')}  已完成 {done}/26，缺 {len(missing)} ===", flush=True)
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
            print(f"  本轮受理: 入队/运行={counts.get('queued', 0) + counts.get('running', 0)} "
                  f"拒绝={counts.get('failed', 0)}", flush=True)
        else:
            print(f"  返回: {json.dumps(d, ensure_ascii=False)[:200]}", flush=True)

        time.sleep(ROUND_INTERVAL_SEC)

    print("达到轮次上限，退出", flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
