# -*- coding: utf-8 -*-
"""把 v5.2 导演生产稿**机械编译**成 ArcReel 的 `script_plan_normalized_script.json`。

**为什么要这个脚本**：`generate_script_plan` 走云端文本模型（付费），而拆镜的活
SOP ① 导演层**已经做完了**（v5.2 生产稿的走表 + 逐镜块 + exec 就是切分结果）。
本脚本把那一步从「让云端模型再猜一遍」换成「把已有结论转成 JSON」——
**本地、免费、零显存，且质量等于你自己的导演决策**。

链路（走的是正式 API，不是手改文件 → 升级不会坏）：
    生产稿.md ──本脚本──▶ script_plan.json
              ──open_draft(doc_type="drama_script_plan")──▶
              ──promote_draft──▶ confirm_script_review()
    （投递三步见 `references/free-mode.md` §1.1，本脚本**只产出 JSON 不投递**）

进度、风格与架构的完整说明见 `references/free-mode.md` 与 `SKILL.md` SOP ②。

用法:
    # 看编译结果与对账报告（不写文件）
    python compile_script_plan.py 生产稿.md --episode 1 --dry-run

    # 写 JSON
    python compile_script_plan.py 生产稿.md --episode 1 --out script_plan.json
"""
import argparse
import io
import json
import os
import re
import sys

# --------------------------------------------------------------------------- #
# 解析：生产稿的四块（总账 / 档案锚 / 走表 / 逐镜块）
# --------------------------------------------------------------------------- #

#: `### 分镜 01 ｜ 00:00–00:06 ｜ 6秒 ｜ 场景 S1 ｜ 人物 C1 ｜ 桌面上的两遍数钱`
#: `场景` / `人物` 两个字面量**可选**——漏写标签不该让整镜凭空消失（🔴#1）。
_SHOT_HEAD = re.compile(
    r"^###[ \t]*分镜[ \t]*(?P<num>\d+)\s*[｜|]\s*(?P<tc>[^｜|]+?)\s*[｜|]\s*(?P<dur>\d+)\s*秒"
    r"\s*[｜|]\s*(?:场景[ \t]*)?(?P<scene>[^｜|]+?)\s*[｜|]\s*(?:人物[ \t]*)?(?P<chars>[^｜|]+?)"
    r"\s*[｜|]\s*(?P<title>.+?)\s*$",
    re.M,
)
#: 任何以 `### 分镜` 开头的行——用来和"实际解析出的镜数"对账（🔴#1）。
_SHOT_HEAD_ANY = re.compile(r"^###[ \t]*分镜[^\n]*", re.M)
#: `- [C1] 老张：68 男性 ｜ …` / `- [SEG-01] 第1场：…`
_ANCHOR = re.compile(r"^-\s*\[(?P<key>[A-Z]+\d*|SEG-\d+)\]\s*(?P<rest>.+)$", re.M)
#: exec 里的一行 `key：value`（含 `entry.type` / `anchors.consistency` 这种带点的）
_EXEC_LINE = re.compile(r"^(?P<key>[a-z_]+(?:\.[a-z_]+)?)\s*[:：]\s*(?P<val>.*)$")


def _read(path):
    text = io.open(path, encoding="utf-8").read()
    # 全角空格/不间断空格统一，免得正则漏匹配
    return text.replace("\u3000", " ").replace("\xa0", " ")


def _section(text, head_prefix):
    """取 `## <head_prefix>…` 到下一个 `## ` 之间的正文。"""
    m = re.search(r"^##\s*" + re.escape(head_prefix) + r"[^\n]*\n(.*?)(?=^##\s|\Z)",
                  text, re.M | re.S)
    return m.group(1) if m else ""


def parse_ledger(text):
    """剧本切分总账 → {SEG-01: '第1场：…'}"""
    body = _section(text, "剧本切分总账")
    out = {}
    for m in _ANCHOR.finditer(body):
        out[m.group("key")] = m.group("rest").strip()
    return out


