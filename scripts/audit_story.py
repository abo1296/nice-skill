# -*- coding: utf-8 -*-
"""故事引擎审计（硬闸门）：故事圣经 / 节拍价值变化 / 主角主动 / 因果 / 反派 / 设置回收。

用途：在进入导演层与编译之前跑。故事不成立时，后面的镜头再漂亮也是废片。

用法：
  python audit_story.py --story build/story_package.json --target 120
  python audit_story.py --story ... --json
退出码：有 FAIL → 1；只有 WARN → 0。

格式说明见 references/story-engine.md。
"""
from __future__ import annotations

import argparse
import json
import math
import re

# 可观察动作动词（用于判断“主动动作”是否只是情绪句）。命中一个即可，不要求完整语法。
ACTION_VERBS = (
    "走", "跑", "拿", "放", "推", "拉", "打", "说", "问", "答", "看", "转",
    "坐", "站", "翻", "递", "抢", "藏", "撕", "按", "关", "开", "追", "拦",
    "挡", "抱", "扔", "签", "指", "拨", "删", "改", "换", "锁", "敲", "踢",
    "跪", "爬", "冲", "退", "躲", "笑", "哭", "抓", "握", "扯", "掀", "倒",
    "塞", "抽", "按", "挂", "贴", "砸", "踩", "挡", "堵", "追", "救", "骗",
)
EMOTION_ONLY_RE = re.compile(r"^\s*(她|他|我)?\s*(感到|觉得|内心|心里|十分|非常|很|特别)")
CAUSAL_MARKERS = ("因为", "所以", "导致", "迫使", "于是", "因此", "结果", "才")
INVALID_CHANNELS = {"screen", "ui", "text_on_screen", "屏幕", "界面", "屏幕上"}
VALID_CHANNELS = {"dialogue", "voiceover", "visible_object", "action", "sound"}


def _s(value) -> str:
    return (value or "").strip() if isinstance(value, str) else ""


def _has_verb(text: str) -> bool:
    return any(v in text for v in ACTION_VERBS)


def _causal(text: str) -> bool:
    return any(m in text for m in CAUSAL_MARKERS)


def check_bible(data):
    fails, warns = [], []
    for key in ("title", "logline", "theme", "stakes", "series_engine"):
        value = data.get(key)
        if isinstance(value, dict):
            if not any(_s(v) for v in value.values() if not isinstance(v, dict)):
                fails.append("故事圣经缺字段：%s" % key)
        elif not _s(value):
            fails.append("故事圣经缺字段：%s" % key)
    p = data.get("protagonist") or {}
    for key in ("name", "want", "need", "lie", "wound"):
        if not _s(p.get(key)):
            fails.append("protagonist 缺字段：%s" % key)
    if _s(p.get("want")) and _s(p.get("want")) == _s(p.get("need")):
        fails.append("protagonist.want 与 need 相同 —— 外部目标与内在成长必须不同")
    a = data.get("antagonist") or {}
    for key in ("name", "want"):
        if not _s(a.get(key)):
            fails.append("antagonist 缺字段：%s" % key)
    plan = a.get("plan")
    if not isinstance(plan, list) or len(plan) < 2:
        fails.append("antagonist.plan 至少要有 2 步（反派不能只是‘坏人’）")
    return fails, warns


