---
name: crew-trio
type: workflow
description: Coordinate big development + verification tasks (such as CI/workflow builds or multi-file changes needing independent acceptance) using ~3 agent sessions with hard role boundaries, compressed pointer-only handoffs, an independent verifier, and code-enforced circuit breakers.
triggers:
  - "crew-trio"
  - "trio"
  - "铁三角"
  - "三个 session"
  - "小队"
  - "独立验收"
  - "交接单"
  - "deslop"
  - "去水"
  - "attack the premise"
  - "攻击前提"
---

# Crew Trio

Split large dev + verify tasks across ~3 separate agent sessions coordinated through `scripts/trio.py` (relative to this skill directory). Hard role boundaries prevent write conflicts, raw logs stay out of chat, and only the independent verifier can mark the goal DONE.

## Size & Principles

Default: 3 roles (`env`, `impl`, `verify`); small tasks: 2 roles (`impl,verify`). Never 5+ roles (`trio.py` rejects and tells you to split). `trio.py init` creates `roles/<role>.md` with `Own`, `Forbid`, `Artifact`, and `Escalate`.

Every non-`BLOCKED` handoff cites one principle (`Principle: <Name> - <one sentence>`):

- **Prove It Works**: Deterministic evidence from real execution, not claims or code reading.
- **Minimal Diff**: Change only what the task requires; avoid unrelated refactors or patch piling.
- **Subtract Before You Add**: Remove dead code, redundant comments, and unneeded layers first.
- **Fix Root Causes**: Resolve the underlying defect instead of patching symptoms.
- **Attack the Premise**: After repeated failures, test shared assumptions with evidence before a new approach.
- **Pointers Not Logs**: Keep raw output in `logs/` or `reports/`; pass only paths, SHAs, IDs, or URLs.

## Start

1. Initialize the task directory and edit `goal.md`'s `## Done when` into checkable criteria:

```bash
python3 scripts/trio.py init <task-dir> --goal "<one-line outcome>" \
  --roles env,impl,verify --max-rounds 3 \
  --own "env=<glob>" --own "impl=<glob>"
```

2. Paste one kickoff prompt into each fresh session (replace `<task-dir>` and `<skill-dir>`):

```text
Role: env
Read <task-dir>/goal.md, <task-dir>/roles/env.md, and SKILL.md Principles. Stay inside Own/Forbid.
Run noisy commands with: python3 <skill-dir>/scripts/trio.py run <task-dir> <name> -- <cmd...>
Hand off via: python3 <skill-dir>/scripts/trio.py handoff <task-dir> <file|->
Deliver only the one-line pointer printed by trio.py.
```

```text
Role: impl
Read <task-dir>/goal.md, <task-dir>/roles/impl.md, and SKILL.md Principles. Stay inside Own/Forbid.
Run noisy commands with: python3 <skill-dir>/scripts/trio.py run <task-dir> <name> -- <cmd...>
Before every READY to verify, run `trio.py deslop <task-dir>`, clean up slop, and cite `Deslop: <path>`.
Hand off via: python3 <skill-dir>/scripts/trio.py handoff <task-dir> <file|->
Never self-approve; deliver only the one-line pointer printed by trio.py.
```

```text
Role: verify
Fresh session: do NOT read implementer transcripts.
Read <task-dir>/goal.md, <task-dir>/roles/verify.md, SKILL.md Principles, the incoming handoff, and referenced artifacts.
First, encode goal.md Done when into <task-dir>/accept.sh before judging any round.
On READY: read Deslop, run `trio.py scope <task-dir>` (review whole change in round 1, only logs/scope-r<round>.diff in rounds 2+), then run `trio.py accept <task-dir>`.
Write your report under <task-dir>/reports/. Submit READY -> human only after a passing accept run this round; on FAIL -> impl attach `Findings: reports/findings-r<round>.json`.
Use: python3 <skill-dir>/scripts/trio.py handoff <task-dir> <file|->
```

## Rounds that converge

Every accepted non-verifier `READY -> verify` snapshots the working tree via a temp git index (real index untouched; task dir excluded; keyed per resume epoch). Run `python3 scripts/trio.py scope <task-dir>` to write `logs/scope-r<round>.diff`: round 1 reviews the whole change (tree at `init` to snapshot, committed or not); rounds 2+ review only the incremental diff from the previous round's snapshot.

Every verifier `FAIL` must attach `Findings: reports/findings-r<round>.json` (Chinese alias `问题清单`):

```json
{
  "findings": [{
    "id": "F1", "class": "missing-null-check", "status": "open",
    "summary": "Null input crashes parser", "instances": [{"file": "src/parse.py", "line": 42}],
    "evidence": "logs/accept-r1.log", "blocks_goal": "optional verbatim Done when criterion"
  }],
  "deferred": [{"file": "src/legacy.py", "summary": "pre-existing cleanup outside diff"}]
}
```

