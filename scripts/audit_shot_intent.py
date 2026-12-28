# -*- coding: utf-8 -*-
"""逐镜意图审计（硬闸门）：每个镜头必须回答「导演四问」。

四问：
  1. 戏剧问题：观众这一镜在等什么答案？
  2. 为什么这个机位：这个机位带来的关系/压力是什么？
  3. 变了什么：这一镜结束时，价值/信息/关系至少变一项。
  4. 观众感觉：写到身体层面，而不是只写“紧张/难过”。

用法：
  python audit_shot_intent.py --intents build/shot_intents.json
  python audit_shot_intent.py --intents ... --story build/story_package.json
退出码：有 FAIL → 1；只有 WARN → 0。

格式说明见 references/director-thinking.md。
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict

GENERIC_WHY = ("展示", "交代", "过渡", "好看", "说明", "呈现", "铺垫")
# 模板复读：这些句子在 kongshou 64 镜里成组出现，格式全绿但导演判断为零。
TEMPLATE_WHY = ("留住", "身体反应", "先于台词读出结果")
TEMPLATE_CHANGE = ("场上的主动权换了一边",)
TEMPLATE_QUESTION = ("对方会不会松口",)
SHOT_LANGUAGE = ("景别", "角度", "机位", "距离", "前景", "背景", "轴线",
                 "画外", "特写", "中景", "近景", "全景", "过肩", "俯", "仰",
                 "侧", "镜头", "构图")
MOTION_CHANGE = ("镜头", "推", "拉", "摇", "移", "跟", "环绕", "升起", "落下",
                 "露出", "看清", "发现", "新信息", "光", "声音")
BODY_WORDS = (
    "呼吸", "屏住", "后背", "发紧", "手心", "出汗", "心跳", "喉咙", "发酸",
    "眼眶", "发红", "指尖", "发凉", "胃", "胸口", "发闷", "肩膀", "绷紧",
    "头皮", "发麻", "想替", "想躲", "想喊", "靠近", "后退", "坐直", "放松",
    "手指", "指节", "眉头", "眼睛", "眼神", "目光", "下颌", "牙关", "脊背",
)
NO_CHANGE = {"无", "没有", "无变化", "不变", "同一状态", "保持"}
# 单镜密度：中文口播约 4–5 字/秒；超过 5 字/秒基本念不完，超过 4.5 字/秒就没有表演余量。
MAX_SPEECH_CHARS_PER_SEC = 5.0
WARN_SPEECH_CHARS_PER_SEC = 4.5

# 参考强度分级（v3.6.45）：0 / 1 / ≥3 / ≥8 张参考图。
REFERENCE_LEVELS = {
    "t2v": 0,          # 纯文生视频
    "i2v": 1,          # 首帧驱动
    "multi_ref": 3,    # 角色 + 场景 + 道具
    "heavy": 8,        # 重角色/重场景
}
REFERENCE_ROLES = {"character", "scene", "prop", "product", "keyframe", "video"}
REFERENCE_SOURCES = {
    "character_sheet", "scene_sheet", "prop_sheet", "product_sheet",
    "storyboard", "reference_video", "upload",
}


def _s(v) -> str:
    return (v or "").strip() if isinstance(v, str) else ""


def _norm(v) -> str:
    return re.sub(r"\s+", "", _s(v))


def _report_duplicates(values, label, fails, warns, warn_only=False):
    groups = defaultdict(list)
    for sid, value in values:
        key = _norm(value)
        if len(key) >= 8:
            groups[key].append(sid)
    for key, sids in groups.items():
        if len(sids) < 2:
            continue
        msg = ("%s 在 %d 镜逐字复读（%s）——每镜必须写自己的判断，不能套模板"
               % (label, len(sids), "、".join(sids)))
        (warns if warn_only else fails).append(msg)


def _spoken_chars(text: str) -> int:
    """只数真正要念出来的字：去掉空白、标点、引号和省略号。"""
    return len(re.sub(r"[\s，。、“”‘’；：,.;:!?！？…—\-（）()\[\]【】]", "", text or ""))


def _density(shot: dict, label: str, fails, warns):
    """单镜信息密度：一镜能塞几个信息点、能念多少字。

    这是导演层的责任，不是编剧层的。编剧可以写很多，导演必须决定怎么分镜；
    分镜不够时，唯一正确的做法是加镜头，不是把内容硬塞进一个镜头。
    """
    try:
        duration = int(shot.get("duration_seconds") or 0)
    except (TypeError, ValueError):
        duration = 0
    if duration <= 0:
        warns.append("%s 缺 duration_seconds，无法做单镜密度检查" % label)
        return

    points = shot.get("information_points") or []
    if isinstance(points, list):
        limit = 2 if duration <= 10 else 3
        if len(points) > limit:
            fails.append("%s 单镜塞了 %d 个信息点（%ds 最多 %d 个）—— 应拆镜"
                         % (label, len(points), duration, limit))

    speech = _s(shot.get("speech"))
    if speech:
        chars = _spoken_chars(speech)
        rate = chars / float(duration)
        if rate > MAX_SPEECH_CHARS_PER_SEC:
            fails.append("%s 台词/旁白 %d 字压在 %ds 内（%.1f 字/秒，上限 %.1f）—— 念不完，应拆镜或删句"
                         % (label, chars, duration, rate, MAX_SPEECH_CHARS_PER_SEC))
        elif rate > WARN_SPEECH_CHARS_PER_SEC:
            warns.append("%s 台词密度 %.1f 字/秒（%d 字/%ds），几乎没有表演余量"
                         % (label, rate, chars, duration))


def _prompt_text(prompts, sid):
    """按 shot_id 取提示词；拆分镜（E1S01A/B）回退到基础镜（E1S01）。"""
    if not prompts:
        return ""
    pr = prompts.get(sid)
    if pr is None:
        base = re.sub(r"[A-Z]$", "", sid or "")
        pr = prompts.get(base) or {}
    scene = _s((pr.get("image_prompt") or {}).get("scene"))
    action = _s((pr.get("video_prompt") or {}).get("action"))
    return scene + "\n" + action


def _check_reference_plan(shot, label, fails, warns, strict, prompts):
    """参考强度分级 + 参考清单（v3.6.45）。

    `reference_plan` 结构：
      {"level": "t2v|i2v|multi_ref|heavy",
       "refs": [{"role":"character|scene|prop|product|keyframe|video",
                 "name":"连若若", "source":"character_sheet"}]}
    """
    rp = shot.get("reference_plan")
    if not rp:
        if strict:
            fails.append("%s 缺 reference_plan（新项目必须声明参考强度）" % label)
        else:
            warns.append("%s 缺 reference_plan（旧项目兼容；建议补）" % label)
        return

    if not isinstance(rp, dict):
        fails.append("%s reference_plan 必须是对象" % label)
        return

    level = _s(rp.get("level"))
    if level not in REFERENCE_LEVELS:
        fails.append("%s reference_plan.level=%r 非法，必须是 %s"
                     % (label, level, " / ".join(REFERENCE_LEVELS)))
        return

    refs = rp.get("refs")
    if refs is None:
        refs = []
    if not isinstance(refs, list):
        fails.append("%s reference_plan.refs 必须是数组" % label)
        return

    min_refs = REFERENCE_LEVELS[level]
    if level == "t2v":
        if refs:
            warns.append("%s level=t2v 但有 %d 张参考图——确认是不是该升到 i2v/multi_ref"
                         % (label, len(refs)))
    elif len(refs) < min_refs:
        fails.append("%s level=%s 至少需要 %d 张参考图，当前 %d 张"
                     % (label, level, min_refs, len(refs)))

    names = []
    has_character = False
    for i, r in enumerate(refs, 1):
        if not isinstance(r, dict):
            fails.append("%s reference_plan.refs[%d] 必须是对象" % (label, i))
            continue
        role = _s(r.get("role"))
        name = _s(r.get("name"))
        source = _s(r.get("source"))
        if role not in REFERENCE_ROLES:
            fails.append("%s refs[%d].role=%r 非法，必须是 %s"
                         % (label, i, role, " / ".join(sorted(REFERENCE_ROLES))))
        if not name:
            fails.append("%s refs[%d] 缺 name" % (label, i))
            continue
        if source and source not in REFERENCE_SOURCES:
            fails.append("%s refs[%d].source=%r 非法，必须是 %s"
                         % (label, i, source, " / ".join(sorted(REFERENCE_SOURCES))))
        if role == "character":
            has_character = True
        if role == "video":
            if source != "reference_video":
                fails.append("%s refs[%d] 角色=video 时 source 必须是 reference_video" % (label, i))
        names.append((role, name))

    # 连续性 subjects 里的人物，必须有 character 参考
    subjects = ((shot.get("continuity") or {}).get("subjects") or [])
    if subjects and not has_character:
        fails.append("%s continuity.subjects 有 %d 个人物，但 reference_plan 没有 character 参考"
                     % (label, len(subjects)))

    # 有提示词时，逐条核对参考是否真的写进了提示词
    if prompts is not None:
        text = _prompt_text(prompts, _s(shot.get("shot_id")) or label)
        if not text.strip():
            fails.append("%s 有 reference_plan，但 prompts.json 里没有这一镜" % label)
            return
        for role, name in names:
            if role in ("character", "prop", "product"):
                if ("@[%s]" % name) not in text and name not in text:
                    fails.append("%s 参考 %s《%s》没出现在提示词里" % (label, role, name))
            elif role == "scene":
                if name not in text:
                    warns.append("%s 场景参考《%s》没按名字出现在提示词里（可能用描述代替）"
                                 % (label, name))
            elif role == "keyframe":
                # 首帧图通常不需要名字进正文，只留 WARN
                pass


def _manifest_row(shot, prompt_text):
    rp = shot.get("reference_plan") or {}
    refs = []
    for r in rp.get("refs") or []:
        if not isinstance(r, dict):
            continue
        name = _s(r.get("name"))
        role = _s(r.get("role"))
        refs.append({
            "role": role,
            "name": name,
            "source": _s(r.get("source")),
            "anchor_ok": (("@[%s]" % name) in prompt_text) if name else False,
            "mentioned": bool(name and name in prompt_text),
        })
    return {
        "shot_id": _s(shot.get("shot_id")),
        "level": _s(rp.get("level")),
        "refs": refs,
        "prompt_chars": len(prompt_text or ""),
    }


def _write_manifest(path, manifest):
    if path.lower().endswith(".md"):
        lines = ["# 参考清单\n",
                 "| 镜头 | 强度 | 参考 | 锚点 |", "|---|---|---|---|"]
        for row in manifest["shots"]:
            refs = "；".join(
                "%s:%s%s" % (r["role"], r["name"],
                             "" if r["anchor_ok"] else "（未绑定）")
                for r in row["refs"]) or "—"
            anchor = ("—" if not row["refs"]
                      else ("✅" if all(r["anchor_ok"] for r in row["refs"]) else "⚠️"))
            lines.append("| %s | %s | %s | %s |" % (
                row["shot_id"], row["level"] or "—", refs, anchor))
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    else:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--intents", required=True)
    ap.add_argument("--shot-ledger", default=None,
                    help="可选：镜头账本；用 type 判断动作镜必须 start_pose≠end_pose")
    ap.add_argument("--story", default=None, help="可选：用于检查每个节拍是否都有镜头")
    ap.add_argument("--prompts", default=None,
                    help="可选：核对 reference_plan 的参考是否真的写进提示词")
    ap.add_argument("--strict-reference", action="store_true",
                    help="新项目用：缺 reference_plan 直接 FAIL")
    ap.add_argument("--emit-manifest", default=None,
                    help="输出参考清单（.json 或 .md）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        with open(args.intents, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:  # noqa: BLE001
        print("❌ 读取逐镜意图失败：%s" % exc)
        raise SystemExit(1)

    shots = data.get("shots") or []
    fails, warns = [], []
    if not shots:
        fails.append("shots 为空 —— 没有任何逐镜意图")

    prompts = None
    if args.prompts:
        try:
            with open(args.prompts, encoding="utf-8-sig") as f:
                prompts = json.load(f)
        except Exception as exc:  # noqa: BLE001
            fails.append("读取 prompts 失败，无法核对参考是否进提示词：%s" % exc)

    ledger_by_id = {}
    if args.shot_ledger:
        try:
            with open(args.shot_ledger, encoding="utf-8") as f:
                ledger_by_id = {s.get("shot_id"): s
                                for s in (json.load(f).get("shots") or [])}
        except Exception as exc:  # noqa: BLE001
            fails.append("读取 shot_ledger 失败，无法核对动作是否变化：%s" % exc)

    seen = set()
    beats_seen = set()
    why_values, change_values, question_values, feeling_values = [], [], [], []
    for i, s in enumerate(shots, 1):
        sid = _s(s.get("shot_id")) or "SHOT%d" % i
        label = "%s" % sid
        if sid in seen:
            fails.append("shot_id 重复：%s" % sid)
        seen.add(sid)

        bid = _s(s.get("beat_id"))
        if bid:
            beats_seen.add(bid)
        else:
            fails.append("%s 缺 beat_id（这一镜服务哪个节拍？）" % label)

        if not _s(s.get("pov")):
            fails.append("%s 缺 pov（观众站在谁的眼睛后面？）" % label)

        q = _s(s.get("dramatic_question"))
        if not q:
            fails.append("%s 缺 dramatic_question" % label)
        elif "?" not in q and "？" not in q:
            warns.append("%s dramatic_question 不像一个问题：%s" % (label, q[:30]))

        why = _s(s.get("why_this_shot"))
        if not why:
            fails.append("%s 缺 why_this_shot（为什么用这个机位？）" % label)
        else:
            stripped = why
            for w in GENERIC_WHY:
                stripped = stripped.replace(w, "")
            if len(why) <= 8 or len(stripped) <= 4:
                fails.append("%s why_this_shot 只有泛词（展示/交代/过渡…），没有具体理由：%s"
                             % (label, why[:30]))

        change = _s(s.get("change"))
        if not change:
            fails.append("%s 缺 change（这一镜结束变了什么？）" % label)
        elif change in NO_CHANGE:
            fails.append("%s change 写了「%s」—— 没有变化的镜头应删或合并" % (label, change))

        why_values.append((label, why))
        change_values.append((label, change))
        question_values.append((label, q))
        feeling_values.append((label, _s(s.get("audience_feeling"))))

        if any(w in why for w in TEMPLATE_WHY):
            fails.append("%s why_this_shot 是模板句「%s」—— 写这一镜独有的机位理由"
                         % (label, why[:30]))
        if any(w in change for w in TEMPLATE_CHANGE):
            fails.append("%s change 是模板句「%s」—— 写清开场价值→结尾价值"
                         % (label, change[:30]))
        if any(w in q for w in TEMPLATE_QUESTION):
            fails.append("%s dramatic_question 是模板句「%s」—— 写这一镜具体的悬念"
                         % (label, q[:30]))
        if why and not any(w in why for w in SHOT_LANGUAGE):
            warns.append("%s why_this_shot 没提景别/角度/机位/距离/前景/轴线：%s"
                         % (label, why[:30]))

        points = s.get("information_points") or []
        if points and _norm(change) == _norm(points[0]):
            fails.append("%s change 只是复述信息点「%s」—— 没有价值变化"
                         % (label, points[0]))

        kind = (ledger_by_id.get(sid) or {}).get("type")
        action = (s.get("continuity") or {}).get("action") or {}
        start = _norm(action.get("start_pose"))
        end = _norm(action.get("end_pose"))
        if kind in ("speaker", "reaction", "action") and start and end and start == end:
            fails.append("%s %s 镜 start_pose=end_pose「%s」—— 动作没有发生变化"
                         % (label, kind, start[:30]))
        elif kind in ("insert", "environment") and start and end and start == end:
            if not any(w in change for w in MOTION_CHANGE):
                fails.append("%s %s 镜 start=end，change 也没写运镜/新信息—— 空镜没有动因"
                             % (label, kind))

        feeling = _s(s.get("audience_feeling"))
        if not feeling:
            fails.append("%s 缺 audience_feeling" % label)
        elif len(feeling) < 6:
            warns.append("%s audience_feeling 太短，建议写到身体层面：%s" % (label, feeling))
        elif not any(w in feeling for w in BODY_WORDS):
            warns.append("%s audience_feeling 只有抽象情绪，建议补身体感受：%s"
                         % (label, feeling[:30]))

        _density(s, label, fails, warns)
        _check_reference_plan(s, label, fails, warns, args.strict_reference, prompts)

    _report_duplicates(why_values, "why_this_shot", fails, warns)
    _report_duplicates(change_values, "change", fails, warns)
    _report_duplicates(question_values, "dramatic_question", fails, warns)
    _report_duplicates(feeling_values, "audience_feeling", fails, warns,
                       warn_only=True)

    if args.emit_manifest:
        manifest = {"intents": args.intents, "shots": []}
        for i, s in enumerate(shots, 1):
            sid = _s(s.get("shot_id")) or "SHOT%d" % i
            manifest["shots"].append(_manifest_row(s, _prompt_text(prompts, sid)))
        _write_manifest(args.emit_manifest, manifest)
        warns.append("参考清单已写：%s" % args.emit_manifest)

    if args.story:
        try:
            with open(args.story, encoding="utf-8") as f:
                story = json.load(f)
            beat_ids = {
                _s(b.get("id")) or "B%d" % i
                for i, b in enumerate(story.get("beats") or [], 1)
            }
            missing = beat_ids - beats_seen
            if missing:
                warns.append("这些节拍没有任何镜头意图：%s" % "、".join(sorted(missing)))
            for bid in beats_seen - beat_ids:
                fails.append("镜头指向不存在的节拍：%s" % bid)
        except Exception as exc:  # noqa: BLE001
            fails.append("读取故事包失败，无法核对节拍覆盖：%s" % exc)

    payload = {"shots": len(shots), "fails": fails, "warns": warns}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("逐镜意图审计")
        print("=" * 64)
        print("镜头：%d 个" % len(shots))
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 64)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
