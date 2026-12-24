---
name: agy-delegation
description: Use when a task has a big, well-scoped execution part (batch edits across many files, i18n/translation, bulk text, writing tests, collecting and drafting from the wiki), when a web research question about everyday life (restaurants, shops, hours, prices, local how-tos) is clearly too big for a few WebSearch calls, or when Claude's quota is past 50%. Hand that part to agy (Gemini through Google's official Antigravity CLI) with the `agy-delegate` tool; you judge, write the task, and verify.
type: workflow
triggers:
  - "交给 agy"
  - "委托给 agy"
  - "用 agy"
  - "delegate to agy"
  - "batch task"
  - "批量"
  - "大量文件"
  - "quota is running low"
  - "额度不够"
  - "附近好吃的"
  - "餐厅推荐"
  - "营业时间"
  - "生活百科"
platforms: [cc]
---

# Delegate execution to agy

**You (Claude) judge, write the task package, and verify; agy (Gemini via official `agy` CLI through `agy-delegate`) executes.** Describe the outcome and the acceptance check, not the steps; add steps only when a specific order matters or a run failed without them.

## When to hand over / keep

Keep Claude's 5-hour window below 100%; check `agy-delegate quota` (`five_hour` share used, `age_minutes` staleness) before big or long tasks:

| Used | Mode | Action |
|---|---|---|
| < 50% | normal | Delegate by default; keep only the Keep list |
| 50–80% | conserve | Delegate every execution part agy can do; you only split, package, verify |
| 80–95% | reserve | No substantive work yourself; delegate, or stop and tell Eric when quota resets |
| ≥ 95% | stop | Only report status and reset time to Eric |

**Delegate by default at every quota level (Eric, FB-056).** Hand over anything well-scoped and checkable: code, bulk text/translation/summaries, first-draft specs/test plans, writing tests, long verification runs (suites, builds, local server checks), repo-wide conventions, wiki collection/drafting.
**Keep:** accounts (mail, calendar, Discord, Notion, DBs), deploys/publishing, secrets, hard-to-undo actions, trade-off decisions, few-minute jobs, plus re-running `verify` and reading the diff yourself.

**Life & web questions:** delegate only when clearly larger than a few WebSearch calls (many places/sources or a long write-up) or in conserve+ mode.
- Package: no `repo`, `verify: "true"`, `model: gemini-4-hydrogen-high` (`-medium` for speed), `timeout_min: 10`; set `<300 words` in `goal` when small.
- **Privacy:** never include names, phone numbers, or booking numbers.
- Pass rules: cite search sources, today's date, unconfirmed gaps, user's language, one decision + one fallback.
- Check: agy has Google Search (`search_web`) only—no Maps/Places or URL fetch; verify actionable facts on official pages or mark `未核实`, replace redirect links with site names (max 1 link/place), and say Gemini looked it up.

## Package = goal + acceptance + facts agy cannot find itself

Write a JSON package (e.g., in `$TMPDIR`), one per landing unit (branch/PR); do not split a task only because it is long. Don't sync skills or MCP servers; put only task-specific rules in `rules`, and never contradict the repo's `AGENTS.md`/`CLAUDE.md`.

| Field | Default / Limits / Notes |
|---|---|
| `goal` | Required. Outcome, acceptance bar, and facts agy cannot find itself (file/line pointers, hypothesis, real data samples; ask for `reply` field for short answers; remind `.agy/decisions.tsv` for >3 steps). |
| `repo` | Optional absolute path under `~/workspace` (fresh worktree `agy/<run-id>`); or omit and pass `files` (existing paths under `~/workspace` or wiki; secret-named files rejected). |
| `rules` | Optional `[]`. Few task-specific rules; do not paste `AGENTS.md`/`CLAUDE.md`. |
| `verify` | Optional. Fast, targeted command proving success; agy runs it, you run it again. |
| `wiki` / `wiki_skill` | `wiki`: `read` \| `write`. `wiki_skill`: default `true`; `false` omits skill/`index.md`/`schema.md`/`log.md` so agy opens only named absolute paths. |
| `model` | Default `gemini-4-neon-high`. Settled/small edits: `gemini-4-hydrogen-high` (`-medium` for speed); hardest: `gemini-4-neon-xhigh`; Carbon (`gemini-4-carbon-*`): fallback only; Orchestrator: only on request; no Claude models. Effort is the model suffix (`-low`/`-medium`/`-high`). |
| `timeout_min` / `max_min` | `timeout_min`: default `30`, max `180`. Auto-extends +15 min on progress (stdout or `.agy/decisions.tsv`) up to `max_min` (default `max(120, timeout_min)`, max `240`); kills after 10 min stall. |
| `extra_files` | Optional `{rel_path: content}` (max 20 files, 200 KB total; `.sh`/`.py` executable); excluded from `files_changed`/logs. |
| `fast` | Default `false`. Set `true` for multi-file search + many small edits (installs pinned `agy-fast`; requires pinned copy, no updater, and `hard_rules` guard). |
| `ship` | Default `false` (requires `repo`). Opt-in only when Eric allows agy to commit, push feature branch, open/merge PR, and deploy. |
| `requester` | `eric` or `baobao`. |

