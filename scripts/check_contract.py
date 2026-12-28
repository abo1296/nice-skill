# -*- coding: utf-8 -*-
"""ArcReel 成品剧本契约自检 —— 投递前的确定性检查。

用法:
    python check_contract.py <剧本路径> [--source <原始剧本>] [--characters A,B,C]

检查项（对应 references/arcreel-contract.md）:
    1  首行只有集号标题；全文无「钩子：」行
    2  无 markdown / 表格 / 分隔线 / emoji / △
    3  场次标题格式正确且编号递增
    4  台词为「说话人独占行 + 下一行台词」；说话人行无冒号；台词行无引号、无独立情绪标注
    5  画面描述无空泛词黑名单
    6  画面描述与原始剧本连续重叠 < 8 汉字（--source 时启用）
    7  台词 speaker 已全局列出（--characters 时校验白名单）

退出码: 0 = 全部通过（可有警告）；1 = 存在 ERROR。
"""
import io
import re
import sys

# ---------------------------------------------------------------- 词表

# 空泛词 / 模型噪声（官方称 cinematic/beautiful/high quality 类为 model noise）
EMPTY_WORDS = [
    "电影感", "氛围感", "高级感", "唯美", "史诗级", "震撼", "大片质感", "质感拉满",
    "光影神秘", "气氛紧张", "场面震撼", "极具张力", "视觉冲击力", "电影级",
    "cinematic", "beautiful", "high quality", "epic", "stunning",
]

# markdown / 排版符号
MD_LINE_RE = re.compile(r"^\s*(#{1,6}\s|>\s|[-*+]\s|\|\s*:?-{2,}|```|\*\*|__)")
MD_INLINE_RE = re.compile(r"(\*\*.+?\*\*|`.+?`|\[.+?\]\(.+?\))")
TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
HR_RE = re.compile(r"^\s*([-*_])\1{2,}\s*$")
EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF"
    "\U00002190-\U000021FF\U00002B00-\U00002BFF\uFE0F]"
)

# 场次 / 集头
EPISODE_RE = re.compile(r"^第\s*\d+\s*集[\s　]")
# 「说话人：台词」同行写法
ONELINE_DLG_RE = re.compile(r"^([^\s：:，。！？、；\"'“”]{1,8})[：:]\s*\S")
SCENE_RE = re.compile(r"^第\s*(\d+)\s*场[\s　]")

# 中文串
HAN_RE = re.compile(r"[\u4e00-\u9fff]")
QUOTE_CHARS = "\"'“”‘’「」『』"

BAN_LEN = 8  # 铁律五：连续重叠 ≥8 汉字 = 判搬运


# ---------------------------------------------------------------- 解析

def read_lines(path):
    return [ln.rstrip() for ln in io.open(path, encoding="utf-8").read().splitlines()]


def classify(lines):
    """把行分成 集头/场次/说话人/台词/画面描述。沿用 fill_utterances.py 的说话人判定。

    ⚠️ 说话人行的**下一行是台词**，必须单独标成 `dialogue` 消费掉。
    否则台词行会掉进 `desc`，被铁律五（搬运）/铁律六（空泛词）误检 ——
    而台词按铁律四是「逐字照搬」的内容资产，本就不适用这两条。
    """
    items = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        s = ln.strip()
        if not s:
            i += 1
            continue
        if EPISODE_RE.match(s):
            items.append(("episode", i, s, None))
            i += 1
        elif SCENE_RE.match(s):
            items.append(("scene", i, s, None))
            i += 1
        elif is_speaker_line(lines, i):
            items.append(("speaker", i, s, lines[i + 1].strip()))
            items.append(("dialogue", i + 1, lines[i + 1].strip(), None))
            i += 2
        else:
            items.append(("desc", i, s, None))
            i += 1
    return items


def is_speaker_line(lines, i):
    """说话人独占行：短、不以标点收尾、下一行非空、非集头/场次/标题符号。"""
    ln = lines[i].strip()
    if not ln or len(ln) > 8:
        return False
    if re.search(r"[。！？…，、；：\"'“”「」『』]$", ln):
        return False
    if ln.startswith("第") or "【" in ln or "】" in ln:
        return False
    return i + 1 < len(lines) and bool(lines[i + 1].strip())


# ---------------------------------------------------------------- 检查

def check_header(items, lines):
    errs = []
    if not lines or not lines[0].strip():
        errs.append("首行为空 —— 第一行必须是 `第N集 <标题>`")
    elif not EPISODE_RE.match(lines[0].strip()):
        errs.append("首行不是集号标题: %r" % lines[0][:40])
    # 钩子行
    for i, ln in enumerate(lines):
        if re.match(r"^\s*钩子\s*[:：]", ln):
            errs.append("第 %d 行是「钩子：」行 —— ArcReel 会把它当正文生成多余分镜" % (i + 1))
    return errs


def check_markup(lines):
    errs = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s:
            continue
        if MD_LINE_RE.match(ln) or HR_RE.match(ln):
            errs.append("第 %d 行含 markdown 结构: %r" % (i + 1, s[:40]))
        elif MD_INLINE_RE.search(ln):
            errs.append("第 %d 行含 markdown 行内标记: %r" % (i + 1, s[:40]))
        elif TABLE_ROW_RE.match(ln):
            errs.append("第 %d 行是表格行: %r" % (i + 1, s[:40]))
        if EMOJI_RE.search(ln):
            errs.append("第 %d 行含 emoji: %r" % (i + 1, s[:40]))
        if "△" in ln:
            errs.append("第 %d 行含 △: %r" % (i + 1, s[:40]))
    return errs