def check_beats(data, target):
    fails, warns = [], []
    beats = data.get("beats") or []
    if len(beats) < 4:
        fails.append("节拍数 %d 太少（至少 4；90–180 秒建议 6–12）" % len(beats))
    elif not 6 <= len(beats) <= 12:
        warns.append("节拍数 %d 不在 6–12（短剧建议区间）" % len(beats))

    ids = set()
    total = 0
    antagonist_actions = 0
    new_info = 0
    agency = 0
    for i, b in enumerate(beats, 1):
        bid = _s(b.get("id")) or "B%d" % i
        if bid in ids:
            fails.append("节拍 id 重复：%s" % bid)
        ids.add(bid)
        label = "%s %s" % (bid, _s(b.get("name")) or "")

        vf, vt = _s(b.get("value_from")), _s(b.get("value_to"))
        if not vf or not vt:
            fails.append("%s 缺 value_from/value_to" % label)
        elif vf == vt:
            fails.append("%s 价值没有变化（%s → %s）—— 无转折的节拍应删/合并" % (label, vf, vt))

        action = _s(b.get("protagonist_action"))
        if not action:
            fails.append("%s 缺 protagonist_action（主角必须主动做点什么）" % label)
        else:
            agency += 1
            if EMOTION_ONLY_RE.match(action):
                fails.append("%s protagonist_action 是情绪句，不是动作句：%s" % (label, action[:30]))
            elif not _has_verb(action):
                warns.append("%s protagonist_action 没看到明确动作动词，请确认：%s" % (label, action[:30]))

        cause = _s(b.get("cause"))
        if not cause:
            fails.append("%s 缺 cause（要写清‘因为…所以…’）" % label)
        elif not _causal(cause):
            fails.append("%s cause 没有因果标记（因为/所以/导致/迫使/于是/因此）：%s"
                         % (label, cause[:40]))

        aa = _s(b.get("antagonist_action"))
        if aa:
            antagonist_actions += 1

        if _s(b.get("new_information")):
            new_info += 1
        else:
            warns.append("%s 没有 new_information（观众这一拍知道了什么？）" % label)

        if not _s(b.get("exit_hook")):
            fails.append("%s 缺 exit_hook（这一拍结束，观众为什么继续看？）" % label)

        try:
            d = int(b.get("duration_seconds") or 0)
        except (TypeError, ValueError):
            d = 0
        if d <= 0:
            fails.append("%s duration_seconds 必须为正整数" % label)
        total += d

    n = max(1, len(beats))
    min_antagonist = max(2, math.ceil(n * 0.4))
    if antagonist_actions < min_antagonist:
        fails.append("反派只在 %d 拍有动作，至少需要 %d 拍（%d%%）"
                     % (antagonist_actions, min_antagonist, 40))
    if new_info < math.ceil(n * 0.7):
        warns.append("只有 %d/%d 拍有新信息（建议 ≥70%%）" % (new_info, n))
    if agency < n:
        warns.append("主角主动动作覆盖 %d/%d 拍（建议每拍都有主动选择）" % (agency, n))

    if target and total:
        diff = abs(total - target)
        if diff > target * 0.15:
            fails.append("节拍总时长 %ss，与目标 %ss 偏差超过 15%%" % (total, target))
        elif total != target:
            warns.append("节拍总时长 %ss，目标 %ss（在 ±15%% 内）" % (total, target))
    return fails, warns, total, ids


def check_setups(data, beat_ids):
    fails, warns = [], []
    ledger = data.get("setup_payoff") or []
    ledger_ids = set()
    paid = set()
    for item in ledger:
        sid = _s(item.get("id"))
        if not sid:
            fails.append("setup_payoff 有条目缺 id")
            continue
        if sid in ledger_ids:
            fails.append("setup_payoff id 重复：%s" % sid)
        ledger_ids.add(sid)
        pb = _s(item.get("payoff_beat"))
        if item.get("series_arc"):
            paid.add(sid)
            continue
        if not pb:
            fails.append("设置「%s」既没有 payoff_beat，也没标 series_arc" % sid)
            continue
        if beat_ids and pb not in beat_ids:
            fails.append("设置「%s」的 payoff_beat=%s 不存在" % (sid, pb))
        else:
            paid.add(sid)

    # 节拍里声明的 setup 必须进台账
    for i, b in enumerate(data.get("beats") or [], 1):
        bid = _s(b.get("id")) or "B%d" % i
        for sid in (b.get("setup") or []):
            sid = _s(sid)
            if sid and sid not in ledger_ids:
                warns.append("节拍 %s 埋了「%s」，但台账里没有登记" % (bid, sid))
        for pid in (b.get("payoff") or []):
            pid = _s(pid)
            if pid and pid not in paid:
                warns.append("节拍 %s 回收了「%s」，但它没有被标记为已回收" % (bid, pid))
    if ledger and len(paid) < len(ledger):
        fails.append("有 %d 个设置没有回收（台账 %d 条，已回收 %d 条）"
                     % (len(ledger) - len(paid), len(ledger), len(paid)))
    return fails, warns


