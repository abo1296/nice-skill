# -*- coding: utf-8 -*-
"""把 v5.2 导演生产稿编译成 ArcReel 的 `image_prompt` / `video_prompt`。

**这一步绕过 `generate_episode_script`**（云端文本模型，付费）。生产稿的 `exec` 块本来就是
「结构化 handoff · 下游无脑接」设计的，所以从它到 prompt 是**转写**，不是创作。

链路：
    生产稿.md ──compile_script_plan.py──▶ script_plan.json ──投递──▶ ArcReel 正式脚本
              ──**本脚本**──▶ prompts.json ──`patch_episode_script`──▶ 灌进正式脚本

⭐ **两个映射是核心**（生产稿写中文，ArcReel 的字段是**英文枚举**）：
  - `shot_type`：9 个受控值（`skill-bridge.md` 模板 B / `arcreel-internals.md`）
  - `camera_motion`：16 个受控值
  ⚠️ **写错枚举 = ArcReel 拒收或静默降级**，所以本脚本只输出枚举内合法值。

⭐ **照明与氛围按 [`visual-taxonomy.md`](../references/visual-taxonomy.md) 末节的转写表来**：
  写**可观察事实**（带色温 K 值、带方向），不写标签名，不写「电影感」这类模型噪声。

用法:
    # 看编译结果 + 映射对账（不写文件）
    python compile_prompts.py 生产稿.md --episode 1 --dry-run

    # 写 JSON（scene_id 索引，供 patch_episode_script 用）
    python compile_prompts.py 生产稿.md --episode 1 --out prompts.json
"""
import argparse
import datetime
import hashlib
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compile_script_plan as csp  # noqa: E402  复用它的生产稿解析（总账/档案锚/逐镜块/exec）
import check_templates as ctpl  # noqa: E402  编译前强制检查模板 A/B/E/G 是否落实
import constraint_profiles as cprof  # noqa: E402  约束块单一真相源

# --------------------------------------------------------------------------- #
# 枚举映射 —— 顺序即优先级（先长词、先具体后笼统，否则「中近景」会被「近景」抢先命中）
# --------------------------------------------------------------------------- #

#: 景别 → `image_prompt.composition.shot_type`（9 个受控值，见 skill-bridge 模板 B）
SHOT_TYPE = [
    ("极近特写", "Extreme Close-up"),
    ("中近景", "Medium Close-up"),
    ("中远景", "Medium Long Shot"),
    ("大远景", "Extreme Long Shot"),
    ("近景", "Close-up"),
    ("特写", "Close-up"),
    ("中景", "Medium Shot"),
    ("全景", "Long Shot"),
    ("远景", "Extreme Long Shot"),
    ("过肩", "Over-the-shoulder"),
    ("主观", "Point-of-view"),
    ("视点", "Point-of-view"),
]

#: 运镜关键词 → `video_prompt.camera_motion`（16 个受控值）
CAMERA_MOTION = [
    ("变焦推", "Zoom In"),
    ("变焦拉", "Zoom Out"),
    ("左摇", "Pan Left"),
    ("右摇", "Pan Right"),
    ("上摇", "Tilt Up"),
    ("下摇", "Tilt Down"),
    ("环绕", "Orbit"),
    ("手持", "Tracking Shot"),
    ("跟随", "Tracking Shot"),
    ("跟拍", "Tracking Shot"),
    ("左移", "Truck Left"),
    ("右移", "Truck Right"),
    ("升降", "Pedestal Up"),
    ("缓推", "Push In"),
    ("缓拉", "Pull Out"),
    ("推进", "Push In"),
    ("推进", "Push In"),
    ("俯", "Tilt Down"),
    ("仰", "Tilt Up"),
    ("跟", "Tracking Shot"),
    ("推", "Push In"),
    ("拉", "Pull Out"),
    ("晃", "Shake"),
    ("移", "Truck Right"),   # 只写「微移」没方向时按右移（横移最常见）
    ("固定", "Static"),
    ("静止", "Static"),
]

VALID_SHOT = {v for _, v in SHOT_TYPE}
VALID_MOTION = {v for _, v in CAMERA_MOTION}


def pick(text, table):
    """在 text 里找表内关键词 → (英文枚举, 命中的中文词)；未命中 → (None, None)。

    ⚠️ 未命中信号必须能传出去：`fallback` 本身也是**合法枚举**，若在这里就回退，
    调用方永远看不出「写的是枚举外的词」（旧版 `枚举越界` 告警因此恒假）。
    """
    for zh, en in table:
        if zh in (text or ""):
            return en, zh
    return None, None


def split_shot(value):
    """`中近景→特写，固定，50mm` → ('中近景→特写', '固定', '50mm')

    生产稿的 `exec.shot` 固定是「景别，运镜，焦段」三段（逗号分隔，中文逗号）。
    """
    parts = [p.strip() for p in re.split(r"[,，]", value or "") if p.strip()]
    while len(parts) < 3:
        parts.append("")
    return parts[0], parts[1], parts[2]


def camera_motion_of(shot_value):
    """运镜取第二段；第二段认不出就退回整串找关键词。

    返回 `(camera_motion, miss_text)`：命中时 `miss_text is None`；未命中时是那段
    **没认出来的原文**（第二段为空则不告警 —— 空字段由「缺 shot」那条管）。
    """
    _, motion_text, _ = split_shot(shot_value)
    m, _ = pick(motion_text, CAMERA_MOTION)
    if m:
        return m, None
    m, _ = pick(shot_value, CAMERA_MOTION)
    if m:
        return m, None
    return "Static", (motion_text or None)


def shot_type_of(shot_value):
    """景别取第一段，并剥掉 `A→B` 的落幅与「俯视」这类**机位**修饰（机位不是景别）。

    返回 `(shot_type, miss_text)`：命中时 `miss_text is None`；未命中时是没认出来的
    第一段原文（空字段由「缺 shot」那条管）。
    """
    head, _, _ = split_shot(shot_value)
    head = head.split("→")[0]          # 中近景→特写 取**起幅**
    head = head.replace("俯视", "").replace("仰视", "").replace("平视", "")
    en, _ = pick(head, SHOT_TYPE)
    if en:
        return en, None
    return "Medium Shot", head


# --------------------------------------------------------------------------- #
# 内部时间线：「环境音」列 → `ambiance_audio`；「动作/画面」列 → 动作补充
# --------------------------------------------------------------------------- #

