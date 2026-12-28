# 静态扫底清单（改完 skill 后一次跑完）

> **起因**：2026-10-21 用户连续追问「还有没有」，因为每次只修刚列出的几条。
> 结论：**改 skill 不要挤牙膏**。每轮改完，按本清单一次扫完，再统一回复。

## 一、必跑（必须 0 告警）

```bash
cd <CLAUDE_CONFIG_DIR>\skills\nice-skill
python -m compileall -q scripts
python -m ruff check scripts tests --select F,E9 --output-format concise
python -m unittest discover -s tests     # 配方/对账/生产稿/来源指纹/主体绑定回归，纯 JSON，不出媒体
```

- `F` 抓未定义名、未使用导入、`%` 占位符数量不匹配（F507 曾导致崩）。
- `E9` 抓语法级错误。
- **F/E9 不清零，不回复「改完了」。**

## 二、bugbear（逐条看，不是全改）

```bash
python -m ruff check scripts --select B --output-format concise
```

判读规则：

| 规则 | 处理 |
|---|---|
| B904（except 里 raise 不带 from） | 风格，通常不改 |
| B905（zip 无 strict） | 风格，通常不改 |
| E741（变量名 `l`） | 风格，通常不改 |
| B007（循环变量未用） | 看上下文：若原意是漏了逻辑 → 补；否则无害 |
| B023（闭包捕获循环变量） | 若闭包是同步调用 → 误报；若存起来延迟调用 → 真 bug |

## 三、参数与接线（静态能抓的运行时错误）

1. **`args.*` vs `add_argument`**：AST 扫脚本里用到的 `args.xxx`，与 `add_argument` 的 dest 对比；缺的会在运行时 AttributeError。
2. **必填参数**：抽出所有 `required=True` 的参数，逐个对照 `run_gates.py` 的调用，确认都传了。
3. **子命令**：`add_subparsers(dest="cmd")` 的 dest 不会被 `add_argument` 扫到，属正常。

## 四、安全

```bash
# 源码零密钥：不应有 arc-xxxx / sk-xxxx / token = "xxxx"
rg -n "arc-[0-9a-f]{8,}|sk-[A-Za-z0-9]{10,}|api[_-]?key\s*=\s*[\"'][^\"']+|token\s*=\s*[\"'][^\"']{8,}" scripts

# 危险写法：应为 0
rg -n "shell\s*=\s*True|\beval\(|\bexec\(|os\.system\(|except\s*:" scripts
```

- token 只从 `ARCREEL_TOKEN` / `~/.arcreel_token` / `mcp.KEY` 读。
- 任何密钥都不许写进 SKILL.md、reference 或脚本。

## 五、孤儿与死链

1. `scripts/*.py` 每个都应出现在 `SKILL.md`（或明确的 reference）里。
2. 顶层 `references/*.md` 每个都应在 `SKILL.md` 有引用。
3. Markdown 相对链接：只查主线和顶层 reference；**`references/vendor/` 里的上游死链不算本 skill 的问题**。

## 六、逻辑空转

- 搜「循环里只有 continue / pass」的检查：`audit_fidelity` 的「无主台词」曾是这样。
- 搜未使用变量：如果变量名暗示应有判断（如 `has_video`、`n_utt`），优先怀疑漏逻辑，而不是直接删。

## 七、可移植性

- 脚本默认路径应能用环境变量覆盖：
  `ARCREEL_PROJECTS_ROOT` / `ARCREEL_TOKEN` / `WANGP_ROOT` / `SHIM_DIR` /
  `NICE_SKILL_BGM_OUT` / `NICE_SKILL_VOICE_OUT` / `NICE_SKILL_MODEL_DIR`。
- 新脚本不要新增硬编码用户目录；必须给 env 或 CLI 覆盖。

## 八、改完的判定

- F/E9 = 0；
- 密钥 grep = 0；
- 危险写法 grep = 0；
- 孤儿 = 0；
- 必填参数对齐全；
- 其余 B 类逐条有结论。

满足以上，才能说「静态层面改完了」；**不能因此宣称运行时已验证**。
