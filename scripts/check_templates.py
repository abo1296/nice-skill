# -*- coding: utf-8 -*-
"""检查导演生产稿是否真正落实了 skill-bridge.md 的模板 A / B / E / G。

用途：本地编译路径（compile_script_plan → compile_prompts）不会自动加载
模板 A–G 的 instructions，所以必须在**编译前**用这个脚本确认每个镜头
的 exec 块真的带上了对应信息。

检查项：
  B  运镜与构图：shot / light（含 K 值）/ first_frame / last_frame
  E  首帧与跨镜：first_frame / last_frame / anchors.consistency
  G  真实尺度：scale 字段（人物与建筑/车辆/门窗同框时必填）
  A  表演：近景/特写/中近景的人物镜头，subject+action+first_frame 里
     至少 2 个可观察身体维度（眼/视线/呼吸/手/肩/下颌/嘴角/重心…）

用法：
    python check_templates.py 生产稿.md
    python check_templates.py 生产稿.md --json
"""
import argparse
import io
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compile_script_plan as csp  # noqa: E402

ACTING_CUES = (
    "眼", "视线", "瞳孔", "眨", "呼吸", "吸气", "呼气", "鼻翼",
    "手", "指尖", "指节", "攥", "肩", "下颌", "嘴角", "重心",
    "姿态", "停一拍", "屏息",
)

#: 近景检查的景别关键字
NEAR_KEYS = ("近景", "特写")

#: 人物只以「远处小像」出现时的标志 —— 这类镜头的主体其实是物件/环境
DISTANT_FIGURE_MARKERS = (
    "身影", "小像", "只占画面", "画面高度", "远景", "画外", "虚焦",
    "画面深处", "背景中", "背景深处",
)
#: 有这些词说明人物有可观察的面部/表演，不能按「远处小像」跳过 A
FACE_CUES = ("眼", "脸", "表情", "嘴角", "瞳孔", "下颌")

#: 没解析到人物锚、却出现人体部位词 → 按「疑似有人物」处理（宁可多查，不许漏）
BODY_PART_HINTS = (
    "手", "掌", "指", "腕", "臂", "肩", "背", "腰", "膝", "腿", "脚", "踝",
    "脸", "眼", "瞳孔", "嘴", "唇", "下颌", "颈", "头部", "头顶", "身体",
    "人影", "身影",
)
#: 含部位字、但不是人体的复合词 —— 先剔掉，免得「手机/把手/镜头/画面」被当成人物
_BODY_FALSE_HINTS = ("手机", "手册", "手电", "把手", "扶手", "手段", "手续",
                     "镜头", "画面", "面条")

#: G 的尺度参照物分类（模板 G 原文：「建筑／车辆／门窗」；楼梯/台阶/道闸归建筑）
_SCALE_CATEGORIES = (
    ("建筑", r"单元楼|楼体|楼层|高楼|楼门|楼宇|门楼|单元门|院墙|台阶|楼梯|电梯|道闸|岗亭|大门"),
    ("车辆", r"轿车|汽车|车辆|卡车|货车|公交|后备箱|车顶|车门|车窗|车身|车灯|车"),
    ("门窗", r"门|窗|阳台"),
)
#: 这些复合词本身是实物，不能被下面的「光/灯」过滤误删
_SCALE_KEEP = ("门楼", "单元门", "防盗门", "卧室门", "房门", "车门", "车窗",
               "门框", "门槛", "窗台", "窗框", "窗户", "阳台")
#: 「东窗晨光」「门缝的光」说的是光，不是物体本身 —— 不据此要求 scale
_LIGHT_ONLY = re.compile(r"(?:楼|门|窗)[^，。；、]{0,4}(?:光|灯|影|线)")


def _has_person(text, chars):
    """文本里是否点名了人物锚（ID 或真名）。"""
    for cid in chars:
        if re.search(r"(?<![A-Za-z0-9])" + re.escape(cid) + r"(?![0-9])", text):
            return True
    return any(name and name in text for name in chars.values())


