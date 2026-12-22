# Brief locks and anti-smoothing: checklists and counterexamples

Two gates added on 2026-12-09 (agent-crew FB-132). They come from Addy Osmani's "Good writing, with or without an agent" (2026-12-08) and from Eric's earlier feedback (FB-050: 流水账, no ranking; FB-053: a title that reads machine-made). The point: a model can do tone and plain-language polish in a minute, but it cannot supply Eric's own experience, measured numbers, failures, or stance. Those have to be pulled out of Eric before drafting, and they have to survive the de-AI-tone rewrite.

- Gate 1, the **brief locks**, runs before the first draft (Workflow step 2).
- Gate 2, the **adversarial edit**, runs on the draft before the de-AI-tone report, and its anti-smoothing part runs again after the de-AI-tone rewrite (Workflow step 8).

## Gate 0: calm voice (2026-12-19, SKILL.md hard rule 1)

Put this in the writer's brief before drafting, and run it as a check on every revision and after the de-AI-tone rewrite (the de-AI-tone detector does not catch these):

1. **Calm and even.** Does any sentence show off, praise the author, or lecture the reader ("here is how I did it", "you should")? Does the conclusion leave room for discussion?
2. **No strong or personified wording.** `scripts/check_style.py` catches the phrases flagged so far; read for new ones it does not know, replace them with plain terms, and add them to its `RULES`. Flagged examples: 「上下文不脏」→「上下文保持专注」, 「有人唱黑脸」→「对抗性检查验证」; also 「外包短工」「扛住」「定死」「白烧」「挑刺」.
3. **Concise.** Can two sentences become one? Is a modifier there only to add emotion? Cut it.

Report the result as a line in the de-AI-tone report: "tone: calm, N phrases replaced (list)".

## Gate 1: four brief locks

Write the four locks at the top of the brief. If any lock is empty, ask Eric for it in one message and stop; do not draft around the gap.

1. **One reader.** Name a single reader and write two lines: what they already know, and what they do not know yet (the gap this post fills). "Everyone interested in AI" is not a reader.
2. **One refutable claim.** One sentence that a reasonable person could disagree with. A subject ("how I built X") is not a claim. Test: can you write the opposite sentence and have it sound sane? If not, it is not a claim yet. A system overview that spans many parts may take a higher-level claim (e.g. "the model proposes, code decides"); if no single claim covers the material, suggest splitting the post instead of forcing one.
3. **Material only Eric has.** At least one of each, locked in the brief with its source:
   - a measured number (a count, a duration, a before/after, a cost), from a log, a commit, a dashboard, or Eric's own words;
   - one thing that went wrong (an incident, a wrong guess, a thing he undid) and what it cost;
   - a stance: what Eric thinks, including what he would not recommend.
   Ask for these as short questions (no more than five). Invite Eric to answer by voice or in loose chat: a rough spoken answer is better raw material than a tidy written one. Keep his answers verbatim in the brief; they are what the anti-smoothing check compares against later.
4. **Copy-paste test, per paragraph.** After drafting, read each paragraph and ask: could this paragraph be pasted unchanged into someone else's post on the same topic? If yes, cut it, or rewrite it around one of the locked numbers, failures, or stances. Signpost paragraphs ("这篇记录三件事…") and generic benefit lists fail most often. A short transition that states why the next part follows from the last one is not a signpost; keep it.

### Brief template (top of the brief)

```text
Reader: <one person>. Knows: <...>. Does not know yet: <...>.
Claim: <one refutable sentence>. Opposite: <the sentence a critic would say>.
Numbers: <number> (source: <...>)
Went wrong: <what happened, what it cost> (source: <...>)
Stance: <what Eric thinks / would not recommend> (Eric's words: "<...>")
Section order: <ranked points per section, rule 12>
```

### Counterexamples

Subject instead of claim (the 2026-11-21 agent-crew post):

```text
Subject: agent-crew：在 Discord 上搭建家庭 AI 助理团队
Claim:   一家人用的 agent，前端直接用 Discord 比自己做 App 更合适：channel/thread 就是 project/session。
Opposite: 家用 agent 应该自己做前端，Discord 的限制太多。
```

The claim gives the post a spine: every section either supports it or is cut.

A paragraph that fails the copy-paste test (real, from the same post):

```text
这篇记录三件事：我想用它做什么，几个关键选择和背后的原因，以及消息、提醒和训练卡片在系统里怎么流转。
```

It fits any project post. Cut it, or replace it with the claim and the one number that made Eric build the thing.

A paragraph that passes (real, same post):

```text
这里只有一台机器，不追求高可用，只要求能自动恢复。
```

It states a choice and its limit; nobody else's post makes exactly this trade.

## Gate 2: adversarial edit and anti-smoothing

Read the draft as a hostile editor would, then check what the de-AI-tone rewrite did to it. De-AI-tone removes patterns; it must not remove the content those patterns sat next to.

### Checklist (run on the draft, then again after the de-AI-tone rewrite)

1. **Causal links.** Look at runs of short sentences side by side. If two sentences are in fact cause and effect, or concession and point, say so with a real connective (因为、所以、虽然、但是、结果、于是). Do not add a connective where there is no real link; a forced 因此 is its own AI tell.
2. **Restructured, not re-headed.** If a section was rewritten, did its argument change order (most important first, rule 12), or did it just gain subheadings and bullets over the same flat list? A list of bold-lead paragraphs of equal length is still 流水账.
3. **Scene, image, stance survive.** Compare the rewrite with Eric's verbatim answers in the brief and with the pre-rewrite draft. Every locked number, failure, and stance must still be there. A rough sentence with a concrete scene beats a smooth one without it; restore the rough one.
4. **Claim still carried.** Each section still serves the claim; the conclusion restates the claim with what the post showed, not a summary of the headings.
5. **Copy-paste test again** on any paragraph the rewrite touched.

When the de-AI-tone report suggests a change that would break items 1–4, keep the original and list it in the report as "kept: anti-smoothing" with the reason.

### Counterexamples (illustrative)

Smoothing that removed the scene:

```text
Before: 升级完 CLI，wiki 又写不进去了，我只好从床上爬起来去开电脑点"允许"。
After:  CLI 升级之后，wiki 的读写权限可能失效，需要回到电脑前处理。
Fix:    keep the Before; it carries the scene and the cost.
```

Short sentences with the cause dropped:

```text
Bad:  任务先写进 SQLite。Pod 会重启。重启后任务还在。
Good: 任务先写进 SQLite，所以 Pod 重启后，没做完的任务还在队列里。
```

Re-headed, not restructured:

```text
Bad:  ### 优点一 … ### 优点二 … ### 优点三 …   (same three paragraphs, same weight, new headings)
Good: one section that leads with the reason that decided it, gives the rest a sentence each.
```

## Rule 7 vs these gates

Hard rule 7 (reasonable abstraction) and the locks do not conflict: abstract what will change and does not explain anything (model names, thresholds, file names); keep the measured numbers and the incident scenes that explain a decision.

## Trial

First run on 2026-12-09 against the 2026-11-21 agent-crew post: `case-2026-12-09-gates-trial.md`.

## English versions: Pangram (optional)

For the English version, Pangram (an AI-text detector) can be used as a second opinion when Eric asks for it or when a passage reads machine-made and you cannot say why. It is not a target: never rewrite just to lower its score, and never let it override the four locks. Pasting an unpublished draft into it sends the text to a third party; ask Eric first.