def parse_anchors(text, head):
    """人物/场景/道具档案锚 → {'C1': '老张', 'S1': '老张的出租屋·傍晚', 'P1': '牛皮纸信封'}

    锚行形如 `- [C1] 老张：68 男性 ｜ …`，**名字取第一个 `：`（或 `:`）之前**。
    """
    out = {}
    for m in _ANCHOR.finditer(_section(text, head)):
        rest = m.group("rest").strip()
        name = re.split(r"[:：]", rest, 1)[0].strip()
        if name:
            out[m.group("key")] = name
    return out


def parse_shots(text):
    """逐镜块 → ([{num,timecode,duration,scene,chars,title,exec,frames,raw}], unmatched)

    `unmatched` 是「以 `### 分镜` 开头、但标题格式坏到解析不了」的
    `[(行号, 原文)]`。**不能静默丢镜**——对账报告必须能看见（🔴#1）。
    镜号重号直接报错（🔴#2a：否则会产出两条相同 `scene_id`）。
    """
    marker = "## 逐镜块"
    pos = text.find(marker)
    body = text[pos:] if pos >= 0 else text
    base_line = text[:pos].count("\n") + 1 if pos >= 0 else 1

    def lineno(offset):
        return base_line + body[:offset].count("\n")

    heads = list(_SHOT_HEAD.finditer(body))
    matched = {m.start() for m in heads}
    unmatched = [(lineno(m.start()), m.group(0).strip())
                 for m in _SHOT_HEAD_ANY.finditer(body)
                 if m.start() not in matched]

    shots = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(body)
        block = body[m.start():end]
        shots.append({
            "num": int(m.group("num")),
            "timecode": m.group("tc").strip(),
            "duration": int(m.group("dur")),
            "scene": m.group("scene").strip(),
            "chars": [c.strip() for c in re.split(r"[,，、/／]", m.group("chars")) if c.strip()],
            "title": m.group("title").strip(),
            "exec": _parse_exec(block),
            "frames": _parse_frames(block),
            "_line": lineno(m.start()),
            "raw": block,
        })

    # 镜号唯一性：重号会让 script_plan 出现两个相同 scene_id
    by_num = {}
    for s in shots:
        by_num.setdefault(s["num"], []).append(s)
    dups = {n: items for n, items in by_num.items() if len(items) > 1}
    if dups:
        detail = "；".join(
            "镜号 %02d 出现 %d 次（第 %s 行）"
            % (n, len(items), "、".join(str(x["_line"]) for x in items))
            for n, items in sorted(dups.items()))
        raise SystemExit("❌ 镜号重复：%s —— 每镜镜号必须唯一，否则会产出重复的 scene_id"
                         % detail)
    return shots, unmatched


def _parse_exec(block):
    """抓 `**exec**` 之后到下一个 `**` 加粗标题之前的 `key：value` 行。"""
    m = re.search(r"\*\*exec\*\*\s*\n(.*?)(?=\n\*\*|\Z)", block, re.S)
    if not m:
        return {}
    out = {}
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line:
            continue
        mm = _EXEC_LINE.match(line)
        if mm:
            out[mm.group("key")] = mm.group("val").strip()
    return out


def _parse_frames(block):
    out = {}
    for key, label in (("first", "首帧画面"), ("mid", "中段变化"),
                       ("last", "尾帧画面"), ("next", "接下一镜方式")):
        m = re.search(r"【" + label + r"】\s*(.*)", block)
        if m:
            out[key] = m.group(1).strip()
    return out


# --------------------------------------------------------------------------- #
# 编译
# --------------------------------------------------------------------------- #

#: 台词里说话人的分隔符（一句话一个 speaker）
_SPEAKER_SPLIT = re.compile(r"\s*[／/]\s*")
#: `C1老张："…"` / `林娟：「…」` / `张磊：…`
_SPEAKER_LINE = re.compile(r"^(?P<who>[^:：]{1,12}?)\s*[:：]\s*(?P<text>.+)$")
#: 无冒号的台词变体：`老张说“够了”`（说话人 + 说/喊/道/问/答）
_BARE_SPEAKER = re.compile(
    r"^(?P<who>[^说喊道问答]{1,6})(?:说|喊|道|问|答)[:：]?\s*(?P<text>.+)$")
