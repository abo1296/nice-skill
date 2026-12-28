# -*- coding: utf-8 -*-
"""把剧本原文里的台词，按 source_text 归属确定性地填进 ArcReel 的 script_plan 草稿，再晋升。

用法: python fill_utterances.py <project> <episode_id> <screenplay_path>
"""
import io
import json
import os
import re
import sys

# mcp.py 就在本脚本同目录（2026-10-16 从 <WORK_ROOT> 收进 skill，去掉硬编码路径）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcp  # noqa: E402


def is_speaker_line(lines, i):
    """说话人独占行：短、不以标点收尾、下一行非空、非集头/场次/标题符号。

    ⚠️ **必须与 `check_contract.py::is_speaker_line` 逐字一致。**
    两处规则不同就会出现「check 说这行不是说话人、补词脚本却当说话人」
    （或反过来）—— 于是同一份剧本一个脚本过、另一个脚本解析出不同的台词条数。
    2026-10-16 审计发现原先这里漏了 `「」『』` 和 `】`，已补齐。
    """
    ln = lines[i].strip()
    if not ln or len(ln) > 8:
        return False
    if re.search(r"[。！？…，、；：\"'“”「」『』]$", ln):
        return False
    if ln.startswith("第") or "【" in ln or "】" in ln:
        return False
    return i + 1 < len(lines) and bool(lines[i + 1].strip())


def parse_dialogue(path):
    """从「说话人独占一行 + 下一行台词」的剧本里解析出 (speaker, text) 序列。"""
    lines = [ln.strip() for ln in io.open(path, encoding="utf-8").read().splitlines()]
    out = []
    for i, ln in enumerate(lines):
        if ln and is_speaker_line(lines, i):
            out.append((ln, lines[i + 1]))
    return out


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        return 1
    project, episode = sys.argv[1], int(sys.argv[2])
    dialogues = parse_dialogue(sys.argv[3])
    print("解析出台词 %d 条：" % len(dialogues))
    for sp, tx in dialogues:
        print("   %s：%s" % (sp, tx))

    d = mcp.call("open_draft", {"project": project, "episode_id": episode,
                                "doc_type": "drama_script_plan"})
    draft = d["draft"]
    rev = draft.get("revision") or d.get("revision")
    content = draft["content"]
    print("\n草稿 revision:", rev)

    # 幂等：先清空，避免上一次运行的错误归属残留（重跑不会累积）
    for sc in content["scenes"]:
        sc["utterances"] = []

    used = set()
    filled = 0
    # ⚠️ 归属必须「最小覆盖优先」，不能按分镜顺序遍历。
    # ArcReel 的 normalize 预处理会把**整份原文**挂到第一个分镜的 source_text 上
    # （实测 duangong：E1S01 = 2366 字 ≈ 全文，其余分镜只有 60–260 字）。
    # 按顺序遍历时第一个分镜会一次抢走全部台词，进而让该分镜同时含旁白与对白，
    # 触发 ArcReel 的 mixed_speech 拒收（speech_admission）。
    # 改法：短的 source_text 先认领；第一个分镜只兜底别处都找不到的台词
    # （如第 1 场开头那句旁白，它只出现在"全文锚"里）。
    order = sorted(range(len(content["scenes"])),
                   key=lambda i: len(content["scenes"][i].get("source_text") or ""))
    for i in order:
        sc = content["scenes"][i]
        src = sc.get("source_text", "") or ""
        utts = []
        for idx, (sp, tx) in enumerate(dialogues):
            if idx in used:
                continue
            if tx in src:
                if sp in ("旁白", "画外音", "解说"):
                    utts.append({"kind": "voiceover", "speaker": None, "text": tx})
                else:
                    utts.append({"kind": "dialogue", "speaker": sp, "text": tx})
                used.add(idx)
        if utts:
            sc["utterances"] = utts
            filled += 1
            print("  %s <- %d 条" % (sc["scene_id"], len(utts)))

    miss = [dialogues[i] for i in range(len(dialogues)) if i not in used]
    if miss:
        print("\n⚠️ 未归属的台词:", miss)

    p = mcp.call("patch_draft", {"project": project, "episode_id": episode,
                                 "doc_type": "drama_script_plan",
                                 "content": content, "base_revision": rev})
    print("\npatch:", json.dumps(p, ensure_ascii=False)[:400])
    new_rev = (p.get("draft") or {}).get("revision") or p.get("revision")
    if not new_rev:
        print("❌ patch 未返回新 revision，中止")
        return

    pr = mcp.call("promote_draft", {"project": project, "episode_id": episode,
                                    "doc_type": "drama_script_plan",
                                    "base_revision": new_rev})
    print("promote:", json.dumps(pr, ensure_ascii=False)[:600])


if __name__ == "__main__":
    main()
