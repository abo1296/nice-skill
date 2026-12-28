# -*- coding: utf-8 -*-
"""组装 `instructions` 附加指令，并可选择直接带着它调用 ArcReel 的生成工具。

背景：ArcReel 的 `plan_episodes` / `generate_script_plan` / `generate_episode_script`
都接受一个 `instructions` 参数——**原样注入提示词末尾的「附加指令」分节，最长 4000 字符**。
这是导演层设计唯一能真正落地的通道之一（另两条是 `patch_episode_script` 与改模板）。

模板正文的唯一真相源是 `references/skill-bridge.md` 里的 `#### 模板 X ·` 下的代码块，
本脚本直接解析它，不复制一份。

用法:
    # 只看拼装结果与字数（不调工具）
    python build_instructions.py A B E --print

    # 带上【模板 F · 视觉规格】（每片不同，所以从文件读，见 --extra）
    python build_instructions.py A B E --extra style-spec.txt --print

    # 带上去调工具
    python build_instructions.py A B E --call generate_episode_script --project X --episode 1
    python build_instructions.py C D   --call generate_script_plan    --project X --episode 1

模板与工具的对应关系（别灌错地方）:
    generate_episode_script ← A 表演纪律 / B 运镜与构图 / E 首帧与跨镜连续 / F 视觉规格
                              （它写出 image_prompt / video_prompt，衔接问题在这一层解决）
    generate_script_plan    ← C 叙事与切分纪律 / D 节奏纪律
                              （它切分镜、定台词归属）

⚠️ 字符预算（4000 硬上限）：A+B+E = 3541（v3.6.119 实测），所以 F 必须 ≤ 459 字符。
   每次改完模板 A–E，用 `python build_instructions.py A B E --print` 重新核对，不要沿用旧数字。
⚠️ F 为什么走 --extra 而不像 A–E 那样写在 skill-bridge.md 里：
   它**每部片不同**（从 39 张风格卡里选 1 张填出来），不是通用纪律。骨架与两个填好的
   例子在 `skill-bridge.md` 【模板 F】，但那个代码块是**骨架**（含 `<>` 占位），不能直接灌。
"""
import io
import os
import re
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRIDGE_MD = os.path.join(SKILL_DIR, "references", "skill-bridge.md")

MAX_CHARS = 4000
"""ArcReel 对 instructions 的硬上限；超了工具直接报错。"""

_TOOL_TEMPLATES = {
    "generate_episode_script": ("A", "B", "E"),
    "generate_script_plan": ("C", "D"),
}
"""每个工具该灌哪些模板——用 --call 时若带了不匹配的模板会警告。

A 表演纪律 / B 运镜与构图 / E 首帧与跨镜连续  → generate_episode_script（它写出 image_prompt / video_prompt）
C 叙事与切分纪律 / D 节奏纪律                  → generate_script_plan（它切分镜、定台词归属）
"""


def load_templates():
    """从 skill-bridge.md 解析出 {字母: 模板正文}。"""
    text = io.open(BRIDGE_MD, encoding="utf-8").read()
    # 形如 `#### 模板 A · 表演纪律 → \`generate_episode_script\``，正文是紧随其后的代码块
    pattern = re.compile(
        r"^####\s+模板\s+(?P<key>[A-Z])\s*·.*?\n(?:.*?\n)*?```[^\n]*\n(?P<body>.*?)\n```",
        re.MULTILINE | re.DOTALL,
    )
    found = {}
    for m in pattern.finditer(text):
        found[m.group("key")] = m.group("body").strip()
    if not found:
        raise SystemExit("❌ 没能从 %s 解析出任何模板，检查 `#### 模板 X ·` 与代码块的格式" % BRIDGE_MD)
    return found


def build(keys, templates):
    parts = []
    for k in keys:
        k = k.upper()
        if k not in templates:
            raise SystemExit("❌ 没有模板 %s（可选：%s）" % (k, ", ".join(sorted(templates))))
        parts.append(templates[k])
    return "\n\n".join(parts)


def main():
    argv = sys.argv[1:]
    if not argv:
        print(__doc__)
        return
    # ⚠️ flag 的**取值**不能算模板名。以前只按 `startswith("--")` 过滤，
    # 于是 `--call generate_script_plan --project duangong` 里的
    # `generate_script_plan` / `duangong` 会被当成模板 → 报「没有模板 DUANGONG」。
    _VALUE_FLAGS = ("--call", "--project", "--episode", "--source", "--characters", "--extra")
    keys = []
    _skip_next = False
    for a in argv:
        if _skip_next:
            _skip_next = False
            continue
        if a in _VALUE_FLAGS:
            _skip_next = True
            continue
        if a.startswith("--"):
            continue
        keys.append(a)
    templates = load_templates()
    text = build(keys, templates)

    # --extra：读一份「每片不同」的外部模板（典型是【模板 F · 视觉规格】，
    # 从 39 张风格卡里选 1 张填出来）。它不能像 A–E 那样硬编码进 skill-bridge.md。
    if "--extra" in argv:
        p = argv[argv.index("--extra") + 1]
        try:
            extra = io.open(p, encoding="utf-8").read().strip()
        except OSError as e:
            raise SystemExit("❌ 读不到 --extra 文件 %s：%s" % (p, e))
        if extra:
            text = text + "\n\n" + extra
            print("＋ --extra %s（%d 字符）" % (p, len(extra)))

    n = len(text)
    print("模板 %s ｜ %d / %d 字符%s" % (
        "+".join(k.upper() for k in keys), n, MAX_CHARS,
        "  ⚠️ 超限，工具会报错" if n > MAX_CHARS else "  ✓"))

    if "--call" not in argv:
        print("\n" + "=" * 60)
        print(text)
        print("=" * 60)
        print("\n（加 --call <工具名> --project <项目> [--episode N] 可直接调用）")
        return

    if n > MAX_CHARS:
        raise SystemExit("❌ 超限 %d 字符，先精简模板再调" % (n - MAX_CHARS))

    tool = argv[argv.index("--call") + 1]
    project = argv[argv.index("--project") + 1] if "--project" in argv else None
    episode = int(argv[argv.index("--episode") + 1]) if "--episode" in argv else None
    if not project:
        raise SystemExit("❌ 缺少 --project")

    expected = _TOOL_TEMPLATES.get(tool)
    if expected and set(k.upper() for k in keys) - set(expected):
        print("⚠️ %s 通常灌 %s，你带了 %s —— 确认没灌错地方"
              % (tool, "/".join(expected), "+".join(k.upper() for k in keys)))

    # mcp.py 就在本脚本同目录（2026-10-16 从 <WORK_ROOT> 收进 skill，去掉硬编码路径）
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import mcp  # noqa: E402

    args = {"project": project, "instructions": text}
    if episode is not None:
        args["episode_id"] = episode
    r = mcp.call(tool, args)
    print("\n调用 %s →" % tool)
    import json
    print(json.dumps(r, ensure_ascii=False)[:800])


if __name__ == "__main__":
    main()