#: 成对引号——只剥**成对**的外层引号，避免把 `老张说“够了` 的后引号单独吃掉
_QUOTE_PAIRS = (("“", "”"), ("「", "」"), ("『", "』"),
                ("‘", "’"), ('"', '"'), ("'", "'"))


def _strip_quotes(text):
    """去掉成对的外层引号；**不成对时原样保留**（🟡#7：别留半边引号）。"""
    text = text.strip()
    changed = True
    while changed:
        changed = False
        for left, right in _QUOTE_PAIRS:
            if len(text) >= 2 and text.startswith(left) and text.endswith(right):
                text = text[1:-1].strip()
                changed = True
    return text


def _clean_name(who, anchors):
    """`C1老张` / `C1 老张` / `老张` → `老张`（能查锚就查，否则去锚 ID 前缀）。"""
    who = who.strip()
    m = re.match(r"^([A-Z]\d+)\s*(.*)$", who)
    if m:
        mapped = anchors.get(m.group(1))
        if mapped:
            return mapped
        who = m.group(2).strip() or m.group(1)
    return who


def split_dialogue(value, anchors):
    """`exec.dialogue` → [{'kind':'dialogue','speaker':…,'text':…}]

    形如 `无` → []；`C1老张："撤。"／林娟：「爸。」` → 两条。
    """
    value = (value or "").strip()
    if not value or value in ("无", "—", "-", "none"):
        return []
    out = []
    for part in _SPEAKER_SPLIT.split(value):
        part = part.strip()
        if not part:
            continue
        m = _SPEAKER_LINE.match(part)
        if m:
            who = _clean_name(m.group("who"), anchors)
            text = _strip_quotes(m.group("text"))
        else:                      # 没写冒号 → 先试 `老张说“够了”` 变体
            mb = _BARE_SPEAKER.match(part)
            if mb:
                who = _clean_name(mb.group("who"), anchors)
                text = _strip_quotes(mb.group("text"))
            else:                  # 实在没有说话人 → 当无归属台词（保平衡引号）
                who, text = None, _strip_quotes(part)
        text = re.sub(r"\s*\[补\]\s*$", "", text)
        if text:
            out.append({"kind": "dialogue", "speaker": who, "text": text})
    return out


def split_vo(value):
    """`exec.narration_vo` → [{'kind':'voiceover','speaker':None,'text':…}]

    去掉尾部的 `（视觉独立，切分跟视觉节拍走）` 这类**给自己看的批注**——它不是台词。
    """
    value = (value or "").strip()
    if not value or value in ("无", "—", "-"):
        return []
    value = re.sub(r"[（(][^）)]*视觉独立[^）)]*[）)]\s*$", "", value).strip()
    value = re.sub(r"[（(][^）)]*(?:可省略|无则省略)[^）)]*[）)]\s*$", "", value).strip()
    return [{"kind": "voiceover", "speaker": None, "text": value}] if value else []


def _sub_anchors(text, chars, props, scenes=None):
    """锚 ID → 真名。**不能直接删** —— 生产稿里写的是 `C1 的两根手指压在…`，
    删掉 `C1` 会留下「 的两根手指」这种残句（实测踩到）。`C?`→角色名、`P?`→道具名、
    `S?`→删（场景名已在句首给过，重复出现反而啰嗦）。

    **查不到的锚保留原文**（🔴#3）：换成空串会留下「， 出现。」这种残句，
    还会让人误以为锚已解析；未知锚由 `report()` 单独列出。
    """
    scenes = scenes or {}

    def sub_chars(m):
        return chars.get("C" + m.group(1), m.group(0))

    def sub_props(m):
        return props.get("P" + m.group(1), m.group(0))

    def sub_scenes(m):
        return "" if ("S" + m.group(1)) in scenes else m.group(0)

    text = re.sub(r"(?<![A-Za-z0-9])C(\d+)(?![0-9])", sub_chars, text)
    text = re.sub(r"(?<![A-Za-z0-9])P(\d+)(?![0-9])", sub_props, text)
    text = re.sub(r"(?<![A-Za-z0-9])S(\d+)(?![0-9])", sub_scenes, text)
    return text


