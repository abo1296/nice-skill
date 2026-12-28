# -*- coding: utf-8 -*-
"""把「导演层剪辑设计」落到 ArcReel 的剪辑时间线上。

用法:
    python apply_timeline.py <项目名> <设计稿.json> [--dry-run]

设计稿格式见 references/timeline-delivery.md。字段全部可省略，只提交要改的。

这是 v5.2 导演层设计与 ArcReel 之间**此前完全缺失的出口** —— 没有它，
transitions.md / cutting-grammar.md / scene-rhythm.md 的设计一个都落不到成片上。
"""
import io
import json
import os
import sys

# mcp.py 就在本脚本同目录（2026-10-16 从 <WORK_ROOT> 收进 skill，去掉硬编码路径）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcp  # noqa: E402


def load_timeline(project, timeline):
    r = mcp.call("read_timeline", {"project": project, "timeline": timeline})
    t = r.get("edit_timeline") or r
    tl = t.get("timeline") or t
    clips = tl.get("clips") or t.get("clips") or []
    rev = t.get("latest_revision") or t.get("revision") or tl.get("revision")
    return clips, rev, tl


def build_ops(spec, seg2clip):
    """设计稿 → ArcReel operations 列表。"""
    ops, skipped = [], []

    def clip_of(seg):
        c = seg2clip.get(seg)
        if not c:
            skipped.append(seg)
        return c

    for seg, tr in (spec.get("transitions") or {}).items():
        c = clip_of(seg)
        if c:
            # ⚠️ ArcReel 的 `transition` 要的是 **TransitionSpec 对象**：
            #    {"type": <TransitionType 19 选 1>, "duration": 0.1–2}
            #    传字符串会被 schema 拒掉。设计稿里允许简写成字符串，
            #    这里补成对象（默认 0.6s —— 短剧转场宜短）。
            if isinstance(tr, str):
                tr = {"type": tr, "duration": 0.6}
            ops.append({"op": "set_transition", "clip": c, "transition": tr})

    for seg, tm in (spec.get("trims") or {}).items():
        c = clip_of(seg)
        if c:
            ops.append({"op": "set_trim", "clip": c, "trim": tm})

    for seg, h in (spec.get("holds") or {}).items():
        c = clip_of(seg)
        if c:
            ops.append({"op": "set_hold", "clip": c, "hold": float(h)})

    for seg, v in (spec.get("volumes") or {}).items():
        c = clip_of(seg)
        if c:
            ops.append({"op": "set_volume", "clip": c, "volume": float(v)})

    for seg, why in (spec.get("reasons") or {}).items():
        c = clip_of(seg)
        if c:
            ops.append({"op": "set_reason", "clip": c, "reason": why})

    for seg in (spec.get("delete") or []):
        c = clip_of(seg)
        if c:
            # ⚠️ op 名是 `delete`，**不是** `delete_clip`（同理 `insert` / `move`）。
            # ArcReel 的 schema（lib/edit_timeline/operations.py）里是
            # Literal["insert"] / Literal["delete"] / Literal["move"] —— 只有带 bgm 的那三个
            # 才有后缀（insert_bgm / set_bgm / delete_bgm）。
            ops.append({"op": "delete", "clip": c})

    for seg in (spec.get("narration") or []):
        c = clip_of(seg)
        if c:
            ops.append({"op": "place_narration", "clip": c})

    for b in (spec.get("bgm") or []):
        op = {"op": "insert_bgm", "bgm_id": b["bgm_id"], "start": float(b["start"])}
        for k in ("source_in", "source_out", "volume", "fade_in", "fade_out"):
            if b.get(k) is not None:
                op[k] = float(b[k])
        ops.append(op)

    return ops, skipped


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return
    project, spec_path = sys.argv[1], sys.argv[2]
    dry = "--dry-run" in sys.argv

    spec = json.load(io.open(spec_path, encoding="utf-8"))
    timeline = spec["timeline"]

    clips, rev, tl = load_timeline(project, timeline)
    seg2clip = {c.get("unit_id"): c.get("id") for c in clips if isinstance(c, dict)}
    print("时间线 %s：%d 个片段，revision=%s" % (timeline, len(clips), rev))
    print("映射：", ", ".join("%s→%s" % (k, v) for k, v in list(seg2clip.items())[:6]), "...")

    ops, skipped = build_ops(spec, seg2clip)
    if skipped:
        print("⚠️ 设计稿里这些场景 ID 在时间线上找不到，已跳过：", sorted(set(skipped)))
    if not ops:
        print("没有可执行的操作。")
        return

    print("\n将执行 %d 个操作：" % len(ops))
    for o in ops:
        print("  ", json.dumps(o, ensure_ascii=False))

    if dry:
        print("\n[dry-run] 未提交。")
        return

    summary = spec.get("summary") or "导演层剪辑设计落地（转场/节奏/解说/配乐）"
    r = mcp.call("edit_timeline", {
        "project": project, "timeline": timeline,
        "base_revision": rev, "summary": summary, "operations": ops,
    })
    print("\n提交结果：", json.dumps(r, ensure_ascii=False)[:400])

    # 回读验证
    clips2, rev2, _ = load_timeline(project, timeline)
    print("\n回读 revision =", rev2)
    changed = [c for c in clips2 if isinstance(c, dict)
               and (c.get("transition_to_next") or c.get("trim") or c.get("hold")
                    or c.get("reason") or c.get("narration"))]
    print("生效的片段 %d 个：" % len(changed))
    for c in changed:
        bits = []
        if c.get("transition_to_next"):
            bits.append("转场=" + json.dumps(c["transition_to_next"], ensure_ascii=False))
        if c.get("trim"):
            bits.append("裁剪=" + json.dumps(c["trim"], ensure_ascii=False))
        if c.get("hold"):
            bits.append("定格=%s" % c["hold"])
        if c.get("volume") not in (None, 1.0):
            bits.append("音量=%s" % c["volume"])
        if c.get("reason"):
            bits.append("理由=" + str(c["reason"])[:20])
        if c.get("narration"):
            bits.append("旁白=" + str(c["narration"])[:20])
        print("   %s(%s): %s" % (c.get("unit_id"), c.get("id"), "; ".join(bits)))

    print("\n⚠️ 改完记得重新 render_final_cut 才进成片。")


if __name__ == "__main__":
    main()
