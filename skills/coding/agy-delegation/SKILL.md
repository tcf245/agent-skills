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

Eric has spare Google AI quota and a limited Claude quota. The split: **you (Claude) decide, write the task package and verify; agy executes.** Google forbids proxying its models, so the only allowed route is you calling the official `agy` CLI on this Mac through `agy-delegate` (code: `tools/agy-delegate/agy_delegate.py`). It enforces the limits: fresh git worktree, `--sandbox`, JSON result, time limit, model allow-list, no secret files.

Works the same in a terminal session, a Remote Control session and agent-crew's admin.

## Keep Claude quota in reserve

You stay the gateway even when agy does all the work, so Claude's 5-hour window must never reach 100%. Check it before a big task and when a task drags on:

```sh
agy-delegate quota
```

`five_hour` is the share used, `age_minutes` how old the number is (the status line and agent-crew's admin keep it fresh).

| Used | Mode | What you do |
|---|---|---|
| < 50% | normal | Still delegate by default (below); do yourself only what is on the Keep list |
| 50–80% | conserve | Delegate every execution part agy can do; you only split, write packages, verify |
| 80–95% | reserve | No substantive work yourself. Delegate, or stop and tell Eric when the quota resets |
| ≥ 95% | stop | Only tell Eric where things stand and when it resets |

## What to hand over

**Delegation is the default, at every quota level (Eric 2026-11-22, FB-056).** agy used about 10% of its 5-hour window while Claude often passed 80%, so the balance was wrong. Before doing a piece of work yourself, ask whether a task package could carry it.

**Hand over:** anything with a clear scope and a way to check it — writing code, translation and any other text processing (rewrites, summaries, bulk edits), first drafts of specs and test plans, writing tests, verification runs (test suites, builds, starting a local server and checking routes or pages, comparing a translation with its source), applying a convention across many files, collecting from the wiki and drafting.

**Keep:** anything that needs accounts (mail, calendar, Discord, Notion, databases), deploys and publishing, secrets, hard-to-undo actions, trade-off decisions, and jobs that take a few minutes. For verification, re-running the package's `verify` command and reading the diff stays with you (cheap, and agy's own report does not count); the long checks behind it go to agy.

Don't sync other skills or MCP servers to agy. Put only the rules this task needs into `rules`.

## Life and web questions (Eric 2026-11-20)

Gemini is strong on everyday knowledge and agy has Google Search, so questions that need fresh facts from the web go to agy: restaurants and shops nearby, opening hours, prices, events, local procedures, general "how do I" knowledge. This saves Claude quota for judgment.

**Only when the job is clearly large (Eric 2026-11-27).** Each delegation costs Claude about four extra turns (load this skill, write the package, read the result, clean up), and every turn re-reads the whole context. So first estimate how much you would search yourself. If a few WebSearch calls can answer it (one or two shops, one opening time, one price check), answer directly with WebSearch: it is faster and costs no more. Delegate only when the estimate is clearly larger, for example many places to compare, many sources per item, or a long write-up, or when Claude's quota is in conserve mode or above. Evidence: a two-brand Black Friday check (run `20261127-214013-4ab3`) took 193 s and 74k Gemini tokens, and reading its long report cost Claude about as much as searching directly.

**Set the answer length up front.** When the question is small but you delegate anyway, say in `goal` to answer in under 300 words. If agy has already written a long result, read it as it is; do not send it back to be shortened.

What agy can and cannot do (probe 2026-11-20, run `20261120-162931-3d5b`): it has `search_web` (Google Search grounding, cites sources through `vertexaisearch.cloud.google.com` redirect links). It has **no** Google Maps/Places tool and no URL fetch, so ratings and review counts arrive second-hand (Tabelog, blogs, travel sites), not live from Maps. A three-restaurant query took 86 s and 32k tokens on Hydrogen.

- Package: no `repo`, `verify: "true"`, `model: gemini-4-hydrogen-high` (`gemini-4-hydrogen-medium` when speed matters more than care), `timeout_min: 10`. Put the person's constraints in `goal` (area, time, budget, who is coming, allergies) but no names, phone numbers or booking numbers: the question goes to Google.
- Rules to pass: every fact comes from a search result in this run with its source; give today's date; say what could not be confirmed; answer in the user's language; give a decision and one fallback, not a long list.
- Your check: read `summary`. For facts the person will act on (hours today, reservation rules, prices), open the official page yourself when you can, or mark them 未核实. Replace the redirect links with the site names; keep at most one link per place.
- Quota: these runs use the `gemini` bucket. When it is below 50% the tool swaps to `carbon`; when both are low, answer yourself with WebSearch instead of waiting.
- Say in the reply that Gemini looked it up.