**Two agy quota buckets:** `gemini` (Neon, Orchestrator Neon, Hydrogen) and `carbon` (Carbon, Orchestrator Carbon). Record readings Eric pastes via `agy-delegate agy-quota <gemini|carbon> <left%> [refresh-hours]` (default 7d). Below 50% left, the tool swaps buckets (`model_swapped_from`); mid-run quota errors fall back in the same dir (`fallback_from`) and skip the empty bucket for 5 hours.

**Environment facts that cost runs time:** worktrees lack `node_modules`, Docker, and secrets—pre-solve linking, Node version, and non-runnable Docker tests in `rules`. Python runs via `/opt/homebrew/bin/uv` (`uv.lock` auto-synced; `~/.asdf` unreadable in sandbox). `git` fails inside agy's sandbox (changes are read outside).

**Convergence tasks** (optimizing one metric over attempts) — include in `goal`:
- **Stop predicate:** target + minimum attempts; never let agy relax it.
- **Frozen measure:** one command verified beforehand against a known-bad case; forbid changing it in `rules`.
- **Regression gate:** tests that must stay green.
- **One change per attempt:** keep only when the gain clears noise and the gate is green, else revert; one `.agy/decisions.tsv` row per attempt.
- **Premise check:** after 2 failed attempts sharing an assumption, write and test that assumption directly.

## Run, verify, land

1. **Run as a lone command** (no `cd`, `&&`, pipes, or heredoc, or sandbox exclusion fails): `agy-delegate run /path/to/task.json` (`--no-panel` skips the Rex pane). Background runs over ~8 min.
2. **Handle `needs_input`:** answer in the same conversation/workdir with a lone command `agy-delegate answer <run-id> "<answer>"` (or `@/path/to/file`). If only Eric can answer, leave it parked (no process/timeout; list via `agy-delegate inbox`); cancel with `agy-delegate cleanup <run-id> --discard`. Never re-delegate fresh for a question.
3. **Verify yourself:** inspect `status`, `summary`, `questions`, `files_changed`, `wiki_changed`, `warning`, `reply`, and `decisions` (spot-check `evidence`, bounce on `bad_rows` or unclear `superseded` chains). Re-run `verify` in `workdir` and check `git diff --stat` (read full diff only where unclear). Check correctness, security, and missing tests only ("Skip style"); no style/naming/abstraction bounce-backs.
4. **Land & clean up:** by default changes sit uncommitted in `workdir`—commit and merge/cherry-pick onto your branch. With `ship: true`, agy commits, pushes its feature branch, opens/merges the PR after checks pass, and deploys. Always run `agy-delegate cleanup <run-id>` separately afterwards (refuses dirty worktree without `--discard`; closes Rex pane, removes `.ship`). Report what agy did and how you checked it.

## Limits (Claude Code specifics)

- **Sandbox exclusion:** relies on `sandbox.excludedCommands: ["agy-delegate *"]` in `~/.claude/settings.json`; never pass `dangerouslyDisableSandbox`. If `Operation not permitted`, tell Eric.
- **`hard_rules` guard:** unattended runs use `--sandbox --dangerously-skip-permissions`; `~/.gemini/config/hooks.json` blocks commits, pushes, deploys, secret reads, global installs, deletes outside the run dir, and external writes. When `ship: true` creates `<run_id>.ship`, it allows commits, non-`main`/`master` non-force feature pushes, `gh pr create`/`merge`, `scripts/deploy.sh`, and read-only `kubectl`, while keeping secret/global-install/outside-delete/`gh api`-write blocks.
