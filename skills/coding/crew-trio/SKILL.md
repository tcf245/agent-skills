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
Read <task-dir>/goal.md and <task-dir>/roles/env.md. Stay strictly inside Own/Forbid.
Run noisy commands with: python3 <skill-dir>/scripts/trio.py run <task-dir> <name> -- <cmd...>
When ready or blocked, submit a handoff via: python3 <skill-dir>/scripts/trio.py handoff <task-dir> <file|->
Deliver only the one-line pointer printed by trio.py.
```

```text
Role: impl
Read <task-dir>/goal.md and <task-dir>/roles/impl.md. Stay strictly inside Own/Forbid.
Run noisy commands with: python3 <skill-dir>/scripts/trio.py run <task-dir> <name> -- <cmd...>
When ready or blocked, submit a handoff via: python3 <skill-dir>/scripts/trio.py handoff <task-dir> <file|->
Never self-approve; deliver only the one-line pointer printed by trio.py.
```

```text
Role: verify
Fresh session: do NOT read implementer transcripts.
Read only <task-dir>/goal.md, <task-dir>/roles/verify.md, incoming handoff file, and referenced artifacts.
Write your report under <task-dir>/reports/.
Submit READY -> human only if verifiable evidence proves Done when; else FAIL -> impl.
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
Conclusion: Added CI workflow triggered on PR and push
Pointers: .github/workflows/ci.yml, a1b2c3d, logs/lint.log
Evidence:
- lint passed in logs/lint.log
- dry-run validated workflow syntax
Touched: .github/workflows/ci.yml
Next: Verify workflow against goal.md Done when criteria
```

Chinese example (label aliases accepted by `trio.py`):

```text
[impl -> verify] 状态：READY（Round 1/3）
结论：已添加 PR 和 push 触发的 CI 工作流
产物/指针：.github/workflows/ci.yml，a1b2c3d，logs/lint.log
关键证据：
- logs/lint.log 显示 lint 通过
改动：.github/workflows/ci.yml
下一步请求：按 goal.md 的验收标准独立核查
```

## Independent verifier

- Runs in a fresh session with no implementation context.
- Reads only `goal.md`, the handoff file, and referenced artifacts.
- Judges solely whether `goal.md` is actually met by verifiable evidence (CI run, test output, live check).
- Writes its report under `reports/` and sends `FAIL` back with concrete evidence if anything falls short.
- Never edits implementation or environment files.

## Guardrails

- **Round fuse**: default 3 rounds; exceeding `max_rounds` sets `BLOCKED` (exit 3) with `no convergence after N rounds`.
- **Ping-pong fuse**: if the same file alternates `A, B, A` in `Touched:`, `trio.py` sets `BLOCKED` (exit 3).
- **Own boundary**: touching a file outside your `--own` globs is rejected (exit 2) naming the owning role (or `human`).
- **Immediate `BLOCKED` to `human`**: stop and escalate on permissions, secrets, irreversible actions, spending money, or an ambiguous goal. Never guess or work around.
- After `BLOCKED` (or `DONE`), `trio.py` rejects all handoffs until the human decides and someone runs `python3 scripts/trio.py resume <task-dir> --note "<decision>"`.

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