def check_scenes(items):
    errs = []
    nums = []
    for kind, ln_no, s, _ in items:
        if kind == "scene":
            nums.append((int(SCENE_RE.match(s).group(1)), ln_no, s))
    if not nums:
        errs.append("没有识别到任何场次标题 —— 需要 `第N场 <地点>·<时间>`")
        return errs
    for k, (n, ln_no, s) in enumerate(nums):
        if n != k + 1:
            errs.append("第 %d 行场次编号跳号: 期望 第%d场，实际 %r" % (ln_no + 1, k + 1, s[:30]))
        if "·" not in s:
            errs.append("第 %d 行场次标题缺少「·」分隔地点与时间: %r" % (ln_no + 1, s[:30]))
    return errs


def check_dialogue(items):
    errs = []
    speakers = []
    for kind, ln_no, s, nxt in items:
        if kind != "speaker":
            continue
        speakers.append(s)
        if "：" in s or ":" in s:
            errs.append("第 %d 行说话人带冒号 —— 必须「说话人独占一行」: %r" % (ln_no + 1, s))
        for q in QUOTE_CHARS:
            if s.startswith(q):
                errs.append("第 %d 行说话人以引号开头: %r" % (ln_no + 1, s))
        # 台词行检查
        if nxt and nxt[0] in QUOTE_CHARS:
            errs.append("第 %d 行台词以引号开头 —— 会与小说对话写法混淆: %r" % (ln_no + 2, nxt[:30]))
        if nxt and re.fullmatch(r"[（(][^）)]{1,20}[）)]", nxt.strip()):
            errs.append("第 %d 行是独立情绪标注 —— 情绪应挪进画面描述: %r" % (ln_no + 2, nxt[:30]))
    return errs, speakers


def check_oneline_dialogue(lines):
    """抓「说话人：台词」同行写法 —— 补词脚本解析不出，ArcReel 也读不到说话人。"""
    errs = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or EPISODE_RE.match(s) or SCENE_RE.match(s) or s.startswith("第"):
            continue
        if re.match(r"^钩子\s*[:：]", s):   # 已由 check_header 单独报出
            continue
        m = ONELINE_DLG_RE.match(s)
        if m:
            errs.append("第 %d 行疑似「说话人：台词」同行写法 —— 必须说话人独占一行: %r"
                        % (i + 1, s[:40]))
    return errs


def check_empty_words(items):
    errs = []
    for kind, ln_no, s, _ in items:
        if kind != "desc":
            continue
        for w in EMPTY_WORDS:
            if w.lower() in s.lower():
                errs.append("第 %d 行画面描述含空泛词「%s」—— 换成可观察的物理细节" % (ln_no + 1, w))
    return errs


def check_verbatim(items, source_text):
    """铁律五：画面描述与原文连续重叠 ≥8 汉字 = 判搬运。"""
    errs = []
    if not source_text:
        return errs
    src = re.sub(r"\s+", "", source_text)
    for kind, ln_no, s, _ in items:
        if kind != "desc":
            continue
        flat = re.sub(r"\s+", "", s)
        hits = set()
        for m in re.finditer(r"[\u4e00-\u9fff]{%d,}" % BAN_LEN, flat):
            run = m.group(0)
            for k in range(len(run) - BAN_LEN + 1):
                frag = run[k:k + BAN_LEN]
                if frag in src:
                    hits.add(frag)
        if hits:
            sample = "、".join(sorted(hits)[:3])
            errs.append("第 %d 行画面描述搬运原文 ≥8 汉字: %s —— 翻成画面" % (ln_no + 1, sample))
    return errs


def check_characters(speakers, allow):
    errs = []
    if not allow:
        return errs
    for sp in sorted(set(speakers)):
        if sp not in allow and sp not in ("旁白", "画外音", "解说"):
            errs.append("说话人「%s」不在角色登记表内 —— ArcReel 会因 speaker 无所属而丢弃整条台词" % sp)
    return errs


# ---------------------------------------------------------------- 主流程

def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 1
    path = args[0]
    source_path = None
    allow = set()
    if "--source" in args:
        source_path = args[args.index("--source") + 1]
    if "--characters" in args:
        allow = {x.strip() for x in args[args.index("--characters") + 1].split(",") if x.strip()}

    lines = read_lines(path)
    items = classify(lines)
    source = io.open(source_path, encoding="utf-8").read() if source_path else ""

    errs = []
    errs += check_header(items, lines)
    errs += check_markup(lines)
    errs += check_oneline_dialogue(lines)
    errs += check_scenes(items)
    d_errs, speakers = check_dialogue(items)
    errs += d_errs
    errs += check_empty_words(items)
    errs += check_verbatim(items, source)
    errs += check_characters(speakers, allow)

    n_scene = sum(1 for k, _, _, _ in items if k == "scene")
    n_desc = sum(1 for k, _, _, _ in items if k == "desc")
    n_utt = sum(1 for k, _, _, _ in items if k == "speaker" and _)

    print("=" * 60)
    print("契约自检: %s" % path)
    print("=" * 60)
    print("场次 %d ｜ 画面描述段 %d ｜ 台词 %d 条 ｜ 说话人 %d 个"
          % (n_scene, n_desc, n_utt, len(set(speakers))))
    if source_path:
        print("原文比对: %s" % source_path)
    print("-" * 60)

    if errs:
        print("✗ 发现 %d 个问题：" % len(errs))
        for e in errs:
            print("  - " + e)
        print("-" * 60)
        print("结果: 不合格。修正后重跑。")
        return 1

    print("✓ 全部通过。")
    print("  提醒: 脚本查不到的三项请人工过 ——")
    print("    ① 台词条数 / 场次数是否与原始剧本一致")
    print("    ② 每段画面描述是否真的专业（光线/色温/可观察动作）")
    print("    ③ 每镜时长设计是否落在 ArcReel {4,6,8} 档位（见 references/duration-mapping.md）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
