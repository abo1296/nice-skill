# -*- coding: utf-8 -*-
"""忠实剧本审计（硬闸门）：源文 ↔ 正式 script_plan。

对应 Toonflow 分镜审阅的 R2「忠实剧本」：
  - 台词/OS/VO 逐字保留，不删词、不改词
  - 场次与事件顺序不被改动
  - 不新增剧本外台词
  - 每个源场在 script_plan 里都有落点

用法：
  python audit_fidelity.py --source episode_1_source.txt \
      --script-plan build/script_plan.json
退出码：有 FAIL → 1。
"""
from __future__ import annotations

import argparse
import json
import re

SCENE_RE = re.compile(r"^第\s*(\d+)\s*场\s*[：:]?\s*(.+)$")
PUNCT_RE = re.compile(r"[\s，。、“”‘’；：,.;:!?！？…—\-（）()\[\]【】]")


def _s(v) -> str:
    return (v or "").strip() if isinstance(v, str) else ""


def norm(text: str) -> str:
    return PUNCT_RE.sub("", text or "")


def _looks_like_speaker(line: str, known: set) -> bool:
    if line in known:
        return True
    if len(line) > 8 or not line:
        return False
    if line.startswith("第") or line == "旁白":
        return False
    # 说话人通常是纯中文名，不带标点
    return bool(re.fullmatch(r"[\u4e00-\u9fa5A-Za-z0-9·]{1,8}", line))


def parse_source(text: str, known_speakers: set):
    """返回 [(scene_no, location, speaker, speech), ...] 与场次列表。"""
    lines = [ln.strip() for ln in text.splitlines()]
    scenes, speech = [], []
    current = (0, "")
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line:
            i += 1
            continue
        m = SCENE_RE.match(line)
        if m:
            current = (int(m.group(1)), m.group(2).strip())
            scenes.append(current)
            i += 1
            continue
        if line == "旁白":
            j = i + 1
            while j < len(lines) and not lines[j]:
                j += 1
            if j < len(lines):
                speech.append((current[0], current[1], None, lines[j]))
                i = j + 1
                continue
        elif _looks_like_speaker(line, known_speakers):
            j = i + 1
            while j < len(lines) and not lines[j]:
                j += 1
            if j < len(lines) and not SCENE_RE.match(lines[j]):
                speech.append((current[0], current[1], line, lines[j]))
                i = j + 1
                continue
        i += 1
    return scenes, speech


def parse_plan(plan: dict):
    """返回 [(scene_id, location, speaker, text), ...]。"""
    out = []
    for sc in plan.get("scenes") or []:
        locs = sc.get("scenes") or []
        loc = "、".join(locs) if locs else _s(sc.get("scene_description"))[:24]
        for u in sc.get("utterances") or []:
            if not isinstance(u, dict):
                continue
            out.append((_s(sc.get("scene_id")), loc, u.get("speaker"), _s(u.get("text"))))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--script-plan", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        source_text = open(args.source, encoding="utf-8").read()
        plan = json.load(open(args.script_plan, encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print("❌ 读取失败：%s" % exc)
        raise SystemExit(1)

    plan_speech = parse_plan(plan)
    known = {s for _, _, s, _ in plan_speech if s}
    src_scenes, src_speech = parse_source(source_text, known)

    fails, warns = [], []
    if not src_scenes:
        fails.append("源文没有识别到场次（格式应为「第N场 地点·时间」）")
    if not src_speech:
        warns.append("源文没有识别到台词/旁白，忠于台词的检查有限")

    # 1) 场次覆盖：每个源场地点必须在 script_plan 里出现
    plan_locs = " ".join(
        " ".join(sc.get("scenes") or []) + " " + _s(sc.get("scene_description"))
        for sc in plan.get("scenes") or []
    )
    for no, loc in src_scenes:
        base = loc.split("·")[0].split("（")[0].strip()
        if base and base not in plan_locs:
            fails.append("源文第 %d 场「%s」在 script_plan 里找不到对应场景" % (no, loc))
    if len(plan.get("scenes") or []) < len(src_scenes):
        fails.append("script_plan 场数 %d 少于源文场数 %d（疑似漏场）"
                     % (len(plan.get("scenes") or []), len(src_scenes)))

    # 2) 台词/旁白逐字：整段拼接后归一化比较（允许一场拆成多镜）
    src_join = norm("".join(t for _, _, _, t in src_speech))
    plan_join = norm("".join(t for _, _, _, t in plan_speech))
    if src_join != plan_join:
        # 找第一个差异位置，给出可定位的上下文
        n = min(len(src_join), len(plan_join))
        pos = next((i for i in range(n) if src_join[i] != plan_join[i]), n)
        fails.append("台词/旁白与源文不一致：第 %d 个归一化字符起不同\n"
                     "  源文：…%s…\n  剧本：…%s…"
                     % (pos + 1, src_join[max(0, pos - 12):pos + 12],
                        plan_join[max(0, pos - 12):pos + 12]))

    # 3) 说话人顺序：连续重复合并后比较
    def owners(items):
        seq = []
        for _, _, sp, _ in items:
            name = sp or "VO"
            if not seq or seq[-1] != name:
                seq.append(name)
        return seq
    so, po = owners(src_speech), owners(plan_speech)
    if so != po:
        fails.append("说话人顺序不一致：\n  源文：%s\n  剧本：%s" % ("→".join(so), "→".join(po)))

    # 4) 无主台词：VO 允许无 speaker，但必须显式标注，否则只提示
    orphans = [(sid, loc, text) for sid, loc, sp, text in plan_speech
               if sp is None and text]
    if orphans:
        warns.append("有 %d 条台词没有 speaker（VO/旁白请显式标注）：%s" % (
            len(orphans),
            "；".join("%s@%s" % (sid, loc) for sid, loc, _ in orphans[:8])))

    payload = {"source_scenes": len(src_scenes), "plan_scenes": len(plan.get("scenes") or []),
               "source_speech": len(src_speech), "plan_speech": len(plan_speech),
               "fails": fails, "warns": warns}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 68)
        print("忠实剧本审计（源文 ↔ script_plan）")
        print("=" * 68)
        print("源文 %d 场 / %d 条台词·旁白 ｜ script_plan %d 场 / %d 条"
              % (len(src_scenes), len(src_speech), len(plan.get("scenes") or []), len(plan_speech)))
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 68)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