def _has_body_hint(text):
    """是否有「人体部位」线索（先剔掉手机/把手/镜头这类非人体复合词）。"""
    for word in _BODY_FALSE_HINTS:
        text = text.replace(word, "")
    return any(b in text for b in BODY_PART_HINTS)


def _subject_kind(shot, chars):
    """近景镜头的主体类型：person / suspected / object。

    - 点名人物锚 → person；但人物只是「画面深处/身影/只占画面…」且没有
      任何面部表演描写 → 主体是物件/环境（object）。
    - 没点名人物锚、却出现人体部位词 → suspected（宁可按人物查）。
    - 都没有 → object（纯物件/环境/空镜）。
    """
    ex = shot["exec"]
    text = "；".join(x for x in (
        ex.get("subject", ""), ex.get("action", ""),
        shot["frames"].get("first", "")) if x)
    if _has_person(text, chars):
        distant = any(m in text for m in DISTANT_FIGURE_MARKERS)
        face = any(f in text for f in FACE_CUES)
        return "object" if (distant and not face) else "person"
    if _has_body_hint(text):
        return "suspected"
    return "object"


def _scale_text(shot):
    ex = shot["exec"]
    frames = shot["frames"]
    return "；".join(x for x in (
        ex.get("subject", ""), ex.get("action", ""),
        ex.get("scene_anchor", ""), frames.get("first", ""),
        frames.get("last", "")) if x)


def _scale_categories(shot):
    """画面里出现的尺度参照物类别：建筑 / 车辆 / 门窗（去重保序）。"""
    text = _scale_text(shot)
    kept = {}
    for i, word in enumerate(_SCALE_KEEP):
        ph = "\u0001%d\u0002" % i
        if word in text:
            kept[ph] = word
            text = text.replace(word, ph)
    text = _LIGHT_ONLY.sub("", text)
    for ph, word in kept.items():
        text = text.replace(ph, word)
    return [label for label, pat in _SCALE_CATEGORIES if re.search(pat, text)]


def check_shot(shot, chars=None):
    chars = chars or {}
    ex = shot["exec"]
    frames = shot["frames"]
    num = shot["num"]
    problems = []
    kind = _subject_kind(shot, chars)

    shot_field = (ex.get("shot") or "").strip()
    light = (ex.get("light") or "").strip()
    first = (frames.get("first") or "").strip()
    last = (frames.get("last") or "").strip()
    consistency = (ex.get("anchors.consistency") or "").strip()
    scale = (ex.get("scale") or "").strip()

    # B 运镜与构图
    if not shot_field:
        problems.append("B: 缺 shot（景别/运镜/焦段）")
    if not light:
        problems.append("B: 缺 light")
    elif not re.search(r"\d{3,4}\s*K", light):
        problems.append("B: light 缺色温 K 值")
    if not first:
        problems.append("B/E: 缺 first_frame")
    if not last:
        problems.append("B/E: 缺 last_frame")

    # E 跨镜连续
    if not consistency:
        problems.append("E: 缺 anchors.consistency")

    # G 真实尺度：只有「人物与建筑/车辆/门窗同框」才强制
    scale_cats = _scale_categories(shot)
    scale_text = _scale_text(shot)
    person_for_scale = (_has_person(scale_text, chars)
                        or _has_body_hint(scale_text))
    needs_scale = bool(scale_cats) and person_for_scale
    if needs_scale and not scale:
        problems.append("G: 与%s同框，缺 scale 真实尺度锚点" % "/".join(scale_cats))

    # A 表演（只对人物近景/特写；疑似人物也查，物件/环境主体跳过）
    near = any(k in shot_field for k in NEAR_KEYS)
    subject = (ex.get("subject") or "") + (ex.get("action") or "") + first
    if near and kind != "object":
        cues = sorted({c for c in ACTING_CUES if c in subject})
        if len(cues) < 2:
            problems.append("A: 近景人物镜头只有 %d 个表演维度（%s），至少 2 个"
                            % (len(cues), "、".join(cues) or "无"))

    return {
        "shot": num,
        "title": shot["title"],
        "shot_type": shot_field,
        "subject_kind": kind,
        "acting_cues": sorted({c for c in ACTING_CUES if c in subject}),
        "scale": bool(scale),
        "scale_required": needs_scale,
        "scale_refs": scale_cats,
        "problems": problems,
    }