def parse_timeline(block):
    """从逐镜块里抓内部时间线表格的行 → [{'time','action','line','sound','light'}]"""
    m = re.search(r"\*\*镜头内部时间线\*\*\s*\n(.*?)(?=\n\*\*|\Z)", block, re.S)
    if not m:
        return []
    rows = []
    for line in m.group(1).splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if (len(cells) < 10 or set(cells[0]) <= set("-: ")
                or cells[0] in _COLNAMES):            # 表头/分隔行（「内部时间」不是节拍）
            continue
        rows.append({"time": cells[0], "action": cells[6], "line": cells[7],
                     "sound": cells[8], "light": cells[9]})
    return rows


def _uniq(seq):
    out = []
    for x in seq:
        x = (x or "").strip()
        if x and x not in out:
            out.append(x)
    return out


#: scene 里要删掉的导演术语 —— **禁术语铁律**：ArcReel 的 `scene_description` 是非保真字段，
#: 术语会被丢掉；写术语等于没写，必须换成可观察的物理事实。
_TERMS = ("极近特写", "中近景", "中远景", "大远景", "近景", "特写", "中景", "全景", "远景",
          "过肩", "俯视", "仰视", "平视", "主观视角", "视点",
          "固定机位", "固定", "静止", "缓推", "缓拉", "推进", "推镜", "拉镜", "微移",
          "左摇", "右摇", "上摇", "下摇", "环绕", "手持", "跟随")

#: 内部时间线表格里的列名残留（表头被当成内容抓进来时过滤）
_COLNAMES = ("动作/画面", "环境音", "光线", "台词", "内部时间", "机位/运镜", "焦段", "景别")


def _clean(t, anchors):
    """统一清理：锚 → `@[真名]` · 去术语 · 去表头残留 · 收空白。

    `anchors` 是**人物 + 场景 + 道具**三张锚表合并后的 `{ID: 真名}`。

    ⚠️ `C1 老张` 要**整体**换成 `@[老张]` —— 只换 `C1` 会留下「@[老张] 老张，…」这种重复（实测踩到）。
    ⚠️ **未登记的锚保持原文**：以前无条件 `re.sub(r"P\\d+"…)` 会把未知 `P9` 直接删掉，留下残句。
    """
    if not t:
        return ""
    # 锚 → @[真名]（先试「锚 + 紧跟的真名」，再退到「光秃秃的锚」）
    for cid, name in anchors.items():
        if not name:
            continue
        if cid.startswith("C"):                 # 人物：换成 @[真名]
            t = re.sub(r"(?<![A-Za-z0-9])" + re.escape(cid) + r"\s*" + re.escape(name),
                       "@[" + name + "]", t)
            t = re.sub(r"(?<![A-Za-z0-9])" + re.escape(cid) + r"(?![0-9])",
                       "@[" + name + "]", t)
        elif cid.startswith("S"):               # 场景：去 ID 留描述
            t = re.sub(r"(?<![A-Za-z0-9])" + re.escape(cid) + r"(?![0-9])\s*[+＋]?\s*", "", t)
        elif cid.startswith("P"):               # 道具：去 ID 留名字
            t = re.sub(r"(?<![A-Za-z0-9])" + re.escape(cid) + r"(?![0-9])\s*", "", t)
    for term in _TERMS:
        t = t.replace(term, "")
    for col in _COLNAMES:
        t = t.replace(col + "；", "").replace(col + "：", "").replace(col, "")
    # `看手机亮起→拿起接通贴耳`：箭头是时间顺序，转成中文连接词，别留生硬符号
    t = t.replace("→", "，随后")
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", t)
    t = re.sub(r"\s+([，,。；;：:])", r"\1", t)                  # 标点前的空格
    # 中文之间的半角标点统一成全角（只在中文字符夹着时替换，英文/数字不动）
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s*,\s*(?=[\u4e00-\u9fff])", "，", t)
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s*;\s*(?=[\u4e00-\u9fff])", "；", t)
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s*:\s*(?=[\u4e00-\u9fff])", "：", t)
    t = re.sub(r"[，,]\s*[，,]+", "，", t)
    t = re.sub(r"[；;]\s*[；;]+", "；", t)
    t = re.sub(r"[（(]\s*[）)]", "", t)
    return t.strip("，,；;。：: ")


def _timeline_value(value, anchors):
    """时间线单元格：清理后剥掉「同上／同前／不动」这类**引用前缀**。

    这些词指向上一行，本身不是画面内容；留在 prompt 里会被 ArcReel 当成
    有效描述（实测音频里出现过「……；同上」）。剥完为空则整条丢弃。
    """
    t = _clean(value or "", anchors)
    return re.sub(r"^(?:同上|同前|同|不动)\s*[，,、]?\s*", "", t).strip()


def _timecode_action(timeline, anchors):
    """内部时间线 → 时间码动作串（`0–4s：…；4–9s：…`）。

    **只取「动作/画面」列**。台词 / 音效 / 光线不进 action：
      - 台词 → `utterances`（ArcReel 契约，写进画面描述会被拒）
      - 音效 → `ambiance_audio`
      - 光线 → `composition.lighting`

    吸收自 LibTV《猫咪vlog》案例：它的视频提示词按 `0-1s / 1-3s` 写动作，
    模型才能拿到逐秒节拍。我们原来把内部时间线当硬闸门查完就丢了。
    """
    parts = []
    for r in timeline:
        act = _timeline_value(r.get("action"), anchors)
        if not act or act in ("—", "-", "无"):
            continue
        t = re.sub(r"\s+", "", r.get("time") or "")
        parts.append(("%s：%s" % (t, act)) if t else act)
    return parts


def _norm_time(t):
    """时间码比较用：去空格，长横/破折号统一成短横。"""
    return re.sub(r"\s+", "", t or "").replace("–", "-").replace("—", "-")


def check_timecode_coverage(sid, timeline, action, anchors):
    """硬校验：内部时间线每条有动作的节拍，时间码必须出现在 action 里。

    返回问题列表（空 = 通过）。抽成函数是为了能单独反证。
    """
    problems = []
    covered = _norm_time((action or "").split("\nAvoid:")[0])
    for r in timeline:
        act = _timeline_value(r.get("action"), anchors)
        if not act or act in ("—", "-", "无"):
            continue
        t = _norm_time(r.get("time"))
        if t and t not in covered:
            problems.append("%s 节拍 %s 未进 video_prompt.action" % (sid, t))
    return problems


_TEXT_GUARD = ("避免画面文字", "无文字", "无字幕", "不要出现文字", "画面无文字")