def build_scene_description(shot, chars, scenes, props):
    """按 `SKILL.md` SOP ② 的映射表合成画面描述：环境/光线 → 主体动作 → 镜末状态。

    **必须去掉**（ArcReel 契约）：导演术语、空泛词。`scene_description` 是**非保真字段**，
    会被 ArcReel 重写成 image_prompt —— 所以给足**可观察的物理事实**即可，不必写成成品散文。
    """
    ex = shot["exec"]
    parts = []

    # 未知场景锚保留原文（🔴#3）——不要静默变成空串
    scene_name = scenes.get(shot["scene"], shot["scene"])
    if scene_name:
        parts.append(scene_name)
    tail = ex.get("scene_anchor", "").strip()
    sm = re.match(r"^(?P<sid>S\d+)\s*[+＋]?\s*(?P<rest>.*)$", tail)
    if sm and sm.group("sid") in scenes:          # 已登记的场景锚才去掉（`S1 +`）
        tail = sm.group("rest").strip()
    if tail:
        parts.append(tail)
    if ex.get("light"):
        parts.append(ex["light"])
    if ex.get("action"):
        parts.append(ex["action"])
    if shot["frames"].get("last"):
        parts.append(shot["frames"]["last"])

    # 合成前先把每一段的锚 ID 换成真名（顺序重要：先换再拼）
    parts = [_sub_anchors(p, chars, props, scenes) for p in parts if p and p.strip()]
    text = "；".join(p.strip("；;。 ") for p in parts if p.strip("；;。 "))

    # 去导演术语（禁术语铁律：术语会被 ArcReel 丢掉，写术语没用）
    for term in ("中近景", "中景", "近景", "特写", "全景", "远景", "过肩", "俯拍", "仰拍",
                 "推镜", "拉镜", "缓推", "手持", "微移", "固定机位", "浅景深", "镜末"):
        text = text.replace(term, "")
    text = re.sub(r"\s+", " ", text)
    # 锚替换会留下「老张 的两根手指」这种中文之间的空格
    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", text)
    text = re.sub(r"[，,]\s*[，,]", "，", text)
    text = re.sub(r"[；;]\s*[；;]", "；", text)
    return text.strip("；;。，, ") + "。"


def to_script_plan(text, episode, title_fallback="未命名", generation_durations=None):
    ledger = parse_ledger(text)
    chars = parse_anchors(text, "人物档案锚")
    scenes = parse_anchors(text, "场景档案锚")
    props = parse_anchors(text, "道具/资产锚")
    shots, unmatched = parse_shots(text)

    # 锚区整节缺失 → 直接报错（🔴#4）：否则原始 C1/S1 会泄漏进产物
    # （空文件/无逐镜块仍交给 report() 打既有的 ❌ 提示）
    if shots:
        missing = []
        if not chars:
            missing.append("## 人物档案锚（CHARACTER ANCHORS）")
        if not scenes:
            missing.append("## 场景档案锚（SCENE ANCHORS）")
        if missing:
            raise SystemExit(
                "❌ 未找到 %s 一节（或该节没有任何 `- [C1] …` / `- [S1] …` 锚行）——"
                "无法把锚 ID 换成真名，会泄漏原始 ID 进产物。请补全锚区后再编译。"
                % " / ".join(missing))

    m = re.search(r"^#\s*分镜[：:]\s*(.+)$", text, re.M)
    title = m.group(1).strip() if m else title_fallback

    out_scenes = []
    generation_durations = generation_durations or {}
    prev_scene = None
    for s in shots:
        ex = s["exec"]
        # 断点：场景/地点切换后的第一镜（P0-5）；首次出现与显式环境锚也标记
        etype = (ex.get("entry.type") or "").strip()
        seg_break = (s["num"] == 1) or (s["scene"] != prev_scene) \
            or ("environment_anchor" in etype) or ("scene_change" in etype) or ("time_jump" in etype)
        prev_scene = s["scene"]

        # 台词 / 旁白
        utt = split_dialogue(ex.get("dialogue", ""), chars) + split_vo(ex.get("narration_vo", ""))

        # 道具
        prop_ids = re.findall(r"\bP\d+\b", ex.get("prop_anchor", ""))
        prop_names = [props.get(p, p) for p in prop_ids]   # 未知道具锚保留原文（🔴#3）

        # 原文段（covers → 总账）
        covers = re.findall(r"SEG-\d+", ex.get("covers", ""))
        src = " ".join(ledger[c] for c in covers if c in ledger)

        sid = "E%dS%02d" % (episode, s["num"])
        if generation_durations and sid not in generation_durations:
            raise SystemExit("❌ shot_ledger 缺 %s 的生成时长，拒绝编译" % sid)
        out_scenes.append({
            "scene_id": sid,
            "duration_seconds": generation_durations.get(sid, s["duration"]),
            "segment_break": seg_break,
            "characters_in_scene": [chars.get(c, c) for c in s["chars"]
                                    if c.strip() not in ("—", "-", "无")],
            "scenes": ([scenes.get(s["scene"], s["scene"])]
                       if s["scene"] and s["scene"].strip() not in ("—", "-", "无")
                       else []),
            "props": prop_names,
            "scene_description": build_scene_description(s, chars, scenes, props),
            "utterances": utt,
            "source_text": src,
        })
    return {"title": title, "scenes": out_scenes}, (ledger, chars, scenes, props, shots, unmatched)