## How

1. **Write the task package** (JSON) with the Write tool, e.g. in `$TMPDIR`:

   | Field | Meaning |
   |---|---|
   | `goal` | What to do and how far. agy has no context; be complete. For tasks over 3 steps, remind agy in `goal` to maintain `.agy/decisions.tsv` (the tool's ground rules already cover the format, so don't repeat the details) |
   | `repo` | A git repo under `~/workspace` (runs in a new worktree, branch `agy/<run-id>`; the original tree is untouched). Or omit it and list input files in `files` |
   | `rules` | The few rules from the relevant skills for this task. Rules and `goal` must not contradict the target repo's `AGENTS.md`/`CLAUDE.md` (e.g. language); agy reads that file itself, so do not paste it |
   | `verify` | A command that proves it worked. agy runs it; **you run it again** |
   | `wiki` | `read` or `write` to give agy the LLM Wiki and the llm-wiki skill; only the wiki folder is added as a workspace dir (agy 1.5.21 reads the skill file by absolute path without `--add-dir`, probe 2026-12-02). For a handover, write it into the wiki or the run folder first and say where in `goal` |
   | `wiki_skill` | Optional bool (default `true`); set `false` when `wiki` is set to omit the `llm-wiki` skill path and instruct agy to open only needed pages by absolute path without reading the skill, `index.md`, `schema.md`, or `log.md` first — exists for chat-style requests from agent-crew's `agy_worker` where the persona prompt already says what to read (measured 2026-12-03: 28 s -> 15 s on a coach reply) |
   | `model` | Default `gemini-4-neon-high`, one model for the whole run (Eric 2026-12-20: Orchestrator dropped, because switching models cut KV-cache reuse and each planner-to-executor handoff lost information; run `20261220-142419-4622`, a 21-file feature, finished in 437 s on Neon-high). Small, fully specified edits: `gemini-4-hydrogen-high`. Hardest work: `gemini-4-neon-xhigh`. Orchestrator models stay allowed only when Eric asks for them. Use `gemini-4-hydrogen-medium` when speed matters more than care (agy 1.5.21's `agy models`, 2026-12-02, has no 3.8 Flash). Carbon (`gemini-4-carbon-*`, `gemini-pro-orchestrator`; agy renamed it from Argon, 2026-12-21) is only the fallback bucket. **Quota protection:** agy has two buckets, as its quota page shows: `gemini` (Neon, Orchestrator Neon and Hydrogen share it) and `carbon` (Carbon + Orchestrator Carbon), each with a weekly and a 5-hour limit. agy's CLI cannot report them, so when Eric pastes the page, record each bucket: `agy-delegate agy-quota <gemini|carbon> <left%> <refresh-hours>` (no arguments shows it; a reading expires at the refresh time, default 7 days). Below 50% left, the tool swaps the model for the other bucket (`model_swapped_from`). On a quota error mid-task it continues on the other bucket in the same folder (`fallback_from`) and skips the empty one for 5 hours. Claude models inside agy are not allowed |
   | `timeout_min` | Base budget: default 30, max 180. Auto-extends by 15 min while agy makes progress (stdout or `.agy/decisions.tsv`) up to `max_min` (optional hard cap: default `max(120, timeout_min)`, max 240); stops after 10 min with no progress |
   | `extra_files` | Optional `{rel_path: content}` map (max 20 files, 200 KB total) written into `workdir` before agy starts (`.sh`/`.py` marked executable); excluded from `files_changed` and logs |
   | `fast` | Optional bool (default `false`); `true` installs the pinned agy-fast plugin (batched search/edit/check tools) into the run folder; refused unless the pinned copy, no auto-updater and the hard_rules guard are present |
   | `ship` | Optional `true` (default `false`, requires `repo`). Opt-in only when Eric allows agy to land and deploy its own work (e.g. agent-crew's Gemini stand-in for admin/Engineer when Claude is unavailable); ordinary delegations stay unshipped so Claude reviews |
   | `requester` | `eric` or `baobao` |

2. **Run it as a lone command** — no `cd`, `&&`, pipes or heredoc in the same call, or the sandbox exclusion does not apply:

   ```sh
   agy-delegate run /path/to/task.json
   ```

   Inside Rex a pane opens on the right showing agy's steps live (`--no-panel` to skip). The run can take longer than one shell call allows: for anything over a few minutes, run it in the background and wait for the completion notice.

3. **Verify.** Read `status`, `summary`, `questions`, `files_changed` (from git, not from agy), `wiki_changed`, `warning`, and `decisions` (the result may also contain `reply` when the goal asked agy to put the user-facing answer in the structured output's `reply` field, saving the extra turn of writing a file). When `decisions` is present, read that TSV first (adapted from Cursor's `pstack` `show-me-your-work`, Lauren Tan, MIT): scan each row's `evidence` pointer, spot-check key entries by opening `file:line` or re-running the cited command, and send the task back if `bad_rows` is non-empty or a `superseded` chain is unclear. Then run `verify` in `workdir` and check `git diff --stat` yourself (agy saying the tests pass does not count). Read the full `git diff` only for parts the decision log leaves unclear. Review for correctness, security and missing tests only ("Skip style"): do not send work back for naming or structure preferences, and do not ask for extra abstraction layers (Eric 2026-12-18).

   **When agy asks (`needs_input`).** Answer it yourself when you can and run `agy-delegate answer <run-id> "<answer>"` (or `@/path/to/answer.txt` for long answers) as a lone command to continue in the same agy conversation and workdir. If only Eric can answer, ask him and leave the run parked — it holds no process or timeout and costs nothing while waiting (`agy-delegate inbox` lists parked runs). To cancel a parked run instead, run `agy-delegate cleanup <run-id> --discard`. Do not re-delegate a fresh task for a question.

4. **Land it.** By default agy never commits, so its work sits uncommitted in `workdir`. Good: `git add -A && git commit` there, then cherry-pick or merge it onto your branch and check `git log` (or copy the outputs). Not good: re-delegate with a sharper `goal`, or fix it yourself. For `ship: true` runs, agy commits, pushes its feature branch, opens and merges the PR after checks pass, and deploys with the repo's deploy script. In either case, run `agy-delegate cleanup <run-id>` as a separate command afterwards — cleanup refuses while the worktree has uncommitted changes; add `--discard` only when you really want them gone. Cleanup also closes the Rex pane and removes any `.ship` marker.

5. **Report** which part agy did and how you checked it.


## Convergence Tasks

When the task is to improve one measurable thing (a latency, a pass rate, a quota cost) over several attempts, write the package so each attempt either proves progress or leaves no trace (adapted from Cursor's `pstack` Hillclimb and Attack the Premise, Lauren Tan, MIT; Eric 2026-12-21, FB-155). Put these in `goal`:

- **Stop predicate**: the target plus a minimum number of attempts, e.g. "at least 30% below baseline and at least 5 attempts", so a lucky first try does not end the run. Never let agy relax it; a real dead end goes in `questions`.
- **Frozen measure**: one command that prints the metric (median of N runs) and its error count. Check yourself that it separates a known-bad case from the current one before handing it over, and say in `rules` that agy must not change it.
- **Regression gate**: the tests that must stay green.
- **One change per attempt**: measure before and after; keep it only when the gain clears the noise and the gate is green, otherwise revert it in full. One `.agy/decisions.tsv` row per attempt, kept or reverted.
- **Premise check**: when two attempts that share one assumption both fail, the next step is to write that assumption down and test it directly, not another tweak.

The bar in the package is the whole bar: the ground rules already tell agy not to add checks of its own, so state every check you need.
## Keep runs short

A run costs time per step, not per token: every file read, edit and command is one more model turn (logs, 2026-11-18/19: one wiki task spent 1,129 s thinking and 917 s in 29 small edits; a test fix thought 218 s against 130 s of commands). The tool's ground rules already tell agy to batch reads, merge edits, run the full check once and stop on environment trouble. Your package decides the rest:

- **Turns are the cost; put a turn rhythm in `rules` for big tasks.** Replay benchmark 2026-12-04 (3 real agent-crew tasks re-run from their base commits, offline suite graded outside agy, single runs): the ground-rule rhythm alone cut time 10-20% (582 -> 498 s on the largest). Adding the explicit rule "read everything in one batch, write all edits in one `apply_edits`, test once, no planning tools, no decision log" to the task's `rules` with `fast: true` halved turns (37 -> 18-20) and time (Hydrogen-high 274 -> 148 s; Hydrogen-medium 582 -> 308 s). Medium once skipped one requested test, so check the test list when you use it. Swapping Orchestrator for Hydrogen-high without the rhythm did not help (582 -> 685 s).
- **Effort is the model suffix** (`-low`/`-medium`/`-high`). agy 1.5.18 still rejects `--effort` with a suffixed model (conflict) and with Orchestrator (unsupported); a bare family name such as `gemini-4-neon --effort low` runs but is the same as the `-low` suffix, so keep using suffixes.
- **Use `fast: true` for multi-file search plus many small edits.** A/B on 2026-11-27 (4 paired runs, Hydrogen): total time 21-25% shorter and 6-39% fewer tokens on 98-edit bulk annotation and two 13-14-file renames, every run passed; the plugin is pinned and guarded, see the `fast` field.
- **Pick the model by how settled the plan is.** You wrote the plan and named the files: Hydrogen. agy must plan across several files or parts: Neon (`gemini-4-neon-high`), not Orchestrator. Four Orchestrator runs on spec-complete UI work took 9–15 min each.
- **Hand over what you already know.** Name the files (and line ranges) to read, the hypothesis you formed, and a real data sample when the code parses data — agy wrote a furigana parser from the spec's example and missed the real `<b>`/Anki-space format.
- **Pre-solve the environment in `rules`.** A worktree has no `node_modules`, Docker and secrets: say how to link `node_modules`, which Node to use, and which tests it cannot run (testcontainers need Docker — run those yourself). One unanswered setup question cost several probing commands per run.
- **Keep `verify` fast and targeted.** agy runs the tests itself: the cases for the change or the full suite, whichever is faster (Eric 2026-11-22: fewer round trips). Python goes through `/opt/homebrew/bin/uv`; agy's sandbox cannot read `~/.asdf`, and the tool already drops it from agy's PATH. For a repo with `uv.lock` the tool runs `uv sync --frozen` in the worktree before agy starts (result field `setup`), because agy's sandbox blocks fresh package versions (403 "in cooldown"). git does not work inside agy's sandbox for a worktree; the tool reads changes from git outside.
- **Find out where a slow run's time went.** The result and `~/workspace/.agy-runs/ledger.jsonl` keep `goal`, `conversation_id` and `timing` (turns, model seconds, longest turn, tool seconds, thinking tokens), and they survive cleanup; log lines carry `at` timestamps.
- **One package per landing unit.** Long tasks no longer need splitting just for time because the budget auto-extends while agy makes progress, so split work only by landing unit (separate branches or independent parallel runs, each in its own worktree).
- **Don't ask for extras.** No coverage reports, stress runs or docs unless the task needs them; each is a full extra pass.
- **Ask for short answers in `reply`.** For a short answer, ask agy in `goal` to put it in the structured output's `reply` field instead of writing a file: one turn fewer.

## Claude Code specifics

- The sandbox lets this one command out through `sandbox.excludedCommands: ["agy-delegate *"]` in `~/.claude/settings.json` (agent-crew's admin has its own entry). Never add `dangerouslyDisableSandbox` to it. If it fails with `Operation not permitted`, the exclusion is missing; tell Eric.
- Unattended `agy` runs use `--dangerously-skip-permissions` alongside `--sandbox` (Eric 2026-11-25, FB-066) because print mode soft-denies any confirmation and cancels the run; the guardrails are the worktree, the ground rules and the `hard_rules` PreToolUse hook (`~/.gemini/config/hooks.json`), which denies `git push`/`commit`, deploys and deletes outside the run folder for runs under `.agy-runs/` without a `<run_id>.ship` marker. When `ship: true` creates that marker, the hook allows commits, feature-branch pushes (never `master`/`main`, no force-push or remote branch deletes), `gh pr create`/`merge`, `scripts/deploy.sh`, and read-only `kubectl`, while still blocking secret reads, global installs, deletes outside the run folder, and `gh api` writes.
- Use the Bash tool's background mode for runs over ~8 minutes.

## Anti-patterns

- Delegating a vague goal and then redoing the work yourself: costs both quotas.
- Reading every line agy changed instead of running the check: verification is the verify command plus a look at the diff.
- Using an Orchestrator or Neon/Carbon for a two-minute edit (use Hydrogen).
- Passing whole skills, MCP access, or secrets to agy.
