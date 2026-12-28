# -*- coding: utf-8 -*-
"""把镜头表编译成 H3 契约文本（v3.6.99）。

单一真相源：`build/shot_design_v2.json` 的 shots[]。
产出：ArcReel unit 正文，包含
  - 场景行
  - CAST: @[角色]=(S1), @[角色]=(S2)   ← speaker ID 跨镜头稳定
  - 【镜头N|时长】...                  ← shim 会转成 [Shot N] At MM:SS.mmm

用法：
  python compile_h3_prompt.py --project <项目> --design build/shot_design_v2.json
  python compile_h3_prompt.py --project <项目> --design ... --units E1U04 --write
不加 --write 只打印预览。
"""
from __future__ import annotations

import argparse
import json
import os
import re

MARK_RE = re.compile(r"【镜头\s*(\d+)(?:\s*[|｜]\s*[0-9.]+)?】")
CAST_LINE_RE = re.compile(r"^\s*CAST\s*:.*$", re.MULTILINE)


class SkipUnit(Exception):
    """该 unit 还不满足编译条件（旧散文/镜头数不一致），跳过而不是中断整批。"""


def _load(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def _cast(text, shots):
    speakers = set()
    for shot in shots:
        for item in shot.get("dialogue") or []:
            if item.get("speaker"):
                speakers.add(item["speaker"])
    # 按角色在正文里第一次出现的顺序编号，和参考图映射顺序一致
    ordered = []
    for m in re.finditer(r"@\[([^\]]+)\]", text):
        name = m.group(1)
        if name in speakers and name not in ordered:
            ordered.append(name)
    for shot in shots:
        for item in shot.get("dialogue") or []:
            name = item.get("speaker")
            if name in speakers and name not in ordered:
                ordered.append(name)
    return ordered


SILENT_ONE_RE = re.compile(r"@\[([^\]]+)\] stands silent, lips closed\.")
SILENT_MANY_RE = re.compile(r"@\[([^\]]+)\] and @\[([^\]]+)\] stand silent, lips closed\.")


def _strip_silent_for_speakers(text):
    """同一镜里说话的人不能同时被写成“闭嘴沉默”，否则模型会左右为难。"""
    out = []
    for line in text.split("\n"):
        speakers = frozenset(re.findall(r"@\[([^\]]+)\]\{", line))
        if speakers:
            line = SILENT_ONE_RE.sub(
                lambda m, spk=speakers: "" if m.group(1) in spk else m.group(0), line)
            def _many(m, spk=speakers):
                a, b = m.group(1), m.group(2)
                rest = [n for n in (a, b) if n not in spk]
                if len(rest) == 2:
                    return m.group(0)
                if len(rest) == 1:
                    return "@[%s] stands silent, lips closed." % rest[0]
                return ""
            line = SILENT_MANY_RE.sub(_many, line)
            line = re.sub(r"\s{2,}", " ", line)
        out.append(line)
    return "\n".join(out)


SENTENCE_END = "。！？!?.…"


def _scenetrans_bounds(shots):
    """返回 {镜序号: (镜尾要标, 镜首要标)}。

    一句台词没说完就切镜（行尾不是句末标点），H3 官方要求在两个连接点写
    `<scenetrans>` 并说明声音跨切点继续。中间可能隔着反应镜，一路标到同一说话人
    再开口的那一镜。
    """
    tail_idx, head_idx = set(), set()
    last = len(shots) - 1
    for i, shot in enumerate(shots):
        dialogue = shot.get("dialogue") or []
        if not dialogue:
            continue
        line = str(dialogue[-1].get("line") or "").strip()
        if not line or line[-1] in SENTENCE_END:
            continue
        j = i + 1
        while j <= last and not (shots[j].get("dialogue") or []):
            j += 1
        j = min(j, last)
        for k in range(i, j):
            tail_idx.add(k)
        for k in range(i + 1, j + 1):
            head_idx.add(k)
    return {k: (k in head_idx, k in tail_idx) for k in tail_idx | head_idx}


def _fit_durations(shots, unit_duration):
    """镜头时长合计超过 unit 时长时按比例压缩，否则最后一镜会落在视频长度之外。

    合计比 unit 短时不拉伸（例如 12s 长镜放在 14s unit 里，是刻意留白）。
    """
    durations = [float(s.get("duration_seconds") or 0) for s in shots]
    total = sum(durations)
    if not unit_duration or total <= unit_duration + 0.05:
        return durations
    factor = unit_duration / total
    out = [round(d * factor, 1) for d in durations]
    out[-1] = round(out[-1] + (unit_duration - sum(out)), 1)
    print("  ⚠️  镜头合计 %.1fs > unit %ss，已按比例压到 %s"
          % (total, unit_duration, out))
    return out


def compile_unit(unit, design_unit):
    text = str(unit.get("text") or "")
    shots = design_unit.get("shots") or []
    markers = list(MARK_RE.finditer(text))
    if not markers:
        raise SkipUnit("%s：正文还没有【镜头N】，仍是旧散文，跳过" % unit.get("unit_id"))
    if len(markers) != len(shots):
        raise SkipUnit(
            "%s：正文有 %d 个【镜头N】，镜头表有 %d 个 shot，数量不一致，跳过"
            % (unit.get("unit_id"), len(markers), len(shots)))

    trans = _scenetrans_bounds(shots)
    durations = _fit_durations(shots, design_unit.get("duration_seconds")
                               or unit.get("duration_seconds"))
    # 替换标记为【镜头N|时长】，必要时在镜首/镜尾补 <scenetrans>
    out = []
    pos = 0
    for i, marker in enumerate(markers):
        head, tail = trans.get(i, (False, False))
        out.append(text[pos:marker.start()])
        out.append("【镜头%s|%s】" % (marker.group(1), durations[i]))
        if head:
            out.append("<scenetrans> ")
        pos = marker.end()
        end = markers[i + 1].start() if i + 1 < len(markers) else len(text)
        seg = text[pos:end]
        if tail:
            seg = seg.rstrip() + " <scenetrans>"
        out.append(seg)
        pos = end
    text = _strip_silent_for_speakers("".join(out))

    # 去掉旧 CAST，重新插到场景行之后
    text = CAST_LINE_RE.sub("", text).lstrip("\n")
    lines = text.split("\n")
    scene_line = lines[0]
    speakers = _cast(text, shots)
    if speakers:
        cast = "CAST: " + ", ".join(
            "@[%s]=(S%d)" % (name, i + 1) for i, name in enumerate(speakers))
        lines = [scene_line, cast] + [x for x in lines[1:] if x.strip()]
        text = "\n".join(lines)
    return text


def main():
    ap = argparse.ArgumentParser(description="镜头表 → H3 契约文本")
    ap.add_argument("--project", required=True)
    ap.add_argument("--design", required=True)
    ap.add_argument("--units", default=None, help="只编译这些 unit，逗号分隔")
    ap.add_argument("--write", action="store_true", help="写回 scripts/episode_1.json")
    args = ap.parse_args()

    pj = _load(os.path.join(args.project, "project.json"))
    script_path = os.path.join(args.project, pj["episodes"][0]["script_file"])
    script = _load(script_path)
    design = _load(args.design)
    by_id = {u.get("unit_id"): u for u in design.get("units") or []}
    wanted = None
    if args.units:
        wanted = {x.strip() for x in args.units.split(",") if x.strip()}

    changed = 0
    for unit in script.get("video_units") or []:
        uid = unit.get("unit_id")
        if wanted and uid not in wanted:
            continue
        if uid not in by_id:
            print("%s：镜头表里没有，跳过" % uid)
            continue
        try:
            new_text = compile_unit(unit, by_id[uid])
        except SkipUnit as exc:
            print(str(exc))
            continue
        if new_text == unit.get("text"):
            print("%s：已是最新" % uid)
            continue
        changed += 1
        print("=" * 60)
        print(uid)
        print(new_text[:1200])
        unit["text"] = new_text

    if args.write and changed:
        with open(script_path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(script, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        print("\n已写回 %s（%d 个 unit）" % (script_path, changed))
    elif changed:
        print("\n预览模式：加 --write 才会写回")


if __name__ == "__main__":
    main()
