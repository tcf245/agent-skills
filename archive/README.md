# Archived Skills

`archive/` holds retired skills moved out of `skills/` so `scripts/build.py` and `scripts/install.sh` no longer include them in the default install, while keeping every file intact in git history and on disk.

## Why these skills were archived (2026-12-05)

An audit of **1,701 agent sessions** from `2026-10-08` to `2026-12-05` (**225 Mac sessions + 1,476 Pod sessions**) found five skills with **zero Skill invocations and zero file reads**, while their frontmatter descriptions still consumed context in every session:

- `archive/design/algorithmic-art/`
- `archive/design/canvas-design/`
- `archive/design/theme-factory/`
- `archive/design/web-artifacts-builder/`
- `archive/coding/jev-prefilter/`

## Restore a skill

Move the skill directory back under `skills/` and rebuild/reinstall:

```bash
git mv archive/<category>/<name> skills/<category>/<name> && python3 ./scripts/build.py && ./scripts/install.sh all
```