def check_subject_binding(out, shots, ledger_by_id, anchors, episode,
                          require_text_guard=False):
    """编译后硬校验：主体顺序、同场景相邻提示词去重、文字抑制。

    这是「结构全绿、特写拍错人」的补丁：光有 59 个 prompt 不够，必须保证
    speaker 镜先写说话人、reaction 镜先写反应人，空镜不把人写进去。
    """
    problems = []
    prev = None
    for s in sorted(shots, key=lambda x: x["num"]):
        sid = "E%dS%02d" % (episode, s["num"])
        pr = out.get(sid)
        if not pr:
            continue
        scene = pr["image_prompt"]["scene"]
        rec = ledger_by_id.get(sid) or {}
        typ, subject, others, _ = subject_binding(s, rec, anchors)
        if typ in ("speaker", "reaction"):
            if not subject:
                problems.append("%s 无法确定主体（账本 type=%s）" % (sid, typ))
            elif subject not in scene:
                problems.append("%s 主体「%s」不在 image_prompt" % (sid, subject))
            else:
                first = _first_mentioned(scene, [subject] + others)
                if first != subject:
                    problems.append("%s 先出现「%s」，主体应为「%s」"
                                    % (sid, first, subject))
        if prev and prev[0] == s.get("scene") and prev[1] == scene:
            problems.append("%s 与 %s 同场景且 image_prompt 逐字相同"
                            % (sid, prev[2]))
        prev = (s.get("scene"), scene, sid)
        if require_text_guard and not any(g in scene for g in _TEXT_GUARD):
            problems.append("%s image_prompt 缺文字抑制（避免画面文字 / 无文字）" % sid)
    return problems


def _polish_scale(text):
    """`真实尺度：…` 是字段标签，不是句子。转成叙述句「真实尺度上，…」。"""
    return re.sub(r"^真实尺度\s*[:：]\s*", "真实尺度上，", (text or "").strip())


def _sentences(parts):
    """把若干**已清理过**的片段拼成叙述句（句号断句、去重、丢空）。"""
    out = []
    for p in parts:
        p = (p or "").strip("，,；;。 ")
        p = re.sub(r"[，,]\s*[，,]+", "，", p)
        p = re.sub(r"[；;]\s*[；;]+", "；", p)
        if p and p not in out:
            out.append(p)
    return "。".join(out) + ("。" if out else "")


# --------------------------------------------------------------------------- #
# 合成
# --------------------------------------------------------------------------- #

def parse_constraint_defaults(text):
    """`## 约束配置` 节的 `- default：a, b` → profile 名列表。"""
    body = csp._section(text, "约束配置")
    for line in body.splitlines():
        m = re.match(r"[-*]?\s*default\s*[:：]\s*(.+)", line.strip())
        if m:
            return cprof.normalize(m.group(1))
    return []


def _append_phrases(text, phrases, sep="；"):
    """把约束短语追加到文本末尾（已存在的不重复）；英文路径用句号分隔。"""
    for p in phrases:
        if p and p not in text:
            text = (text.rstrip("。. ") + sep + p) if text.strip() else p
    return text


def _plain_anchors(text):
    """把 @[角色] 换成纯名字：ArcReel 会把锚替换成「图N」，本地生图会误判成拼图。"""
    return re.sub(r"@\[([^\]]+)\]", r"\1", text or "")


_ROLE_LABEL = {"speaker": "说话人", "reaction": "反应"}


def _char_names(shot, anchors):
    """逐镜块 `人物 C2,C1` → ['老赵','林川']（按声明顺序）。"""
    return [anchors.get(c, c) for c in (shot.get("chars") or []) if c]


def _first_mentioned(text, names):
    """返回 text 里**最先出现**的名字；都没出现返回 None。"""
    hits = [(text.find(n), n) for n in names if n and n in (text or "")]
    return min(hits)[1] if hits else None


def _reorder_by_name(text, name):
    """把含 name 的子句移到最前（子句按中文/英文分号切），让主体先被读到。"""
    if not text or not name:
        return text
    parts = [p.strip() for p in re.split(r"[；;]", text) if p.strip()]
    if len(parts) <= 1:
        return text
    hit = [p for p in parts if name in p]
    rest = [p for p in parts if name not in p]
    return "；".join(hit + rest)


def subject_binding(shot, rec, anchors):
    """按镜头账本的 type/speaker 定本镜主体。

    返回 `(type, subject, others, pose)`：
      - speaker：主体 = 账本 speaker；账本说话人不在本镜人物里 → 推不出；
      - reaction：主体 = 本镜 action **第一句里唯一**提到的角色；提到 0 个或 ≥2 个 → 推不出；
      - insert：无人物主体；
      - 没有账本/推不出：`(None, None, names, '')`。
    `pose` 是 action 的第一句，作为静态姿态补进 image_prompt。
    """
    typ = (rec or {}).get("type")
    names = _char_names(shot, anchors)
    action = _clean((shot.get("exec") or {}).get("action", ""), anchors)
    pose = re.split(r"[；;]", action)[0].strip() if action else ""
    if typ == "speaker":
        subject = (rec or {}).get("speaker") or ""
        if subject:
            if subject not in names:
                return typ, None, names, ""
            first = _first_mentioned(action, names)
            # 动作第一个提到的是别人 → 账本与生产稿打架，失败关闭
            if first and first != subject:
                return typ, None, names, ""
        else:
            subject = _first_mentioned(action, names) or ""
    elif typ == "reaction":
        # 优先用生产稿显式声明的 focus；没有才按 action 第一个名字推断。
        # 推断在「A 把东西推给 B」这类双人动作里可能选错，故 focus 是推荐的硬信息。
        focus = (rec or {}).get("focus") or (shot.get("exec") or {}).get("focus") or ""
        if focus:
            m = re.match(r"^([A-Z]\d+)\s*(.*)$", focus.strip())
            if m:
                focus = (anchors.get(m.group(1)) or m.group(2) or "").strip()
        if focus and focus in names:
            subject = focus
        else:
            subject = _first_mentioned(action, names) or ""
    elif typ == "insert":
        return "insert", None, names, ""
    else:
        return None, None, names, ""
    if not subject or subject not in names:
        return typ, None, names, ""
    others = [n for n in names if n != subject]
    return typ, subject, others, pose