- **Group by class**: at most one `open` finding per kebab-case `class`; merge multiple locations into `instances`.
- **Carry forward**: in rounds 2+, every prior-round `id` must reappear with `open`, `fixed`, or `wontfix`.
- **No re-raising closed findings**: a `fixed`/`wontfix` finding (or a new id with the same `class` and file) may only be `open` again if this round's incremental diff touches one of its instance files.
- **Increment only**: a new finding in rounds 2+ must have an instance within 3 lines of a changed hunk on the new side. Use `blocks_goal` (verbatim text from `goal.md` `## Done when`) only when a pre-existing defect genuinely blocks the goal; put everything else in `deferred` so it does not hold the goal back.
- A real defect that a review let through and that caused a rollback or a repeated FB becomes a case in agent-crew's review eval set (`evals/review/`), so reviewer prompt changes are measured against it.

## Handoff protocol

- Capture noisy output via `python3 scripts/trio.py run <task-dir> <name> -- <cmd...>` (`logs/<name>.log`, exit code + last 5 lines).
- Validate every handoff via `python3 scripts/trio.py handoff <task-dir> <file|->` (max 15 non-empty lines, max 200 chars/line, <=5 evidence bullets, pointers only). The receiver reads only the recorded `handoffs/NNN-<from>-<to>-<STATUS>.md`.
- Run `init` and handoffs from the repository being changed, with one role changing the tree at a time. `Touched:` is checked against the real git diff since the previous handoff (committed, uncommitted, and untracked changes all count; `Touched:` accepts globs like `src/**` or directories ending in `/` to stay within the 200-char line limit).

English example (`READY` to verifier; verifier `FAIL` adds `Findings: reports/findings-r<round>.json`):

```text
[impl -> verify] Status: READY (Round 1/3)
Principle: Prove It Works - lint and dry-run validate the workflow syntax
Conclusion: Added CI workflow triggered on PR and push
Pointers: .github/workflows/ci.yml, a1b2c3d, logs/lint.log
Deslop: logs/deslop-r1.md
Evidence:
- lint passed in logs/lint.log
- dry-run validated workflow syntax
Touched: .github/workflows/ci.yml
Next: Verify workflow against goal.md Done when criteria
```

Chinese example (label aliases accepted by `trio.py`, including `问题清单` for `Findings`):

```text
[impl -> verify] 状态：READY（Round 1/3）
原则：Prove It Works - 用 lint 和 dry-run 实测工作流语法
结论：已添加 PR 和 push 触发的 CI 工作流
产物/指针：.github/workflows/ci.yml，a1b2c3d，logs/lint.log
去水：logs/deslop-r1.md
关键证据：
- logs/lint.log 显示 lint 通过
改动：.github/workflows/ci.yml
下一步请求：按 goal.md 的验收标准独立核查
```

## Independent verifier

- Runs in a fresh session without implementer context; encodes `goal.md` `Done when` into `accept.sh` before round 1 and never edits code/env files.
- On incoming `READY`: reads `Deslop:`, runs `trio.py scope <task-dir>`, runs `trio.py accept <task-dir>`, writes its report under `reports/`, and on `FAIL` attaches `Findings: reports/findings-r<round>.json`.

## Guardrails

- **Deterministic acceptance**: `trio.py accept <task-dir>` logs to `logs/accept-r<round>.log` and locks `accept.sh` sha256 (drift requires human `trio.py relock <task-dir> --note "<reason>"`). `READY -> human` needs a passing locked run this round; `FAIL` needs a run this round.
- **Convergent review**: `trio.py scope <task-dir>` scopes rounds 2+ to the incremental diff; verifier `FAIL` enforces `Findings: reports/findings-r<round>.json` (one open per class, carry-forward, no re-raising closed findings, hunk proximity or `blocks_goal`). Outside git, diff-based checks skip with a notice.
- **Deslop gate**: `impl` runs `trio.py deslop <task-dir>` and passes `Deslop: logs/deslop-r<round>.md` on every `READY` to `verify`.
- **Attack the Premise**: after 2 FAILs since resume, non-verifier non-`BLOCKED` handoffs require `Premises: reports/premises-r<round>.md` (`verified`/`refuted` with evidence) and `Principle: Attack the Premise - <one sentence>`.
- **Round & ping-pong fuses**: exceeding `max_rounds` (default 3) or alternating `A, B, A` on the same changed file (from the real git diff, falling back to `Touched:` outside git) sets `BLOCKED` (exit 3).
- **Own boundary & escalation**: `--own` boundaries and `Touched:` coverage are enforced against the real git diff since the previous handoff (exit 2; verifier defaults to `accept.sh`, `reports/**`). `BLOCKED` and `human` handoffs skip the check without moving the baseline; after a human edit, upstream merge, or parallel work, a human resets it via `trio.py baseline <task-dir> --note "<reason>"`. Escalate permissions, secrets, spend, irreversible actions, or ambiguous goals via `BLOCKED -> human`; reopen only after human decision with `trio.py resume <task-dir> --note "<decision>"`.

## Transport

- **Rex**: name tabs by role (`trio-env`, `trio-impl`, `trio-verify`) and pass only `trio.py`'s one-line pointer (`rex --help`).
- **Without Rex / agent-crew**: any one-line channel works; `env`/`impl` may run via `agy-delegate` and `verify` via a fresh subagent or `claude -p` given only `goal.md` and the handoff pointer.