V2_STEPS = (
    "weakness_need", "desire", "opponent", "plan",
    "confrontation", "self_revelation", "new_equilibrium",
)
V2_ENGINE = ("concept", "conflict", "theme", "story_pattern", "springboard")
V2_HOOK = ("expectation", "mechanism", "shootable_break", "next_response")
SHORT_DRAMA_BOOLS = ("power_order_established", "protagonist_seen",
                     "strength_has_visible_cost", "romance_tested_by_cost")


def check_v2(data, beat_ids, target):
    """故事引擎 v2 的结构检查（schema_version >= 2 才强制）。"""
    fails, warns = [], []
    version = data.get("schema_version") or 1
    if version < 2:
        warns.append("故事包是 v1 格式；建议升级到 schema_version=2（起承转合/Truby 七步/四角对立/承诺钩子）")
        return fails, warns

    # 主题对立命题
    ta = data.get("theme_argument") or {}
    thesis, antithesis = _s(ta.get("thesis")), _s(ta.get("antithesis"))
    if not thesis or not antithesis:
        fails.append("theme_argument 缺 thesis/antithesis（主题必须是可争论的对立命题）")
    elif thesis == antithesis:
        fails.append("theme_argument 的正反命题相同，等于没有争论")

    # 剧集引擎四要素
    se = data.get("series_engine")
    if not isinstance(se, dict):
        fails.append("series_engine 必须是对象（Rabkin 四要素 + springboard）")
    else:
        for key in V2_ENGINE:
            if not _s(se.get(key)):
                fails.append("series_engine 缺 %s" % key)
        if not _s(se.get("process_question")):
            warns.append("series_engine 缺 process_question（How will X keep doing Y in a world that Z?）")
        if not (se.get("story_landmines") or se.get("landmines")):
            warns.append("series_engine 缺 story_landmines（这个设定不允许发生什么，先写三条）")
        if (not _s(se.get("debt_unit")) and not _s(se.get("episode_debt"))
                and not _s(se.get("unit_debt"))):
            warns.append("series_engine 缺记账式单元（本集解决的东西要留下一笔具体可还的债）")

    # 起承转合
    fw = data.get("framework") or {}
    acts = fw.get("acts") or []
    if _s(fw.get("outer")) and "起承转合" not in _s(fw.get("outer")):
        warns.append("framework.outer=%s（短剧建议用「起承转合」）" % fw.get("outer"))
    names = {_s(a.get("name")) for a in acts}
    for needed in ("起", "承", "转", "合"):
        if needed not in names:
            fails.append("framework.acts 缺「%s」段" % needed)
    act_total = 0
    for a in acts:
        try:
            start, end = int(a.get("start") or 0), int(a.get("end") or 0)
        except (TypeError, ValueError):
            start = end = 0
        if end <= start:
            fails.append("framework.act「%s」的 start/end 不合法" % _s(a.get("name")))
        act_total += max(0, end - start)
    if target and act_total:
        if abs(act_total - target) > target * 0.15:
            warns.append("起承转合总时长 %ss 与目标 %ss 偏差超过 15%%" % (act_total, target))

    # Truby 七步
    steps = data.get("seven_steps") or {}
    for key in V2_STEPS:
        if not _s(steps.get(key)):
            fails.append("seven_steps 缺 %s（短剧也要七步齐全）" % key)

    # 全文吸收新增字段：v2 建议；schema_version >= 3 时升为硬性
    strict = version >= 3
    add = fails if strict else warns
    if not _s(data.get("designing_principle")):
        add.append("缺 designing_principle（故事前提是‘发生什么’，设计原则是‘用什么形式讲’）")
    if not _s(data.get("ghost")):
        add.append("缺 ghost（过去发生、至今萦绕主角的事件 = 弱点的来源、内在的对手）")
    pb = data.get("power_balance")
    if not isinstance(pb, dict) or not (_s(pb.get("risk")) or _s(pb.get("note"))):
        add.append("缺 power_balance（主角太强则不受考验，对手太强则主角沦为受害者；至少给主角一个‘赢得不光彩’的瞬间）")
    mid = data.get("middle_components")
    if not isinstance(mid, dict):
        add.append("缺 middle_components（假盟友/三次揭露抉择/盟友的攻击/对观众的揭露/道德抉择）")
    else:
        if not _s(mid.get("fake_ally")):
            add.append("middle_components 缺 fake_ally（以朋友身份出现、最懂主角弱点的人）")
        revs = mid.get("revelations") or []
        if not isinstance(revs, list) or len(revs) < 3:
            add.append("middle_components.revelations 少于 3 次（揭露必须改变行动方向，否则是装饰信息）")
        if not _s(mid.get("audience_revelation")):
            add.append("middle_components 缺 audience_revelation（观众知道而主角不知道，张力才成立）")
        if not _s(mid.get("moral_decision")):
            add.append("middle_components 缺 moral_decision（高潮一到就完 = 缺这一拍）")

    # 四角对立
    corners = data.get("four_corner") or []
    roles = [_s(c.get("role")) for c in corners]
    if len(corners) < 4:
        fails.append("four_corner 只有 %d 个角色，至少需要 4 个" % len(corners))
    if "protagonist" not in roles:
        fails.append("four_corner 缺 protagonist")
    if "main_opponent" not in roles:
        fails.append("four_corner 缺 main_opponent")
    if roles.count("secondary_opponent") < 2:
        fails.append("four_corner 至少需要 2 个 secondary_opponent")
    for c in corners:
        label = _s(c.get("name")) or _s(c.get("role")) or "?"
        if not _s(c.get("value")):
            fails.append("四角「%s」缺 value（价值取向）" % label)
        if not _s(c.get("attack")) and _s(c.get("role")) != "protagonist":
            fails.append("四角「%s」缺 attack（怎么攻击主角弱点）" % label)

    # 道德论证链
    moral = data.get("moral_argument") or []
    if not isinstance(moral, list) or len(moral) < 5:
        warns.append("moral_argument 少于 5 环（建议：价值取向→弱点→需求→不道德行动→欲望→…）")

    # 逐集钩子
    hook = data.get("hook") or {}
    for key in V2_HOOK:
        if not _s(hook.get(key)):
            fails.append("hook 缺 %s（期待→机制→可拍断点→下集回应）" % key)

    # 承诺/回收
    promises = data.get("promises") or []
    if not promises:
        warns.append("没有 promises 台账（v2 建议用 promises 管理承诺与兑现）")
    seen = set()
    for p in promises:
        pid = _s(p.get("id"))
        if not pid:
            fails.append("promises 有条目缺 id")
            continue
        if pid in seen:
            fails.append("promise id 重复：%s" % pid)
        seen.add(pid)
        if not _s(p.get("promise")):
            fails.append("承诺「%s」缺 promise 描述" % pid)
        if p.get("series_arc"):
            continue
        pb = _s(p.get("payoff_beat"))
        if not pb:
            fails.append("承诺「%s」既没有 payoff_beat，也没标 series_arc" % pid)
        elif beat_ids and pb not in beat_ids:
            fails.append("承诺「%s」的 payoff_beat=%s 不存在" % (pid, pb))

    # 短剧铁律（写了就必须为真）
    rules = data.get("short_drama_rules")
    if isinstance(rules, dict):
        for key in SHORT_DRAMA_BOOLS:
            if key in rules and rules.get(key) is not True:
                fails.append("short_drama_rules.%s 不为 true（这条铁律不能省）" % key)
        node = _s(rules.get("positive_feedback_node"))
        if node and beat_ids and node not in beat_ids:
            fails.append("positive_feedback_node=%s 不存在于节拍表" % node)
        executed = rules.get("setting_executed_in_script")
        if isinstance(executed, list) and not executed:
            warns.append("setting_executed_in_script 为空（小传设定要落进剧本）")
    return fails, warns