def build_prompts(shot, anchors, locks=None, constraints=None, rec=None):
    ex = shot["exec"]
    # LibTV 12 列：AI 英文提示词列 / 英文视频动作列（有就直接用，见 references/libtv-12col.md）
    ai_prompt_en = _clean(ex.get("ai_prompt_en", ""), anchors)
    action_en = _clean(ex.get("action_en", ""), anchors)
    shot_field = ex.get("shot", "") or ""
    timeline = parse_timeline(shot["raw"])
    frames = shot["frames"]
    shot_type, shot_miss = shot_type_of(shot_field)
    camera_motion, motion_miss = camera_motion_of(shot_field)

    # ---- scene：官方四层（主体 → 环境 → 光线 → 氛围）的**连贯叙述句** ----
    # 主体绑定：生产稿的 `subject` 常把两个角色写平（同一句通用动作），
    # 必须按账本 type/speaker 把本镜真正的主体提到最前，否则特写会拍错人。
    typ, subject, others, _ = subject_binding(shot, rec, anchors)
    subject_text = _clean(ex.get("subject", ""), anchors)
    frame_first = _clean(frames.get("first", ""), anchors)
    lead = []
    if typ in ("speaker", "reaction") and subject:
        subject_text = _reorder_by_name(subject_text, subject)
        head = "画面主体是%s（%s）" % (subject, _ROLE_LABEL[typ])
        if others:
            head += "，%s在画面另一侧" % "、".join(others)
        lead.append(head)
        # 动作链只进 video_prompt；scene 保持静态单帧（audit_artifacts 硬规则）
        # 通用首帧「两人保持站姿、眼神落在对方」会把主体写平；主体镜不用它
        frame_first = ""
    elif typ == "insert" and not _first_mentioned(subject_text, _char_names(shot, anchors)):
        lead.append("画面是空镜，不出现人物")
    scene = _sentences(lead + [
        subject_text,
        # 真实尺度锚点（人/门/楼层/车/镜头距离）：去掉字段标签，写成叙述句
        _polish_scale(_clean(ex.get("scale", ""), anchors)),
        _clean(ex.get("scene_anchor", ""), anchors),
        frame_first,
        # 官方：scene 是静态单帧；动作链一律进 video_prompt.action（P0-1）
        _clean(ex.get("light", ""), anchors),
    ])
    # 同一角色只指认一次 —— `@[老张]…@[老张]…` 重复出现很啰嗦（主体与首帧都会提到他）
    _seen = set()

    def _once(m):
        if m.group(1) in _seen:
            # 后续出现保留**纯名字**，不要整段删掉：
            # 删掉会留下「，从车里下来」「的右手压在…」这类缺主语残句（实测 E1S09/11/13）。
            # 只有第一次需要 `@[名字]` 绑定参考图，后续用名字即可。
            return m.group(1)
        _seen.add(m.group(1))
        return m.group(0)

    scene = re.sub(r"@\[([^\]]+)\]", _once, scene)
    scene = re.sub(r"\s+([，,。；;])", r"\1", scene)                     # 标点**前**的空格
    scene = re.sub(r"([。；;])\s+(?=[\u4e00-\u9fff])", r"\1", scene)      # 句末标点**后**的空格
    scene = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", scene)  # 中文之间多余空格（_once 插入名字后）
    scene = re.sub(r"[，,]\s*[，,]+", "，", scene)
    # 去术语后可能留下「；，」「机位，」这类空壳，清掉
    scene = re.sub(r"[；;]\s*[，,]+", "，", scene)
    scene = re.sub(r"[，,]\s*[；;]+", "，", scene)
    scene = re.sub(r"机位\s*[，,]\s*", "", scene)
    scene = re.sub(r"\s{2,}", " ", scene).strip("，,；;。 ") + "。"

    # LibTV AI 英文提示词列：有就整段替换上面的中文组装（参考图仍由渲染器按 @[] 映射）。
    if ai_prompt_en:
        scene = ai_prompt_en

    # ---- lighting：**只放光**（光源 + 方向 + 色温）。绝不拼动作/中段变化 —— 那是 action 的活 ----
    lighting = _clean(ex.get("light", ""), anchors)
    if lighting and not re.search(r"\d{3,4}\s*K", lighting):
        lighting += "（色温未标注，须按场景锚定的曲线补）"

    # ---- ambiance：官方要「可观察的环境效果」（薄雾弥漫 / 尘埃在光柱里翻飞）----
    #      取自内部时间线「光线」列里**描述光的效果**的那半句（光斑/反光/阴影/尘埃），不是光源本身
    eff = []
    for r in timeline:
        l = _timeline_value(r["light"], anchors)   # 一并剥掉「同上，……」引用前缀
        if not l:
            continue
        for seg in re.split(r"[；;]", l):
            if re.search(r"光斑|反光|阴影|尘埃|雾|水珠|倒影|明暗|高光|剪影|暗部|亮", seg):
                eff.append(seg.strip())
    ex_ambiance = _clean(ex.get("ambiance", ""), anchors)
    ambiance = ex_ambiance if ex_ambiance else "；".join(_uniq(eff)[:3])

    # ---- action：主体动作 ----
    # 内部时间线 ≥2 拍 → 按秒写动作（吸收 LibTV 案例）；单拍/无时间线退回整句。
    tc_parts = _timecode_action(timeline, anchors)
    if len(tc_parts) >= 2:
        action = "；".join(tc_parts)
        # 逐秒动作会顶掉 exec.action 里的整句，可能丢掉连续性锁面（实测 E1S06
        # 「黑色直板手机」）。锁面没进 scene/action 就补一句外观一致，别让锁失效。
        for lk in (locks or []):
            if lk["shots"] is not None and shot["num"] not in lk["shots"]:
                continue
            face = lk["face"]
            if _lock_present(face, scene) or _lock_present(face, action):
                continue
            action += "；%s的外观与状态保持一致" % face
    else:
        action = _clean(ex.get("action", ""), anchors)
        if not action:
            action = "；".join(_uniq([_clean(r["action"], anchors) for r in timeline
                                      if r["action"] and r["action"] != "—"])[:2])

    # LibTV 英文视频动作列：有就直接用；中文 action 会被本地 H3 念出来。
    if action_en:
        action = action_en

    # ---- ambiance_audio：内部时间线「环境音」列 ----
    sounds = []
    for r in timeline:
        raw = (r["sound"] or "").strip()
        if not raw or raw in ("无", "—", "静"):
            continue
        s = _timeline_value(raw, anchors)          # 去掉「同上／同前」
        if not s or s in ("同上", "同前", "不动"):
            continue
        if re.fullmatch(r"[（(]?[^）)]{0,6}(声|音)[）)]?", s):
            continue
        sounds.append(s)
    sounds = _uniq(sounds)
    audio = "；".join(sounds) if sounds else "环境安静，无突出音效。"

    # ---- 约束块：按 profile 追加到 scene / action（见 references/constraint-blocks.md）----
    constraint_names = cprof.normalize(constraints)
    unknown = cprof.unknown(constraint_names)
    if unknown:
        raise SystemExit(
            "❌ 未知 constraint profile：%s\n"
            "   合法值见 references/constraint-blocks.md（scripts/constraint_profiles.py）"
            % "、".join(unknown))
    # 英文路径用英文约束短语：中文短语混进 action 会被 FL2VA 闸门判「含中文」。
    image_phrases = cprof.phrases_for(
        constraint_names, "image", lang="en" if ai_prompt_en else "zh")
    video_phrases = cprof.phrases_for(
        constraint_names, "video", lang="en" if action_en else "zh")
    if image_phrases:
        scene = _append_phrases(scene, image_phrases, ". " if ai_prompt_en else "；")
        if ai_prompt_en:
            if not scene.endswith("."):
                scene += "."
        elif not scene.endswith("。"):
            scene += "。"
    if video_phrases:
        action = _append_phrases(action, video_phrases, ". " if action_en else "；")

    # 两条路径都转纯名字：ArcReel 会把 `@[角色]` 渲染成「图N」，
    # 本地 Qwen Image 会把它当分格编号（上下两格/黑边）；来源指纹也声明 anchor_style=plain。
    scene = _plain_anchors(scene)
    action = _plain_anchors(action)
    prompts = {
        "image_prompt": {
            "scene": scene,
            "composition": {
                "shot_type": shot_type,
                "lighting": lighting or "（生产稿未给光，需补）",
                "ambiance": ambiance,
            },
        },
        "video_prompt": {
            # Avoid 由渲染器统一追加；不写进 action，避免中文/文字诱导词进 H3。
            "action": action.strip(),
            "camera_motion": camera_motion,
            "ambiance_audio": audio,
        },
    }
    # 告警元数据**不进产物**，只给 main() 打对账用
    meta = {
        "shot_missing": not shot_field.strip(),
        "shot_miss": shot_miss,
        "motion_miss": motion_miss,
        "timecoded": len(tc_parts) >= 2,
        "constraints": constraint_names,
    }
    return prompts, meta


