# -*- coding: utf-8 -*-
"""生成前产物审计（硬闸门）：时长 / scene 静态 / segment_break / 资产提示词 / 画幅。

用途：在 generate_assets / generate_storyboards / generate_videos 之前跑，
把「格式合法但内容设计错了」的产物拦住（这些是编译器闸门查不到的）。

用法：
  python audit_artifacts.py --script-plan script_plan.json --prompts prompts.json \
      --versions versions.json --target 120
退出码：有 FAIL → 1；只有 WARN → 0。
"""
import argparse
import json
import re

ACTION_CHAIN = ("随后", "接着", "然后", "先是", "随即", "之后", "最后", "再又")
ASSET_KEYWORDS = (
    # 材质 / 纹理 / 光照（场景、道具）
    "材质", "纹理", "皮肤", "肤色", "毛孔", "光", "阴影", "反光",
    "褶皱", "磨损", "水渍", "颗粒", "风化", "锚点", "实拍",
    # 人物 / 服装 / 体貌（角色资产图）
    "身高", "体型", "发型", "短发", "长发", "卷发", "马尾", "脸型",
    "方脸", "圆脸", "瓜子脸", "鹅蛋脸", "眉毛", "胡须",
    "风衣", "西装", "衬衫", "直筒裤", "牛仔裤", "运动裤",
    "皮鞋", "球鞋", "腕表", "背包", "眼镜", "工牌", "纽扣", "领口", "袖口",
    # 尺寸 / 布料（道具、服装）
    "厘米", "布料", "织物",
)
LOWER_CHARS_PER_SEC = 5.0
PERF_BUFFER_SEC = 2.0


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def check_durations(plan, target, final_durations=None, speech_rate=5.0,
                    perf_buffer=2.0):
    fails, warns = [], []
    scenes = plan.get("scenes", [])
    durs = [s.get("duration_seconds") for s in scenes]
    rhythm_durs = final_durations or durs
    if len(set(rhythm_durs)) <= 1 and len(rhythm_durs) > 1:
        fails.append("所有分镜时长相同（%s）—— 匀速无节奏，必须做起伏" % rhythm_durs[0])
    total = sum(float(d) for d in durs if isinstance(d, (int, float)))
    if target:
        if abs(total - target) > target * 0.15:
            fails.append("总时长 %ss，与目标 %ss 偏差超过 15%%" % (total, target))
        elif total != target:
            warns.append("总时长 %ss，目标 %ss（在 ±15%% 内）" % (total, target))
    for s in scenes:
        d = s.get("duration_seconds") or 0
        texts = [u.get("text") or "" for u in (s.get("utterances") or [])
                 if u.get("kind") in ("dialogue", "voiceover")]
        need = sum(len(t) for t in texts) / speech_rate + perf_buffer
        if d and need > d:
            fails.append("%s 时长 %ss，台词下界约 %.1fs，装不下（需拆镜或延长）"
                         % (s.get("scene_id"), d, need))
    return fails, warns, durs, total


def check_scene_static(prompts):
    fails = []
    for sid, pr in prompts.items():
        scene = (pr.get("image_prompt") or {}).get("scene") or ""
        hits = [w for w in ACTION_CHAIN if w in scene]
        if hits:
            fails.append("%s scene 含动作链连接词 %s —— scene 必须是静态单帧"
                         % (sid, "、".join(hits)))
        vp = pr.get("video_prompt") or {}
        action = (vp.get("action") or "").strip()
        if not action:
            fails.append("%s video_prompt.action 为空" % sid)
        if "Avoid:" not in action:
            fails.append("%s video_prompt.action 缺 Avoid 块" % sid)
        # scene 不能复述 action（动作链泄漏）
        plain = re.sub(r"@\[([^\]]+)\]", r"\1", action.split("\nAvoid:")[0]).strip()
        if len(plain) >= 10 and plain[:10] in scene:
            fails.append("%s scene 复述了 action 开头「%s」—— 动作链不能进 scene"
                         % (sid, plain[:10]))
        comp = (pr.get("image_prompt") or {}).get("composition") or {}
        if not (comp.get("lighting") or "").strip():
            fails.append("%s composition.lighting 为空" % sid)
        if not (comp.get("ambiance") or "").strip():
            fails.append("%s composition.ambiance 为空" % sid)
    return fails


def check_segment_break(plan):
    fails = []
    prev = None
    for s in plan.get("scenes", []):
        scenes = s.get("scenes") or []
        cur = scenes[0] if scenes else None
        if prev is not None and cur != prev and not s.get("segment_break"):
            fails.append("%s 场景从 %s 切到 %s，但 segment_break=false"
                         % (s.get("scene_id"), prev, cur))
        prev = cur
    return fails


FIELD_MIX = ("音效:", "音效：", "台词:", "台词：", "对白:", "对白：")
PLACEHOLDER = re.compile(r"\{\{[^}]+\}\}")
_BGM_NEG = re.compile(r"(不要|无|禁止|避免|不准|不加)[^，。；\n]{0,8}(BGM|背景音乐|配乐)")


def _has_unnegated_bgm(text):
    return bool(re.search(r"BGM|背景音乐|配乐", _BGM_NEG.sub("", text or "")))