def check_scenes(data, beat_ids):
    fails, warns = [], []
    scenes = data.get("scenes") or []
    if not scenes:
        warns.append("没有 scenes 场景卡（建议每拍至少一张，写清目标/障碍/选择/转折）")
        return fails, warns

    seen = set()
    covered = set()
    for sc in scenes:
        sid = _s(sc.get("scene_id"))
        if not sid:
            fails.append("场景卡缺 scene_id")
            continue
        if sid in seen:
            fails.append("场景 id 重复：%s" % sid)
        seen.add(sid)
        bid = _s(sc.get("beat_id"))
        if bid:
            covered.add(bid)
            if beat_ids and bid not in beat_ids:
                fails.append("场景 %s 指向不存在的节拍 %s" % (sid, bid))
        for key in ("objective", "obstacle", "action"):
            if not _s(sc.get(key)):
                fails.append("场景 %s 缺 %s" % (sid, key))
        tf, tt = _s(sc.get("turn_from")), _s(sc.get("turn_to"))
        if not tf or not tt or tf == tt:
            fails.append("场景 %s 没有价值转折（%s → %s）" % (sid, tf or "空", tt or "空"))
        for info in (sc.get("info_points") or []):
            ch = _s(info.get("channel")).lower()
            if ch in INVALID_CHANNELS:
                fails.append("场景 %s 的信息点用了不可拍摄通道「%s」：%s"
                             % (sid, ch, _s(info.get("text"))[:40]))
            elif ch and ch not in VALID_CHANNELS:
                warns.append("场景 %s 的信息通道「%s」不在建议集合内" % (sid, ch))
    if beat_ids:
        missing = beat_ids - covered
        if missing:
            warns.append("这些节拍没有对应场景卡：%s" % "、".join(sorted(missing)))

    # 全文吸收的场景字段：只提醒，不强制
    if not any(_s(sc.get("purpose")) for sc in scenes):
        warns.append("场景卡没有 purpose（这场的那一个信息 + 揭露主角的哪一点）")
    if not any(_s(sc.get("location_reason")) for sc in scenes):
        warns.append("场景卡没有 location_reason（为什么非这个地点不可；电话/车里/餐厅/办公室是默认偷懒项）")
    return fails, warns


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--story", required=True)
    ap.add_argument("--target", type=int, default=None, help="全片目标秒数")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        with open(args.story, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:  # noqa: BLE001
        print("❌ 读取故事包失败：%s" % exc)
        raise SystemExit(1)

    f1, w1 = check_bible(data)
    f2, w2, total, beat_ids = check_beats(data, args.target)
    f3, w3 = check_setups(data, beat_ids)
    f4, w4 = check_scenes(data, beat_ids)
    f5, w5 = check_v2(data, beat_ids, args.target)

    fails = f1 + f2 + f3 + f4 + f5
    warns = w1 + w2 + w3 + w4 + w5
    payload = {"schema_version": data.get("schema_version") or 1,
               "beats": len(data.get("beats") or []), "total": total,
               "fails": fails, "warns": warns}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("故事引擎审计")
        print("=" * 64)
        print("节拍：%d 个 ｜ 合计 %ss" % (len(data.get("beats") or []), total))
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 64)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
