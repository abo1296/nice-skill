# -*- coding: utf-8 -*-
"""H3 提示词契约检查（v3.6.90）。

目的：把“提示词该长什么样”变成生成前可执行的检查，而不是等 63 分钟出片后才发现。

三类检查：
  1. 必需块：结尾必须有冻结的负向句（画面中不出现任何文字…所有牌子必须是空白木板…）。
  2. 禁止项：花括号台词 / <d>/(Sx) / 负向句里逐个点名“垃圾桶/墙面/门牌/包装”。
  3. 说话人绑定：每条「X 说/问：」台词，同一窗口内出现的其他角色必须被点名
     「不说话 / 嘴唇闭合 / 侧身 / 背对 / 说完」；否则 FAIL。
     多角色 unit 没有镜头指向（正对镜头/镜头对着/近景/特写）→ WARN。

用法：
  python audit_h3_prompt.py --project <项目目录>
  python audit_h3_prompt.py --project <项目目录> --text "临时提示词正文"
退出码：有 FAIL → 1。
"""
from __future__ import annotations

import argparse
import json
import os
import re

CUE_RE = re.compile(r"(说|问|喊|答|道)\s*[：:]")
SILENCE_RE = re.compile(
    r"不说话|嘴唇闭合|嘴唇始终闭合|闭上嘴|闭嘴|侧身|背对|出画|转过身|转过脸|转过头|说完"
    r"|silent|silently|lips closed|not speaking|does not speak|stays quiet|turns away"
    r"|in profile|no dialogue", re.I)
CAMERA_RE = re.compile(
    r"正对镜头|镜头对着|镜头始终对着|近景|特写|面向镜头"
    r"|close-up|medium shot|wide shot|insert shot|tight shot|two-shot"
    r"|the camera (?:is )?on|focus on|dolly-in|dolly in|push-in|push in|orbit|continuous take", re.I)
# ArcReel 原生台词记号：@[角色]{台词}。脚本里**允许**——ArcReel 的
# _render_segment_two 会自己重组成 `<角色>说 {台词}`（实测 2026-10-24），
# 千万不要在脚本里手写「说」字：text_parser 只认「mention 紧贴花括号」，
# 中间多了「说」反而不被识别成台词。
NATIVE_MARK_RE = re.compile(r"@\[(?P<name>[^\]]+)\]\s*[：:]?\s*\{(?P<text>[^}]*)\}")
BARE_BRACE_RE = re.compile(r"[{}]")
SUBTITLE_TAG_RE = re.compile(r"<d>|</d>|\(S\d+\)", re.I)
SURFACE_WORDS = ("垃圾桶", "墙面", "门牌", "包装")
# 正向提示词里点名“文字/字幕”会反向诱导模型烧字（WanGP issue #1631 实测：
# “naming the concept primes the model to draw it”）。硬约束改为“不写这些词”。
TEXT_PRIMING_WORDS = ("文字", "字幕", "可读标识", "招牌", "菜单", "价目表", "横幅")
FROZEN_REF = "只参考图片里的人物长相"
FROZEN_FIRST = "视频第一帧就是实拍画面"
TAIL_MARK = "只参考图片里的人物长相"
SENT_SPLIT_RE = re.compile(r"(?<=[。！？.!?])")

# v3.6.99 契约升级：镜头时间码、CAST speaker ID、跨镜 <scenetrans>
MARK_RE = re.compile(r"【镜头\s*(\d+)(?:\s*[|｜]\s*([0-9.]+))?\s*】")
CAST_LINE_RE = re.compile(r"^CAST\s*:\s*(.+)$", re.MULTILINE)
CAST_ITEM_RE = re.compile(r"@\[([^\]]+)\]\s*=\s*\(S(\d+)\)")
SPEECH_RE = re.compile(r"@\[([^\]]+)\]\{([^}]*)\}")
CAMERA_TAG_RE = re.compile(r"^\s*\[([^\]]+)\]")
SHOT_SIZE_WORDS = ("wide", "medium", "close", "extreme", "insert", "two-shot",
                   "over-the-shoulder", "full", "aerial", "top-down", "macro",
                   "全景", "中景", "近景", "特写", "过肩", "俯拍", "仰拍", "插入")