# --------------------------------------------------------------------------- #
# 连续性锁（vendor/drama-skills/.../continuity-lock.md）：锁面逐字在场校验
# --------------------------------------------------------------------------- #

#: 「## 连续性锁」节里的一行：`- [LOCK1] 深蓝旧夹克｜锁面：深蓝旧夹克｜镜头：全集`
_LOCK_LINE = re.compile(
    r"^\s*[-*]\s*\[(LOCK[-\w]*)\]\s*(.*?)\s*[｜|]\s*锁面\s*[:：]\s*(.+?)\s*[｜|]\s*镜头\s*[:：]\s*(.+?)\s*$"
)

#: 锁面前若出现这些词，说明是「不要出现它」，不算锁面在场
_NEG_MARKERS = ("不要", "不能", "没有", "避免", "不出现", "不该")


def parse_locks(text):
    """「## 连续性锁」节 → [{'id','name','face','shots'}]

    - `face`：必须被**逐字**带进提示词正文的最小词组（通常是「颜色 + 材质/形制 + 物体」）。
    - `shots`：`None` 表示全集；否则 `set(镜号 int)`。
    """
    body = csp._section(text, "连续性锁")
    locks = []
    for line in body.splitlines():
        line = line.strip()
        if not line.startswith(("-", "*")):
            continue
        m = _LOCK_LINE.match(line)
        if not m:
            continue
        lid, name, face, scope = m.groups()
        face = face.strip()
        name = name.strip() or face
        scope = scope.strip()
        if scope in ("全集", "全部", "所有", "ALL", "all"):
            shots = None
        else:
            shots = set()
            for tok in re.split(r"[、,，\s]+", scope):
                tok = tok.strip().lstrip("S").lstrip("s")
                if tok.isdigit():
                    shots.add(int(tok))
            if not shots:
                shots = None
        locks.append({"id": lid.strip(), "name": name, "face": face, "shots": shots})
    return locks


def _negated(text, pos):
    """锁面命中位置往前 6 字内是否出现负面词。"""
    before = text[max(0, pos - 6):pos]
    return any(n in before for n in _NEG_MARKERS)


def _lock_present(face, text):
    """锁面是否**正面**出现在 text 里。

    - 含英文字母的锁面：忽略大小写 + 词边界（粘词不算：`pale blue knit`
      不被 `pale blue knitwear` 满足）。
    - 纯中文锁面：子串匹配（中文不分词），负面词后紧跟的不算。
    """
    if not face or not text:
        return False
    if re.search(r"[A-Za-z]", face):
        pat = re.compile(r"(?<![A-Za-z0-9])" + re.escape(face) + r"(?![A-Za-z0-9])", re.I)
        for m in pat.finditer(text):
            if not _negated(text, m.start()):
                return True
        return False
    idx = text.find(face)
    while idx >= 0:
        if not _negated(text, idx):
            return True
        idx = text.find(face, idx + 1)
    return False


def check_covers(text, shots):
    """SEG 全覆盖对账（镜头认领节拍，vendor/shuohao-skills novel-storyboard）。

    每个 SEG（「## 剧本切分总账」）至少被一个镜头的 `exec.covers` 认领，无遗漏、无未知；
    镜头 covers 的 SEG 首次出现顺序应跟总账一致（回头也算问题，硬失败）。
    旧稿没写总账时返回 []（不查）。
    """
    ledger = csp.parse_ledger(text)
    if not ledger:
        return []
    segs = list(ledger.keys())
    covered = {}
    order = []   # 按镜头 num 顺序，covers 的 SEG 首次出现序列
    for s in sorted(shots, key=lambda x: x["num"]):
        cov = (s["exec"].get("covers") or "").strip()
        for seg in re.findall(r"SEG-\d+", cov):
            covered.setdefault(seg, []).append(s["num"])
            if seg not in [x for x, _ in order]:
                order.append((seg, s["num"]))
    problems = []
    for seg in segs:
        if seg not in covered:
            problems.append("SEG %s（%s）没有任何镜头 covers" % (seg, ledger[seg]))
    for seg in covered:
        if seg not in ledger:
            problems.append("镜头 covers 了总账里没有的 %s" % seg)
    seen_order = [segs.index(seg) for seg, _ in order if seg in segs]
    if seen_order != sorted(seen_order):
        problems.append("covers 的 SEG 顺序回头了（%s）"
                        % "、".join(seg for seg, _ in order))
    return problems


# --------------------------------------------------------------------------- #
# 词库对齐（oip-visual-v2，vendor/NanmiCoder open-image-prompts）
# --------------------------------------------------------------------------- #

def load_taxonomy():
    """读 references/taxonomy/oip-visual-v2.json → {维度key: [label 字典...]}。

    生图语料 185 标签，是「怎么写好生图提示词」的封闭词表。读不到文件返回 {}。
    """
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "references", "taxonomy", "oip-visual-v2.json")
    if not os.path.isfile(path):
        return {}
    with io.open(path, encoding="utf-8") as f:
        data = json.load(f)
    return {d["key"]: d["labels"] for d in data["dimensions"]}


