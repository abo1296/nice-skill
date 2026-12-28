# nice-skill

**An all-in-one skill for AI video production on ArcReel — from story to finished episode, runtime assets included.**

`nice-skill` turns a one-line idea into a finished short drama episode inside [ArcReel]:
a five-layer pipeline (screenwriting → directing → performance/visual design → ArcReel contract
→ quality control) backed by dozens of fail-closed gate scripts and 145 unit tests.

> The main rulebook is **`SKILL.md`** (≈1800 lines, Chinese). Start there; this file is just the map.
> Quick start: **[QUICKSTART.md](QUICKSTART.md)** (Chinese).

## Layout

```
nice-skill/
├─ SKILL.md          # main rulebook: rules, SOP, gate list
├─ scripts/          # ~90 scripts: ArcReel tool wrappers, audit_* gates, timeline/footage QA,
│                    #   voice/BGM helpers, nice_doctor.py (environment self-check)
├─ references/       # 40+ methodology docs; vendor/ holds collected third-party skills
│                    #   with provenance & license notes in references/vendor/PROVENANCE.md
├─ runtime/          # runtime assets: local-model shim, ArcReel patches, batch dispatchers
├─ tests/            # unittest suite (145 tests)
├─ QUICKSTART.md     # 5-step quick start
└─ LICENSE           # Non-commercial, all rights reserved (vendor/ excluded)
```

## Triggers

Say “nice-skill”, “奈斯 skill”, “写一集剧本”, “投进 ArcReel”, “跑一遍 ArcReel”, etc.

## Requirements

- An **ArcReel** deployment (Docker, default `http://localhost:1241`) — the production backend.
- **Python 3.11+**, **ffmpeg / ffprobe**.
- Optional: WanGP + MiniMax H3 local model via `runtime/arcreel-h3-shim/` (see `runtime/README.md`).

## Environment variables

Scripts ship author-local default paths; override them with environment variables on your machine.
Run `python scripts/nice_doctor.py` to see what is missing.

Key variables: `ARCREEL_PROJECTS_ROOT`, `ARCREEL_DEPLOY`, `ARCREEL_BASE_URL`, `ARCREEL_TOKEN`,
`WANGP_ROOT`, `WANGP_PYTHON`, `SHIM_DIR`, `SHIM_PATH`, `SHIM_TOKEN`, `NICE_SKILL_SCRIPTS`,
`NICE_SKILL_VOICE_OUT`, `NICE_SKILL_BGM_OUT`, `OIP_REPO_ROOT`.

Placeholders used in docs: `<WORK_ROOT>`, `<CLAUDE_CONFIG_DIR>`, `<WANGP_ROOT>`, `<SHIM_DIR>`,
`<LIBLIB_EXPORT>` — replace with your own paths.

## Test

```bash
python scripts/nice_doctor.py
python -m unittest discover -s tests -p "test_*.py"
```

## Third-party notice

`references/vendor/` collects third-party skills/methods; sources, versions and licenses are
listed in `references/vendor/PROVENANCE.md`. MIT/Apache-2.0 items follow their licenses; items
marked “未声明” (not declared) remain the property of their authors and are included for study only.

Original contents are under a **non-commercial, all-rights-reserved license**: free for personal study, research and non-commercial use; any commercial use requires written permission. See [LICENSE](LICENSE).

Version: **v3.6.125** (2026-11-05). Changelog: `references/changelog.md`.