MOVEMENT_WORDS = ("pan", "tilt", "dolly", "push", "pull", "zoom", "orbit", "track",
                  "follow", "handheld", "static", "fixed", "crane", "steadicam",
                  "摇", "移", "推", "拉", "环绕", "跟", "手持", "固定", "升降")


def _load(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def _characters(project):
    """project.json 的 characters 既可能是 {name: {...}} 也可能是 [{name: ...}]。"""
    pj = _load(os.path.join(project, "project.json"))
    chars = pj.get("characters") or {}
    if isinstance(chars, dict):
        names = [str(k) for k in chars]
    else:
        names = [str(c.get("name") or "") if isinstance(c, dict) else str(c) for c in chars]
    return [n for n in names if n]


def _units(project, script_name="episode_1.json"):
    script = _load(os.path.join(project, "scripts", script_name))
    return script.get("video_units") or []


def _split_body(text):
    idx = text.find(TAIL_MARK)
    if idx >= 0:
        return text[:idx], text[idx:]
    return text, ""


OBJECT_MARKERS = ("看向", "看着", "对着", "朝向", "冲着", "跟", "和", "与", "对")


def _is_object(head, idx):
    """名字前面是「看向/对着/跟」等 → 是宾语，不是说话人。"""
    prefix = head[max(0, idx - 3):idx]
    return any(prefix.endswith(m) for m in OBJECT_MARKERS)


def _speaker_of(sentence, names):
    """取冒号前离冒号最近的“主语”角色名（跳过 看向/对着 后面的宾语）。"""
    cues = list(CUE_RE.finditer(sentence))
    if not cues:
        return None
    cue = cues[-1]
    head = sentence[:cue.start()]
    best, pos = None, -1
    for name in names:
        start = 0
        while True:
            i = head.find(name, start)
            if i < 0:
                break
            if not _is_object(head, i) and i > pos:
                best, pos = name, i
            start = i + 1
    return best


def _shot_lines(body):
    """按【镜头N|时长】把正文切成 (序号, 时长, 本镜文本)；没有标记返回 []。"""
    marks = list(MARK_RE.finditer(body))
    if not marks:
        return []
    out = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(body)
        dur = float(m.group(2)) if m.group(2) else None
        out.append((int(m.group(1)), dur, body[m.end():end]))
    return out


def _check_structure(body, duration):
    """镜头时间码 + CAST + 每镜运镜。返回 (fails, warns, shot_count)。"""
    fails, warns = [], []
    shots = _shot_lines(body)
    if not shots:
        warns.append("没有【镜头N】结构（旧散文），不校验分镜时间码")
        return fails, warns, 0

    nums = [n for n, _d, _s in shots]
    if nums != list(range(1, len(nums) + 1)):
        fails.append("镜头序号不连续：%s" % nums)
    missing = [n for n, d, _s in shots if d is None]
    if missing:
        fails.append("镜头 %s 缺少时长（应写成【镜头N|秒数】）" % missing)
    if duration and all(d is not None for _n, d, _s in shots):
        total = sum(d for _n, d, _s in shots)
        if abs(total - duration) > 0.6:
            warns.append("镜头时长合计 %.1fs 与 unit 时长 %ss 不一致" % (total, duration))

    for num, _d, seg in shots:
        first = seg.strip().replace("<scenetrans>", "").strip()
        if not first.startswith("["):
            fails.append("第 %d 镜开头没有镜头标签［景别/机位/运镜］" % num)
            continue
        # 镜头标签里可能嵌着 @[角色]，不能用正则找闭合方括号；只看标签覆盖的一段。
        head = first[:240].lower()
        if not any(w in head for w in SHOT_SIZE_WORDS + ("continuous take",)):
            fails.append("第 %d 镜的镜头标签缺景别（wide/medium/close-up/insert…）" % num)
        if not any(w in head for w in MOVEMENT_WORDS):
            fails.append("第 %d 镜的镜头标签缺运镜或明确 static（不要只写景别）" % num)

    speakers = [m.group(1) for m in SPEECH_RE.finditer(body)]
    cast_line = CAST_LINE_RE.search(body)
    if speakers:
        if not cast_line:
            fails.append("有台词但缺 CAST 行：speaker ID 会按“谁先说话”临时分配，跨镜不稳定")
        else:
            items = CAST_ITEM_RE.findall(cast_line.group(1))
            cast_names = [n for n, _sid in items]
            sids = [int(sid) for _n, sid in items]
            dup = sorted({n for n in cast_names if cast_names.count(n) > 1})
            if dup:
                fails.append("CAST 里角色重复：%s" % "、".join(dup))
            if len(set(sids)) != len(sids):
                fails.append("CAST 里 (Sx) 编号重复：%s" % sids)
            if speakers and sids and sorted(sids) != list(range(1, len(sids) + 1)):
                warns.append("CAST 的 (Sx) 不是从 S1 连续编号：%s" % sids)
            absent = sorted({s for s in speakers if s not in cast_names})
            if absent:
                fails.append("这些说话人不在 CAST 里：%s" % "、".join(absent))
            unused = sorted({n for n in cast_names if n not in speakers})
            if unused:
                fails.append("CAST 里有角色没说话：%s（要么删，要么把台词补上）" % "、".join(unused))
            for name in cast_names:
                if "@[%s]" % name not in body:
                    fails.append("CAST 角色 %s 在正文里没有 @[%s] 引用" % (name, name))
    return fails, warns, len(shots)


NORM_RE = re.compile(r"[\s，。！？；：、…—,.!?;:\"'“”‘’（）()《》【】\[\]-]+")


def _norm_text(value):
    return NORM_RE.sub("", str(value or ""))


def _check_design(text, design_unit, uid):
    """正文与镜头表的对齐：镜头数一致、台词内容一致。

    镜头表的 shots[] 是分镜的真相源；正文被人手改过之后很容易和它悄悄分叉
    （少一镜、多一句、说话人换了），这里在生成前抓出来。
    """
    fails, warns = [], []
    shots = (design_unit or {}).get("shots") or []
    if not shots:
        return fails, warns
    marks = list(MARK_RE.finditer(_split_body(text)[0]))
    if not marks:
        # 旧散文 unit：还没按镜头表编译。不是“已对齐”，也不该假装通过。
        warns.append("正文没有【镜头N】，镜头表 %s 的 %d 个 shot 尚未编译进正文"
                     % (uid, len(shots)))
        return fails, warns
    if len(marks) != len(shots):
        fails.append("正文有 %d 个【镜头N】，镜头表 %s 有 %d 个 shot"
                     % (len(marks), uid, len(shots)))
    design_lines = []
    for shot in shots:
        for item in shot.get("dialogue") or []:
            design_lines.append(str(item.get("line") or ""))
    script_lines = [m.group(2) for m in SPEECH_RE.finditer(text)]
    if _norm_text("".join(design_lines)) != _norm_text("".join(script_lines)):
        fails.append("正文台词与镜头表不一致（镜头表 %d 句 / 正文 %d 段）"
                     % (len(design_lines), len(script_lines)))
    return fails, warns


def _check_unit(uid, text, names, duration=None):
    fails, warns = [], []
    body, tail = _split_body(text)
    sf, sw, _shots = _check_structure(body, duration)
    fails.extend(sf)
    warns.extend(sw)

    analysis = NATIVE_MARK_RE.sub(
        lambda m: "%s说：%s" % (m.group("name"), m.group("text")), body)
    if BARE_BRACE_RE.search(analysis):
        fails.append("出现裸花括号记号（{台词}），H3 会烧字幕；无归属旁白不要进视频正文")
    # CAST 行里的 (Sx) 是给 shim 的 speaker ID，会在这里被消费掉，不算烧字幕风险。
    without_cast = CAST_LINE_RE.sub("", text)
    if re.search(r"<d>|</d>", without_cast) or re.search(r"\(S\d+\)", without_cast):
        fails.append("出现 <d>/(Sx) 标签，H3 会烧字幕")
    if FROZEN_REF not in tail or FROZEN_FIRST not in tail:
        fails.append("结尾缺少冻结句（只参考图片里的人物长相…视频第一帧就是实拍画面）")
    priming = [w for w in TEXT_PRIMING_WORDS if w in tail]
    if priming:
        fails.append("正向提示词点名了文字类概念（%s）：实测会反向诱导烧字；"
                     "删掉这些词，只留「只参考…第一帧就是实拍画面」" % "、".join(priming))
    hits = [w for w in SURFACE_WORDS if w in tail]
    if len(hits) >= 2 and re.search(r"无字|纯色|不得出现", tail):
        fails.append("负向句逐个点名带字表面（%s）并要求无字，实测会诱导整条片烧字幕" % "、".join(hits))

    present = [n for n in names if n in analysis]
    for name in present:
        if "@[%s]" % name not in body:
            fails.append("%s 出现在正文里，但没有 @[%s] 引用；参考图不会挂上，模型会自己编人"
                         "或复制成同一个人" % (name, name))
    if len(present) >= 2 and not CAMERA_RE.search(body):
        warns.append("多角色 unit 没有镜头指向（正对镜头/近景/特写），口型容易落到错的人")

    shots = _shot_lines(body)
    line_count = 0
    if shots:
        # 有【镜头N】时按“镜”检查：同镜里会开口的人不算听众，
        # 避免把下一镜的镜头句算到上一句台词头上（真实误报过）。
        for _num, _dur, seg in shots:
            seg_analysis = NATIVE_MARK_RE.sub(
                lambda m: "%s说：%s" % (m.group("name"), m.group("text")), seg)
            sentences = [s for s in SENT_SPLIT_RE.split(seg_analysis) if s.strip()]
            shot_speakers = {sp for sp in (_speaker_of(s, names) for s in sentences) if sp}
            camera_sentences = [s for s in sentences
                                if CAMERA_RE.search(s) and not CUE_RE.search(s)]
            for sentence in sentences:
                speaker = _speaker_of(sentence, names)
                if not speaker:
                    continue
                line_count += 1
                listeners = [n for n in present if n != speaker and n not in shot_speakers]
                for s in camera_sentences:
                    cam_others = [n for n in listeners if n in s]
                    if cam_others and not SILENCE_RE.search(seg_analysis):
                        fails.append("第 %d 句「%s」：镜头句点了 %s，但没写谁在闭嘴"
                                     % (line_count, speaker, "、".join(cam_others)))
                for other in [n for n in listeners if n in sentence]:
                    if not _silent_near(seg_analysis, other):
                        fails.append("第 %d 句「%s」：画面里有 %s，但没点名他不说话（缺 不说话/嘴唇闭合/侧身/背对）"
                                     % (line_count, speaker, other))
        return fails, warns, line_count

    # 旧散文：没有镜标记，只能用句子窗口近似。
    sentences = [s for s in SENT_SPLIT_RE.split(analysis) if s.strip()]
    for i, sentence in enumerate(sentences):
        speaker = _speaker_of(sentence, names)
        if not speaker:
            continue
        line_count += 1
        window = "".join(sentences[max(0, i - 1):i + 3])
        co_mentioned = [n for n in present if n != speaker and n in sentence]
        camera_sentences = [s for s in sentences[max(0, i - 1):i + 3]
                            if CAMERA_RE.search(s) and not CUE_RE.search(s)]
        for s in camera_sentences:
            cam_others = [n for n in present if n != speaker and n in s]
            if cam_others and not SILENCE_RE.search(window):
                fails.append("第 %d 句「%s」：镜头句点了 %s，但没写谁在闭嘴"
                             % (line_count, speaker, "、".join(cam_others)))
        for other in co_mentioned:
            if not _silent_near(window, other):
                fails.append("第 %d 句「%s」：画面里有 %s，但没点名他不说话（缺 不说话/嘴唇闭合/侧身/背对）"
                             % (line_count, speaker, other))
    return fails, warns, line_count


def _silent_near(window, name):
    """角色名之后 80 字内出现静默标记，或标记句里带该角色名。"""
    for m in re.finditer(re.escape(name), window):
        seg = window[m.end():m.end() + 80]
        if SILENCE_RE.search(seg):
            return True
    for m in SILENCE_RE.finditer(window):
        seg = window[max(0, m.start() - 24):m.start()]
        if name in seg:
            return True
    return False


def check_project(project, script="episode_1.json", units=None, design=None):
    """给 run_videos 等调用方用：返回 (items, fails)。project 传项目根目录。

    ``design`` 传镜头表路径时，同时核对正文与镜头表有没有分叉。
    """
    names = _characters(project)
    data = _units(project, script)
    if units:
        wanted = {str(u) for u in units}
        data = [u for u in data if str(u.get("unit_id")) in wanted]
    design_by_id = {}
    if design and os.path.isfile(design):
        for item in _load(design).get("units") or []:
            design_by_id[item.get("unit_id")] = item
    items, fails = {}, []
    for idx, unit in enumerate(data, 1):
        uid = unit.get("unit_id") or "E1U%02d" % idx
        text = str(unit.get("text") or "")
        f, w, n = _check_unit(uid, text, names, unit.get("duration_seconds"))
        if uid in design_by_id:
            df, dw = _check_design(text, design_by_id[uid], uid)
            f.extend(df)
            w.extend(dw)
        items[uid] = {"fails": f, "warns": w, "dialogue_lines": n}
        fails.extend("%s：%s" % (uid, x) for x in f)
    return items, fails


# --------------------------------------------------------------------------- #
# 渲染后检查：把 ArcReel 三段论 + shim 六段式都跑一遍，查真正下发给 H3 的文本
# --------------------------------------------------------------------------- #

def _load_shim(path=None):
    import importlib.util
    path = path or os.environ.get("SHIM_PATH") or os.path.join(os.environ.get("SHIM_DIR", os.path.join(os.path.expanduser("~"), "arcreel-h3-shim")), "shim.py")
    if not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location("arcreel_h3_shim", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _arc_style_prompt(text):
    """模拟 ArcReel 真机渲染：第一段 <X>@图片N 绑定 + 第二段 @[X]{台词} → <X>说 {台词}。"""
    body, _tail = _split_body(text)
    seen = []
    for m in re.finditer(r"@\[([^\]]+)\]", body):
        name = m.group(1)
        if name not in seen:
            seen.append(name)
    bindings = "、".join("<%s>@图片%d" % (n, i) for i, n in enumerate(seen, 1))
    body = SPEECH_RE.sub(lambda m: "<%s>说 {%s}" % (m.group(1), m.group(2)), body)
    body = re.sub(r"@\[([^\]]+)\]", r"<\1>", body)
    return (bindings + "。\n" if bindings else "") + body


SHOT_LABEL_RE = re.compile(r"\[Shot (\d+)\](?:\s*At\s+(\d{2}):(\d{2})\.(\d{3}))?")
D_TAG_RE = re.compile(r"<d>([^<]*)</d>")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
SUBJ_SAYS_RE = re.compile(r"<Subject (\d+)>\s*\(S(\d+)\)\s*says\s*<d>")


def _check_rendered(text, shim):
    """检查真正下发给 H3 的六段式文本。返回 fails 列表。"""
    fails = []
    raw = _arc_style_prompt(text)
    out = shim.render_official_ref(raw)

    # 1) <d> 必须成对、里面的内容只能是台词
    if out.count("<d>") != out.count("</d>"):
        fails.append("渲染后 <d> 标签不成对")
    for line in out.split("\n"):
        stripped = D_TAG_RE.sub("", line)
        if CJK_RE.search(stripped):
            fails.append("渲染后 <d> 外仍残留中文：%s" % stripped.strip()[:60])
            break

    # 2) [Shot N] 必须递增、后续镜必须带 At MM:SS.mmm
    desc = out.split("detailed_description:")[-1]
    desc = desc.split("overall_soundscape:")[0]
    labels = SHOT_LABEL_RE.findall(desc)
    nums = [int(n) for n, _m, _s, _ms in labels]
    if nums != list(range(1, len(nums) + 1)):
        fails.append("渲染后镜头号不连续：%s" % nums)
    prev = -1.0
    for n, mm, ss, ms in labels:
        if not mm:
            if int(n) > 1:
                fails.append("第 %s 镜缺 At MM:SS.mmm 时间码" % n)
            continue
        t = int(mm) * 60 + int(ss) + int(ms) / 1000.0
        if t <= prev:
            fails.append("第 %s 镜时间码没有递增（%.3fs）" % (n, t))
        prev = t

    # 3) speaker ID 稳定：一个 <Subject N> 只能有一个 (Sx)
    pairs = SUBJ_SAYS_RE.findall(out)
    by_subj = {}
    for subj, sid in pairs:
        by_subj.setdefault(subj, set()).add(sid)
    for subj, sids in by_subj.items():
        if len(sids) > 1:
            fails.append("<Subject %s> 在渲染后出现多个 speaker ID：%s" % (subj, sorted(sids)))

    # 4) 每镜必须有镜头语言
    lines = [x for x in out.split("\n") if x.startswith("[Shot ")]
    for line in lines:
        head = line.split("]")[0]
        body = line[len(head) + 1:]
        body = body.split("says")[0].lower()
        if not any(w in body for w in SHOT_SIZE_WORDS + MOVEMENT_WORDS):
            fails.append("%s 缺景别/运镜描述" % head.strip("[]"))
    return fails


def main():
    ap = argparse.ArgumentParser(description="H3 提示词契约检查")
    ap.add_argument("--project", required=True)
    ap.add_argument("--text", default=None, help="只检查这段正文（自测用）")
    ap.add_argument("--units", default=None, help="只查这些 unit，逗号分隔")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--rendered", action="store_true",
                    help="再跑一遍 ArcReel 三段论 + shim 六段式，检查真正下发的文本")
    ap.add_argument("--shim", default=None,
                    help="shim.py 路径（默认读 SHIM_PATH，再退化到本机安装路径）")
    ap.add_argument("--design", default=None,
                    help="镜头表 JSON（如 build/shot_design_v2.json），核对正文是否与它分叉")
    args = ap.parse_args()

    names = _characters(args.project)
    if args.text:
        units = [{"unit_id": "TEXT", "text": args.text}]
    else:
        units = _units(args.project)
        if args.units:
            wanted = {x.strip() for x in args.units.split(",") if x.strip()}
            units = [u for u in units if str(u.get("unit_id")) in wanted]

    design_by_id = {}
    if args.design:
        if not os.path.isfile(args.design):
            raise SystemExit("design not found: " + args.design)
        for item in _load(args.design).get("units") or []:
            design_by_id[item.get("unit_id")] = item

    shim = _load_shim(args.shim) if args.rendered else None
    if args.rendered and shim is None:
        print("⚠️  找不到 shim.py（用 SHIM_PATH 指定），跳过渲染后检查")

    items, fails = {}, []
    for idx, unit in enumerate(units, 1):
        uid = unit.get("unit_id") or "E1U%02d" % idx
        text = str(unit.get("text") or "")
        f, w, n = _check_unit(uid, text, names, unit.get("duration_seconds"))
        if uid in design_by_id:
            df, dw = _check_design(text, design_by_id[uid], uid)
            f.extend(df)
            w.extend(dw)
        if shim is not None:
            rf = _check_rendered(text, shim)
            f.extend(rf)
            items[uid] = {"fails": f, "warns": w, "dialogue_lines": n,
                          "rendered_fails": rf}
        else:
            items[uid] = {"fails": f, "warns": w, "dialogue_lines": n}
        fails.extend("%s：%s" % (uid, x) for x in f)

    payload = {"project": args.project, "characters": names,
               "items": items, "fails": fails}
    out = args.out or os.path.join(args.project, "build", "h3_prompt_report.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("H3 提示词契约检查")
        print("=" * 64)
        for uid, r in items.items():
            print("  %-8s lines=%-2d %s" % (uid, r["dialogue_lines"],
                                            "FAIL" if r["fails"] else "PASS"))
            for x in r["fails"]:
                print("      ❌", x)
            for x in r["warns"]:
                print("      ⚠️", x)
        print("结果：%d FAIL" % len(fails))
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