def parse_style_card(text):
    """解析「## 视觉风格卡」节 → 卡名列表。没这节返回 []。

    SOP ② 要求写稿前先过 shoot-baseline §六 四问 + 从 39 张卡选一张（模板 F）。
    """
    body = csp._section(text, "视觉风格卡")
    cards = []
    for line in body.splitlines():
        line = line.strip()
        if not line or not line.startswith("-"):
            continue
        m = re.match(r"^[-*]\s*(?:style_card|风格卡)\s*[:：]\s*(.+?)\s*$", line)
        if m and m.group(1).strip():
            cards.append(m.group(1).strip())
            continue
        name = line.lstrip("-* ").strip()
        if name and not name.lower().startswith(("style_card", "风格卡")):
            cards.append(name)
    return cards


def parse_vocab_alignment(text):
    """解析「## 词库对齐」节 → {S01: {'光线': [...], '镜头': [...], '景别': [...]}}。

    写稿前必须先跑 `taxonomy_lookup.py` 查词，把每镜选用的标准词写进这一节；
    没有这一节或光线词不在词库 → 编译直接拒（防止「先凭脑子写、事后才对照」）。
    """
    body = csp._section(text, "词库对齐")
    out = {}
    for line in body.splitlines():
        line = line.strip()
        if not line.startswith("-"):
            continue
        parts = [p.strip() for p in re.split(r"[｜|]", line.lstrip("-* "))]
        if not parts:
            continue
        sid = parts[0].strip("[] ")
        rec = {}
        for p in parts[1:]:
            m = re.match(r"(光线|构图|镜头|色彩|氛围|场景|主体|人物特征|质量标记|景别)\s*[:：]\s*(.+)", p)
            if m:
                rec[m.group(1)] = [x.strip() for x in
                                   re.split(r"[、,，/]", m.group(2)) if x.strip()]
        out[sid] = rec
    return out


#: 硬校验的维度（景别除外：ArcReel 的 9 个 shot_type 才是权威，OIP 生图词库覆盖不全）
VOCAB_DIMS = {
    "光线": "lighting",
    "构图": "composition",
    "镜头": "camera_lens",
    "色彩": "color_palette",
    "氛围": "mood",
    "场景": "scene",
    "主体": "subject_type",
    "人物特征": "human_attributes",
    "质量标记": "quality_flags",
}

#: 全局维度（不逐镜声明）：质量标记是「要避免」的反向清单
VOCAB_GLOBAL_DIMS = {"质量标记"}


def check_vocab_alignment(text, shots, taxonomy):
    """硬闸门：每镜七个维度都要声明，且每个词都必须落在 oip-visual-v2 对应词表内。"""
    if not taxonomy:
        return [], {}
    dim_sets = {k: {l["display"]["zh"] for l in taxonomy.get(v, [])}
                for k, v in VOCAB_DIMS.items()}
    vocab = parse_vocab_alignment(text)
    problems = []
    for s in shots:
        sid = "S%02d" % s["num"]
        if sid not in vocab:
            problems.append("%s 没有词库对齐声明" % sid)
            continue
        rec = vocab[sid]
        for dim, allowed in dim_sets.items():
            if dim in VOCAB_GLOBAL_DIMS:
                continue  # 全局维度单独查
            words = rec.get(dim, [])
            if not words:
                problems.append("%s 缺「%s」维度声明" % (sid, dim))
                continue
            bad = [w for w in words if w not in allowed]
            if bad:
                problems.append("%s %s词不在词库：%s" % (sid, dim, "、".join(bad)))
    # 全局维度（质量标记 = 反向 Avoid 清单）
    for dim in VOCAB_GLOBAL_DIMS:
        allowed = dim_sets.get(dim, set())
        words = vocab.get("GLOBAL", {}).get(dim, [])
        if not words:
            problems.append("缺全局「%s」声明（GLOBAL 行）" % dim)
            continue
        bad = [w for w in words if w not in allowed]
        if bad:
            problems.append("全局 %s词不在词库：%s" % (dim, "、".join(bad)))
    return problems, dim_sets


def taxonomy_report(shots, taxonomy):
    """打印词库对齐参考：这一集实际用的景别/光线词，对照 oip-visual-v2 词表。

    只报告、不阻断。运镜无词库（生图没有运镜），ArcReel 16 值见 skill-bridge 模板 B。
    """
    if not taxonomy:
        return
    framing = [l["display"]["zh"] for l in taxonomy.get("composition", [])
               if l.get("group") == "framing"]
    lighting = [l["display"]["zh"] for l in taxonomy.get("lighting", [])]
    lens = [l["display"]["zh"] for l in taxonomy.get("camera_lens", [])]
    print("\n词库对齐参考（oip-visual-v2 · 生图语料 185 标签 · 只报告不阻断）：")
    print("  景别可写：%s" % " / ".join(framing))
    print("  光线可写：%s" % " / ".join(lighting))
    print("  镜头可写：%s" % " / ".join(lens))
    for s in shots:
        ex = s["exec"]
        head = (ex.get("shot") or "").split("，")[0].split(",")[0].strip()
        light = (ex.get("light") or "").strip()
        f_hit = "✅" if any(h in head for h in framing) else "⚠️"
        l_hit = "✅" if any(h in light for h in lighting) else "⚠️"
        print("  %s 分镜 %02d 景别「%s」  %s 光线「%s」"
              % (f_hit, s["num"], head, l_hit, light[:40]))
    print("  （⚠️ = 用词不在生图词库里，考虑对齐词表；运镜无词库，ArcReel 16 值硬编码）")


# --------------------------------------------------------------------------- #
# 报告 + 入口
# --------------------------------------------------------------------------- #