# --------------------------------------------------------------------------- #
# 对账报告（编译完必须能看出哪里没接上）
# --------------------------------------------------------------------------- #

DURATION_OK = set(range(4, 16))   # 按 get_video_capabilities 实测：本地模型支持 4–15 连续档位


def _unknown_anchors(shots, chars, scenes, props):
    """列出生产稿里引用、但档案锚区没登记的 C/P/S 锚（🔴#3）。"""
    tables = {"C": chars, "P": props, "S": scenes}
    found = []

    def scan(value):
        for kind, num in re.findall(
                r"(?<![A-Za-z0-9])([CPS])(\d+)(?![0-9])", value or ""):
            key = kind + num
            if key not in tables[kind] and key not in found:
                found.append(key)

    for shot in shots:
        scan(shot["scene"])
        for c in shot["chars"]:
            scan(c)
        for value in shot["exec"].values():
            scan(value)
        for value in shot["frames"].values():
            scan(value)
    return sorted(found)


def report(plan, ctx, text):
    ledger, chars, scenes, props, shots, unmatched = ctx
    print("\n" + "=" * 64)
    print("对账报告")
    print("=" * 64)
    print("标题：%s ｜ 镜数：%d ｜ 总时长：%ds"
          % (plan["title"], len(plan["scenes"]),
             sum(s["duration_seconds"] for s in plan["scenes"])))

    if not shots:
        print("❌ 一个逐镜块都没解析到 —— 检查 `### 分镜 NN ｜ …` 那行格式")
        for ln, line in unmatched:
            print("     第 %d 行：%s" % (ln, line))
        return 1

    warn = 0
    silent = 0

    # 🔴#1：源稿里的 `### 分镜` 标题数 vs 实际解析出的镜数（静默丢镜的兜底）
    if unmatched:
        print("  ❌ 有 %d 个 `### 分镜` 标题没被解析（源稿共 %d 个，实际解析 %d 镜）："
              % (len(unmatched), len(unmatched) + len(shots), len(shots)))
        for ln, line in unmatched:
            print("     第 %d 行：%s" % (ln, line))
        warn += 1

    for idx, s in enumerate(plan["scenes"]):
        flag = []
        # 🟡：script_plan 也依赖 exec.light 合成 scene_description，缺了要提示
        if idx >= len(shots) or not shots[idx]["exec"].get("light"):
            flag.append("缺照明（exec.light）")
        if not s["characters_in_scene"]:
            flag.append("无人物")
        if not s["scenes"]:
            flag.append("无场景")
        if not s["source_text"]:
            flag.append("source_text 空（covers 没挂上 SEG）")
        if s["duration_seconds"] not in DURATION_OK:
            flag.append("时长 %ds 非常规档位" % s["duration_seconds"])
        for u in s["utterances"]:
            if u["kind"] == "dialogue" and not u["speaker"]:
                flag.append("台词缺说话人")
        if flag:
            warn += 1
            print("  ⚠️ %s：%s" % (s["scene_id"], "；".join(flag)))
        elif not s["utterances"]:
            silent += 1                      # 纯视觉镜（无台词无旁白）是正常的，不是告警
    if silent:
        print("  ℹ️ %d 个纯视觉镜（无台词也无旁白）：%s"
              % (silent, "、".join(s["scene_id"] for s in plan["scenes"] if not s["utterances"])))

    # 锚没被用上的（可能是打错字，或生产稿里真没出现）
    used_c = {c for s in plan["scenes"] for c in s["characters_in_scene"]}
    used_s = {x for s in plan["scenes"] for x in s["scenes"]}
    unused = [v for v in chars.values() if v not in used_c]
    if unused:
        print("  ℹ️ 档案锚里的人物没出现在任何镜头：%s" % "、".join(unused))
    unused = [v for v in scenes.values() if v not in used_s]
    if unused:
        print("  ℹ️ 档案锚里的场景没出现在任何镜头：%s" % "、".join(unused))

    # 🔴#3：引用了档案锚里不存在的 ID（C9/P9/S9）——保留原文但必须让人看见
    unknown = _unknown_anchors(shots, chars, scenes, props)
    if unknown:
        print("  ⚠️ 未登记的锚（保留原文，未替换成真名）：%s" % "、".join(unknown))
        warn += 1

    # 总账覆盖（有没有 SEG 没被任何镜头 covers）
    covered = set()
    for s in shots:
        covered |= set(re.findall(r"SEG-\d+", s["exec"].get("covers", "")))
    missing = [k for k in ledger if k not in covered]
    if missing:
        print("  ❌ 有 SEG 没被任何镜头 covers（铁律三：全覆盖）：%s" % "、".join(missing))
        warn += 1
    else:
        print("  ✅ 总账 %d 段全部被 covers" % len(ledger))

    print("  %s" % ("✅ 无告警" if not warn else "⚠️ %d 处告警（上面逐条）" % warn))
    # 有标题没解析出来 = 有镜头被丢，按错误退出（不让自动化把它当成功）
    return 1 if unmatched else 0