def check_field_isolation(prompts):
    """字段隔离硬闸门（v3.6.44）：LibTV 那套「动作/台词/音效混写」不许带进 ArcReel。

    - 台词 → utterances
    - 音效 → ambiance_audio
    - BGM → 时间线 insert_bgm，不进分镜
    - `{{Mixed N}}` / `{{Portrait N}}` → 必须换成 `@[真名]`
    """
    fails = []
    for sid, pr in prompts.items():
        vp = pr.get("video_prompt") or {}
        action_full = vp.get("action") or ""
        action = action_full.split("\nAvoid:")[0]
        for marker in FIELD_MIX:
            if marker in action:
                fails.append("%s video_prompt.action 混入了「%s」——台词走 utterances，音效走 ambiance_audio"
                             % (sid, marker))
        if PLACEHOLDER.search(action):
            fails.append("%s video_prompt.action 残留 {{...}} 占位符——换成 @[真名]" % sid)
        if _has_unnegated_bgm(action):
            fails.append("%s video_prompt.action 出现 BGM/配乐——只允许写在 Avoid 行" % sid)
        audio = vp.get("ambiance_audio") or ""
        if _has_unnegated_bgm(audio):
            fails.append("%s ambiance_audio 出现 BGM/配乐——BGM 走时间线，不进分镜音频" % sid)
        scene = (pr.get("image_prompt") or {}).get("scene") or ""
        for marker in FIELD_MIX:
            if marker in scene:
                fails.append("%s image_prompt.scene 混入了「%s」" % (sid, marker))
        if PLACEHOLDER.search(scene):
            fails.append("%s image_prompt.scene 残留 {{...}} 占位符——换成 @[真名]" % sid)
    return fails


def check_assets(versions, expected_aspect):
    fails, warns = [], []
    total = 0
    for table in ("characters", "scenes", "props"):
        for name, item in (versions.get(table) or {}).items():
            total += 1
            vs = item.get("versions") or []
            if not vs:
                fails.append("%s/%s 没有资产版本" % (table, name))
                continue
            v = vs[-1]
            prompt = v.get("prompt") or ""
            hits = [k for k in ASSET_KEYWORDS if k in prompt]
            if len(hits) < 3:
                fails.append("%s/%s 资产提示词细节不足（命中 %d 个物理词：%s）"
                             % (table, name, len(hits), "、".join(hits) or "无"))
            style_line = re.search(r"Style:[ \t]*([^\n]*)", prompt)
            style_body = style_line.group(1).strip() if style_line else ""
            if not style_body and "风格" not in prompt:
                fails.append("%s/%s 资产提示词缺风格块（Style: 后为空）" % (table, name))
            ar = v.get("aspect_ratio")
            if expected_aspect and ar and ar != expected_aspect:
                fails.append("%s/%s 画幅 %s ≠ 项目 %s"
                             % (table, name, ar, expected_aspect))
            if expected_aspect and not ar:
                warns.append("%s/%s 资产版本未记录画幅（项目 %s）"
                             % (table, name, expected_aspect))
    return fails, warns, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script-plan", required=True)
    ap.add_argument("--prompts", required=True)
    ap.add_argument("--versions", required=True)
    ap.add_argument("--shot-ledger", default=None,
                    help="镜头账本；用成片时长判断节奏起伏，避免把统一 4s 素材误判为没节奏")
    ap.add_argument("--speech-rate", type=float, default=LOWER_CHARS_PER_SEC,
                    help="台词语速（字/秒）；fast/H3 用 6.5，默认沿用 5.0")
    ap.add_argument("--perf-buffer", type=float, default=PERF_BUFFER_SEC,
                    help="表演余量（秒）；H3 快切可用 0.8，默认 2.0")
    ap.add_argument("--target", type=int, default=None)
    ap.add_argument("--aspect", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    plan = _load(args.script_plan)
    prompts = _load(args.prompts)
    versions = _load(args.versions)

    if plan.get("video_units") or plan.get("units"):
        # reference_video 的生成输入是 unit 正文，不走 image_prompt/video_prompt/
        # 分镜时长这套字段；用 storyboard 口径硬查资产提示词只会产生假 FAIL。
        msg = ("N/A：reference_video 使用 unit 正文生成，"
               "本审计的时长/分镜字段/资产提示词口径不适用。")
        print(json.dumps({"status": "na", "message": msg}, ensure_ascii=False, indent=1)
              if args.json else msg)
        raise SystemExit(0)

    final_durations = None
    if args.shot_ledger:
        ledger = _load(args.shot_ledger)
        final_durations = [s.get("duration_seconds") for s in (ledger.get("shots") or [])]
    f1, w1, durs, total = check_durations(
        plan, args.target, final_durations, args.speech_rate, args.perf_buffer)
    f2 = check_scene_static(prompts)
    f3 = check_segment_break(plan)
    expected_aspect = args.aspect
    if not expected_aspect:
        for table in ("characters", "scenes", "props"):
            for item in (versions.get(table) or {}).values():
                for v in item.get("versions") or []:
                    expected_aspect = v.get("aspect_ratio")
                    if expected_aspect:
                        break
                if expected_aspect:
                    break
            if expected_aspect:
                break
    f4, w4, n_assets = check_assets(versions, expected_aspect)
    f5 = check_field_isolation(prompts)

    fails = f1 + f2 + f3 + f4 + f5
    warns = w1 + w4
    payload = {"durations": durs, "total": total, "assets": n_assets,
               "fails": fails, "warns": warns}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print("=" * 64)
        print("生成前产物审计")
        print("=" * 64)
        print("时长:", " / ".join("%s" % d for d in durs), "｜ 合计", total)
        print("资产:", n_assets, "个 ｜ 画幅:", expected_aspect or "未识别")
        for w in warns:
            print("  ⚠️", w)
        for f in fails:
            print("  ❌", f)
        print("-" * 64)
        print("结果：%d 项 FAIL，%d 项 WARN" % (len(fails), len(warns)))
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