def main():
    ap = argparse.ArgumentParser(description="生产稿 → image_prompt / video_prompt")
    ap.add_argument("source", help="导演生产稿 .md")
    ap.add_argument("--episode", type=int, required=True)
    ap.add_argument("--out", help="写 JSON 到哪；不给则只打印")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-template-check", action="store_true",
                    help="跳过模板 A/B/E/G 落实检查；必须同时给 --legacy（只给旧生产稿兜底）")
    ap.add_argument("--legacy", action="store_true",
                    help="旧项目兜底；新项目不许用 --skip-template-check")
    ap.add_argument("--shot-ledger", default=None,
                    help="镜头账本；写进提示词来源指纹，供 run_gates 校验")
    ap.add_argument("--provenance-out", default=None,
                    help="来源指纹输出路径；默认与 --out 同目录的 prompts_provenance.json")
    args = ap.parse_args()

    if args.skip_template_check and not args.legacy:
        raise SystemExit("❌ 新项目不许跳过模板 A/B/E/G 检查；确属旧稿兜底请同时加 --legacy。")

    if not os.path.isfile(args.source):
        raise SystemExit("❌ 找不到 %s" % args.source)
    text = csp._read(args.source)

    # ⛔ 硬性闸门：生产稿没落实模板 A/B/E/G 就不许编译提示词
    if not args.skip_template_check:
        rows, unmatched, failed = ctpl.audit(text)
        if failed or unmatched:
            print(ctpl.format_report(rows, unmatched, failed))
            raise SystemExit(
                "❌ 模板落实检查未通过：先补 A/B/E/G（表演维度 / 运镜构图 / 首帧连续 / 真实尺度）再编译。\n"
                "   只给旧生产稿兜底时才用 --skip-template-check。")
    chars = csp.parse_anchors(text, "人物档案锚")
    scenes = csp.parse_anchors(text, "场景档案锚")
    props = csp.parse_anchors(text, "道具/资产锚")
    missing = []
    if not chars:
        missing.append("## 人物档案锚（CHARACTER ANCHORS）")
    if not scenes:
        missing.append("## 场景档案锚（SCENE ANCHORS）")
    if missing:
        raise SystemExit(
            "❌ 未找到 %s 一节（或该节没有任何 `- [C1] …` / `- [S1] …` 锚行）——"
            "无法把锚 ID 换成真名，会泄漏原始 ID 进 prompt。请补全锚区后再编译。"
            % " / ".join(missing))
    anchors = {}
    anchors.update(chars)
    anchors.update(scenes)
    anchors.update(props)
    used = set(re.findall(r"(?<![A-Za-z0-9])([CSP]\d+)(?![0-9])", text))
    unregistered = sorted(a for a in used if a not in anchors)
    if unregistered:
        print("⚠️ 未登记的锚：%s（保留原文，未替换成真名）" % ", ".join(unregistered))
    parsed = csp.parse_shots(text)
    # 解析器正在演进：新版返回 (shots, unmatched)，旧版只返回 shots。两种都接。
    if isinstance(parsed, tuple):
        shots, unmatched = parsed
    else:
        shots, unmatched = parsed, []
    if unmatched:
        print("⚠️ 有 %d 个 `### 分镜` 行没被解析，不会进入 prompts：" % len(unmatched))
        for ln, raw in unmatched[:5]:
            print("   第 %s 行：%s" % (ln, raw))
    if not shots:
        raise SystemExit("❌ 没解析到逐镜块 —— 检查 `### 分镜 NN ｜ …` 那行")

    # SEG 全覆盖对账（镜头认领节拍）：每个 SEG 必须被至少一个镜头 covers，无遗漏、无未知
    cover_problems = check_covers(text, shots)
    if cover_problems:
        print("❌ SEG 全覆盖对账失败：")
        for p in cover_problems:
            print("   - " + p)
        raise SystemExit(
            "❌ 镜头 covers 没覆盖全剧本：每个 SEG 必须被至少一个镜头的 exec.covers 认领（v52 铁律三「全覆盖不截断」）。")

    # 词库对齐硬闸门：写稿前必须查词并声明，光线词必须落在 oip-visual-v2 词表内
    taxonomy = load_taxonomy()
    vocab_problems, dim_sets = check_vocab_alignment(text, shots, taxonomy)
    if vocab_problems:
        print("❌ 词库对齐闸门失败：")
        for p in vocab_problems:
            print("   - " + p)
        for dim, allowed in dim_sets.items():
            print("   词库%s词：%s" % (dim, "、".join(sorted(allowed))))
        raise SystemExit(
            "❌ 生产稿没做词库对齐：先跑 `python scripts/taxonomy_lookup.py --dim 光线/构图/镜头/色彩/氛围/场景/主体` 查词，"
            "在生产稿加「## 词库对齐」节逐镜声明七维用词，再编译。")
    print("\n✅ 词库对齐：%d 镜九维全部声明且用词合法" % len(shots))

    out = {}
    seen_titles = {}
    enum_warn = 0
    missing_shot = 0
    ledger_by_id = {}
    if args.shot_ledger:
        if not os.path.isfile(args.shot_ledger):
            raise SystemExit("❌ 找不到镜头账本 %s" % args.shot_ledger)
        ledger_data = json.load(io.open(args.shot_ledger, encoding="utf-8"))
        ledger_by_id = {s["shot_id"]: s for s in ledger_data.get("shots") or []}
    locks = parse_locks(text)     # 逐秒动作要回填锁面，必须先解析
    constraint_defaults = parse_constraint_defaults(text)
    print("%-8s %-8s %-22s %-15s %s" % ("镜", "生产稿景别/运镜", "", "", ""))
    print("-" * 88)
    for s in shots:
        sid = "E%dS%02d" % (args.episode, s["num"])
        if sid in out:      # 重号时 dict 索引会**静默覆盖**前一镜 —— 宁可停，不产错数据
            raise SystemExit(
                "❌ 镜号重号：%s（「分镜 %02d｜%s」与「分镜 %02d｜%s」）—— "
                "后一镜会覆盖前一镜，已拒绝编译；请把镜号改成唯一值"
                % (sid, s["num"], seen_titles[sid], s["num"], s["title"]))
        own_constraints = cprof.normalize((s.get("exec") or {}).get("constraints", ""))
        cons = cprof.normalize(constraint_defaults + own_constraints)
        rec = ledger_by_id.get(sid)
        pr, meta = build_prompts(s, anchors, locks, cons, rec)
        out[sid] = pr
        seen_titles[sid] = s["title"]
        typ, mot, _ = split_shot(s["exec"].get("shot", ""))
        comp = pr["image_prompt"]["composition"]
        vp = pr["video_prompt"]
        flags = []
        if meta["shot_missing"]:
            missing_shot += 1
            flags.append("⚠️ 缺 shot")
        else:
            if meta["shot_miss"] is not None:      # pick() 没命中任何关键词（不是"结果不在枚举表"）
                enum_warn += 1
                flags.append('⚠️ 枚举外："%s" → %s' % (meta["shot_miss"], comp["shot_type"]))
            if meta["motion_miss"]:
                enum_warn += 1
                flags.append('⚠️ 运镜枚举外："%s" → %s' % (meta["motion_miss"], vp["camera_motion"]))
        if comp["shot_type"] not in VALID_SHOT or vp["camera_motion"] not in VALID_MOTION:
            flags.append("⚠️ 枚举越界")            # 兜底：映射表本身写错时才会触发
        flag = "".join("  " + f for f in flags)
        print("%-8s %-16s → %-20s %-15s%s"
              % (sid, typ + "/" + (mot or "-"), comp["shot_type"], vp["camera_motion"], flag))
        if not pr["image_prompt"]["scene"]:
            print("        ⚠️ scene 为空")
        if comp["lighting"].startswith("（生产稿未给光"):
            print("        ⚠️ 缺照明 → 检查 exec.light")

    # 主体绑定硬闸门（编译后）：speaker 镜先写说话人、reaction 镜先写反应人；
    # 同场景相邻镜不能逐字相同；image_prompt 必须有文字抑制。
    if ledger_by_id:
        subj_problems = check_subject_binding(
            out, shots, ledger_by_id, anchors, args.episode,
            require_text_guard=False)
        if subj_problems:
            print("\n❌ 主体绑定校验失败：")
            for p in subj_problems:
                print("   - " + p)
            raise SystemExit(
                "❌ image_prompt 没绑定本镜主体：speaker 镜必须是说话人，"
                "reaction 镜必须是反应人，同场景相邻镜不能逐字相同。")
        print("\n✅ 主体绑定：%d 镜主体/顺序/去重全部通过" % len(out))
    else:
        print("\n⚠️ 未提供 --shot-ledger，跳过主体绑定校验（新项目必须提供）")

    # 逐秒动作校验（编译后硬闸门）：时间线有几拍，action 就必须带几个时间码。
    # 防止「表演节拍审计过了，但编译时把节拍丢了」—— 闸门不能是死文档。
    beat_problems = []
    timecoded_shots = 0
    for s in shots:
        sid = "E%dS%02d" % (args.episode, s["num"])
        pr = out.get(sid)
        if not pr:
            continue
        timeline = parse_timeline(s["raw"])
        tc_parts = _timecode_action(timeline, anchors)
        if len(tc_parts) < 2:
            continue
        timecoded_shots += 1
        beat_problems.extend(
            check_timecode_coverage(sid, timeline, pr["video_prompt"]["action"], anchors))
    if beat_problems:
        print("\n❌ 逐秒动作校验失败：")
        for p in beat_problems:
            print("   - " + p)
        raise SystemExit(
            "❌ 内部时间线有节拍没编进 video_prompt.action —— "
            "表演闸门会过，但视频模型拿不到逐秒动作。检查 build_prompts() 的时间线解析。")
    if timecoded_shots:
        print("\n✅ 逐秒动作：%d 镜已按内部时间线编译时间码" % timecoded_shots)

    # 连续性锁校验（编译后）：生产稿声明了锁面，编译出的提示词正文必须逐字带上。
    # 这是硬闸门——声明了锁却漏了，等于锁失效，宁可停也不产出一致性漂移的片。
    if locks:
        nums = {s["num"]: "E%dS%02d" % (args.episode, s["num"]) for s in shots}
        lock_problems = []
        for lk in locks:
            targets = lk["shots"] if lk["shots"] is not None else set(nums)
            for n in sorted(targets):
                sid = nums.get(n)
                if sid is None:
                    lock_problems.append("锁 %s《%s》指向不存在的镜号 %02d" % (lk["id"], lk["name"], n))
                    continue
                scene = out[sid]["image_prompt"]["scene"]
                action = out[sid]["video_prompt"]["action"]
                if _lock_present(lk["face"], scene) or _lock_present(lk["face"], action):
                    continue
                lock_problems.append(
                    "锁 %s《%s》锁面「%s」未出现在 %s 的 image_prompt.scene / video_prompt.action"
                    % (lk["id"], lk["name"], lk["face"], sid))
        if lock_problems:
            print("\n❌ 连续性锁校验失败：")
            for p in lock_problems:
                print("   - " + p)
            raise SystemExit(
                "❌ 锁面漏了：生产稿声明了连续性锁，但编译出的提示词正文没带上锁面。"
                "把锁面逐字补进对应镜头的 exec（subject / scene_anchor / first_frame）再编译。")
        print("\n✅ 连续性锁：%d 把全部命中" % len(locks))

    # 风格卡检查（告警式，不误伤旧稿）：生产稿有没有声明用了哪张卡
    cards = parse_style_card(text)
    if cards:
        print("\n✅ 风格卡：%s" % " / ".join(cards))
    else:
        print("\n⚠️ 未声明风格卡——SOP ② 要求先过 shoot-baseline §六 四问 + 从 39 张卡选一张（模板 F 灌 instructions）。")

    taxonomy_report(shots, taxonomy)

    n_shot = len({v["image_prompt"]["composition"]["shot_type"] for v in out.values()})
    n_mot = len({v["video_prompt"]["camera_motion"] for v in out.values()})
    print("-" * 88)
    if enum_warn or missing_shot:
        print("共 %d 镜 ｜ 用到 %d 种景别 / %d 种运镜（⚠️ 有降级）"
              % (len(out), n_shot, n_mot))
        if enum_warn:
            print("  ⚠️ 枚举外 %d 处 —— 已降级为合法枚举（ArcReel 不会报错，但你要的景别/运镜已丢）"
                  % enum_warn)
        if missing_shot:
            print("  ⚠️ 缺 shot %d 镜 —— 已按 Medium Shot / Static 兜底" % missing_shot)
    else:
        print("共 %d 镜 ｜ 用到 %d 种景别 / %d 种运镜（枚举内合法）" % (len(out), n_shot, n_mot))

    if args.dry_run or not args.out:
        print("\n--- 前 2 镜预览 ---")
        for k in list(out)[:2]:
            print(json.dumps({k: out[k]}, ensure_ascii=False, indent=1))
        print("（--dry-run：未写文件）")
        return

    io.open(args.out, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=1))
    print("\n✅ 已写 %s" % args.out)

    def _sha(path):
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    provenance = {
        "schema_version": 1,
        "source": "compile_prompts",
        "production": os.path.abspath(args.source),
        "production_sha256": _sha(args.source),
        "prompts": os.path.abspath(args.out),
        "prompts_sha256": _sha(args.out),
        "shot_ledger": os.path.abspath(args.shot_ledger) if args.shot_ledger else None,
        "shot_ledger_sha256": _sha(args.shot_ledger) if args.shot_ledger else None,
        "shots": len(out),
        "anchor_style": "plain",
        "legacy": bool(args.legacy),
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    prov_path = args.provenance_out or os.path.join(
        os.path.dirname(os.path.abspath(args.out)), "prompts_provenance.json")
    io.open(prov_path, "w", encoding="utf-8").write(
        json.dumps(provenance, ensure_ascii=False, indent=1))
    print("✅ 来源指纹：%s" % prov_path)
    print("   灌进正式脚本：`patch_episode_script`（fields 必须**嵌套对象**，点号路径被拒）"
          "—— 见 references/free-mode.md §1.2")


if __name__ == "__main__":
    main()