def main():
    ap = argparse.ArgumentParser(description="v5.2 生产稿 → ArcReel script_plan JSON")
    ap.add_argument("source", help="导演生产稿 .md")
    ap.add_argument("--episode", type=int, required=True, help="集号（scene_id 前缀 E<N>S<NN>）")
    ap.add_argument("--out", help="写 JSON 到哪；不给则只打印不写")
    ap.add_argument("--shot-ledger", help="镜头账本；读取 generation_duration_seconds 作为生成时长")
    ap.add_argument("--dry-run", action="store_true", help="只打对账报告 + 前 2 镜预览")
    args = ap.parse_args()

    if not os.path.isfile(args.source):
        raise SystemExit("❌ 找不到 %s" % args.source)
    generation_durations = None
    if args.shot_ledger:
        ledger = json.load(io.open(args.shot_ledger, encoding="utf-8"))
        generation_durations = {
            s.get("shot_id"): s.get("generation_duration_seconds", s.get("duration_seconds"))
            for s in (ledger.get("shots") or []) if s.get("shot_id")}
    text = _read(args.source)
    plan, ctx = to_script_plan(text, args.episode, generation_durations=generation_durations)

    rc = report(plan, ctx, text)

    if args.dry_run or not args.out:
        print("\n" + "-" * 64)
        for s in plan["scenes"][:2]:
            print(json.dumps(s, ensure_ascii=False, indent=1))
        print("（--dry-run：未写文件）")
        return rc

    if rc:
        print("\n⚠️ 有告警仍写了文件 —— 投递前请先看上面的清单")
    io.open(args.out, "w", encoding="utf-8").write(
        json.dumps(plan, ensure_ascii=False, indent=1))
    print("\n✅ 已写 %s（%d 镜）" % (args.out, len(plan["scenes"])))
    print("   投递三步（open_draft → promote_draft → confirm_script_review）见 "
          "references/free-mode.md §1.1")
    return rc


if __name__ == "__main__":
    sys.exit(main())