def audit(text):
    """返回 (rows, unmatched, failed)。供 compile_prompts.py 复用。"""
    shots, unmatched = csp.parse_shots(text)
    chars = csp.parse_anchors(text, "人物档案锚")   # 动态读取，不硬编码角色名
    rows = [check_shot(s, chars) for s in shots]
    failed = [r for r in rows if r["problems"]]
    return rows, unmatched, failed


_KIND_LABEL = {"person": "人物", "suspected": "疑似人物", "object": "物件/环境"}


def format_report(rows, unmatched, failed):
    lines = []
    lines.append("=" * 64)
    lines.append("模板落实检查：A 表演 / B 运镜构图 / E 首帧连续 / G 真实尺度")
    lines.append("=" * 64)
    for r in rows:
        flag = "✅" if not r["problems"] else "❌"
        if r["scale"]:
            scale_label = "有"
        else:
            scale_label = "无（需）" if r.get("scale_required") else "无（不需）"
        lines.append("%s 分镜 %02d  %-26s  %-6s 表演维度=%d  尺度=%s"
                     % (flag, r["shot"], r["shot_type"][:26],
                        _KIND_LABEL.get(r.get("subject_kind"), "?"),
                        len(r["acting_cues"]), scale_label))
        for p in r["problems"]:
            lines.append("     - " + p)
    if unmatched:
        lines.append("⚠️ 无法解析的分镜标题：")
        for line, raw in unmatched:
            lines.append("   L%d %s" % (line, raw))
    lines.append("-" * 64)
    lines.append("结果：%d 镜，%d 镜有问题" % (len(rows), len(failed)))
    return "\n".join(lines)


def _gate_of(problem):
    """从 problem 文本提取门类型：A / B / E / G / B_E。"""
    m = re.match(r"^([ABEG]+)[:：]", problem)
    return m.group(1) if m else "?"


def _log_gates(path, rows):
    """把失败项按门类型追加到 jsonl（vendor/shuohao-skills 的 .gates.jsonl 思路）。"""
    with io.open(path, "a", encoding="utf-8") as f:
        for r in rows:
            for p in r["problems"]:
                f.write(json.dumps({"gate": _gate_of(p), "shot": r["shot"],
                                    "detail": p, "ts": int(time.time())},
                                   ensure_ascii=False) + "\n")


def _stats_gates(path):
    """读 jsonl 汇总：每类门失败次数。返回 (Counter, 总记录数)。"""
    import collections
    cnt = collections.Counter()
    n = 0
    try:
        with io.open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                cnt[rec["gate"]] += 1
                n += 1
    except (IOError, ValueError, KeyError):
        return None, 0
    return cnt, n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--gates-log", help="把失败项按门类型追加到该 jsonl（累积统计用）")
    ap.add_argument("--gates-stats", help="读 jsonl 汇总各门失败次数，不再检查")
    args = ap.parse_args()

    if args.gates_stats:
        cnt, n = _stats_gates(args.gates_stats)
        if cnt is None:
            raise SystemExit("❌ 读不到或空的 gates 日志：%s" % args.gates_stats)
        print("门失败累积统计（共 %d 条记录）：" % n)
        for gate, c in cnt.most_common():
            print("  %-4s %d 次" % (gate, c))
        print("  提示：最常响的 = 模型最常无视的规则（改措辞）；从没响过的 = 可能死门。")
        return

    text = csp._read(args.source)
    rows, unmatched, failed = audit(text)

    if args.gates_log:
        _log_gates(args.gates_log, rows)
        print("已记录 %d 条失败项到 %s" % (
            sum(len(r["problems"]) for r in rows), args.gates_log))

    if args.json:
        print(json.dumps({"shots": rows, "failed": len(failed),
                          "unmatched": unmatched}, ensure_ascii=False, indent=2))
    else:
        print(format_report(rows, unmatched, failed))

    raise SystemExit(1 if (failed or unmatched) else 0)


if __name__ == "__main__":
    main()
