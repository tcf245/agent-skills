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

Split large dev + verify engineering tasks across ~3 separate agent sessions coordinated through `scripts/trio.py` (relative to this skill directory). Every handoff is validated on disk, raw logs stay out of chat, and only the independent verifier can mark the goal DONE.

## Why

- Single-context orchestrators lose KV cache when switching models.
- Mixing raw build/CI logs into planning prose degrades reasoning quality.
- Self-verification suffers from confirmation bias: the implementer thinks its own diff works.
- Large swarms waste effort on coordination and create write conflicts.
- A small crew fixes all four with hard boundaries, pointer-only handoffs, and independent acceptance.

## Size

- Default: 3 roles (`env`, `impl`, `verify`) — e.g., runner/base setup, workflow/feature implementation, and independent audit.
- Small tasks: 2 roles (e.g., `impl,verify`).
- Never more than 4 roles (`scripts/trio.py` rejects 5+ and tells you to split the task).

## Principles

Every non-`BLOCKED` handoff cites one principle (`Principle: <Name> - <one sentence>`). This is the single rules index sessions follow:

- **Prove It Works**: Show deterministic evidence from real execution, not claims or code reading.
- **Minimal Diff**: Change only what the task requires; avoid unrelated refactors or patch piling.
- **Subtract Before You Add**: Remove dead code, redundant comments, and unneeded layers before adding new ones.
- **Fix Root Causes**: Diagnose and resolve the underlying defect instead of patching symptoms.
- **Attack the Premise**: After repeated failures, test shared assumptions with evidence before proposing a new approach.
- **Pointers Not Logs**: Keep raw output in `logs/` or `reports/` and pass only file paths, SHAs, IDs, or URLs.

## Start

1. Initialize the task directory and edit `goal.md`'s `## Done when` section into checkable criteria:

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
When ready or blocked, hand off via: python3 <skill-dir>/scripts/trio.py handoff <task-dir> <file|->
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
On READY, read the Deslop report first, then run `trio.py accept <task-dir>` (script decides pass/fail).
Write your report under <task-dir>/reports/. Submit READY -> human only after a passing accept run this round; else FAIL -> impl.
Use: python3 <skill-dir>/scripts/trio.py handoff <task-dir> <file|->
```

## Role cards

`trio.py init` creates `roles/<role>.md` with four required sections:

- **Own**: files and responsibilities this role may change (also enforced by `--own ROLE=GLOB`).
- **Forbid**: actions this role must never take (e.g., `impl` cannot close the goal; `verify` cannot edit code or read `impl` transcripts).
- **Artifact**: outputs this role produces on disk (`logs/`, diffs/commits, or `reports/`).
- **Escalate**: conditions requiring an immediate `BLOCKED` handoff to `human`.

## Handoff protocol

- Store long output via `python3 scripts/trio.py run <task-dir> <name> -- <cmd...>` (writes `logs/<name>.log`, prints exit code + last 5 lines).
- Pass only file paths, commit SHAs, CI run IDs, or URLs in `Pointers:`.
- Every handoff must go through `python3 scripts/trio.py handoff <task-dir> <file|->` (max 15 non-empty lines, max 200 chars/line, <=5 evidence bullets).
- The receiver reads only the recorded `handoffs/NNN-<from>-<to>-<STATUS>.md` path.

English example:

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

Chinese example (label aliases accepted by `trio.py`):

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

- Runs in a fresh session with no implementation context; writes `accept.sh` from `goal.md` `Done when` before judging.
- On incoming `READY`, reads the `Deslop:` report first, then runs `trio.py accept <task-dir>`.
- Writes its report under `reports/` and sends `FAIL` back with concrete evidence if anything falls short.
- Never edits implementation or environment files.

## Guardrails

- **Deterministic acceptance**: `trio.py accept <task-dir>` runs `accept.sh` (cwd = invocation dir), logs to `logs/accept-r<round>.log`, and locks its sha256. Any drift requires human `trio.py relock <task-dir> --note "<reason>"`. Verifier `READY -> human` requires a passing locked run this round; `FAIL` requires a run this round.
- **Deslop gate**: `impl` runs `trio.py deslop <task-dir>` (flags TODOs, bare excepts, empty catches, comment-heavy or patch-piled diffs) and cleans up slop before every `READY` to `verify`, passing `Deslop: logs/deslop-r<round>.md`.
- **Attack the Premise (soft break at 2 FAILs)**: after 2 FAILs since the last resume, non-verifier non-`BLOCKED` handoffs require `Premises: reports/premises-r<round>.md` (assumptions marked `verified`/`refuted` with evidence) and `Principle: Attack the Premise - <one sentence>`.
- **Round fuse**: default 3 rounds; exceeding `max_rounds` sets `BLOCKED` (exit 3) with `no convergence after N rounds`.
- **Ping-pong fuse**: if the same file alternates `A, B, A` in `Touched:`, `trio.py` sets `BLOCKED` (exit 3).
- **Own boundary**: touching a file outside your `--own` globs is rejected (exit 2) naming the owning role (or `human`). Default verifier own globs: `accept.sh` and `reports/**`.
- **Immediate `BLOCKED` to `human`**: stop and escalate on permissions, secrets, irreversible actions, spending money, or an ambiguous goal. After `BLOCKED` (or `DONE`), run `trio.py resume <task-dir> --note "<decision>"` only after the human decides.

## Transport

- Sessions find each other by name.
- **Rex**: name each tab after its role (e.g., `trio-env`, `trio-impl`, `trio-verify`) and send the peer only the one-line pointer printed by `trio.py`. Run `rex __internal skill` or `rex --help` for the current send/read commands.
- **Without Rex**: any channel that passes one line works (another tab, a subagent prompt, or a task package).
- **agent-crew**: the Engineer may run `env`/`impl` via `agy-delegate` and the verifier via a fresh subagent or `claude -p` given only `goal.md` and the handoff pointer.

## Anti-patterns

- Pasting raw logs or diffs into chat messages instead of `logs/` pointers.
- The implementer declaring itself passed (`impl -> human READY`).
- The verifier editing implementation or environment files to make checks pass.
- Adding a 4th or 5th role to try to go faster.
- Continuing work after `trio.py` reports `BLOCKED`.
