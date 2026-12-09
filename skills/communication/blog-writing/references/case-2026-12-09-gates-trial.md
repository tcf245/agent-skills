# Case: brief locks and anti-smoothing, first trial (2026-12-09)

agy (Orchestrator Neon, 156 s) applied Gates 1 and 2 (`brief-and-anti-smoothing.md`) to the published 2026-11-21 agent-crew post (`build-agent-crew-on-discord`), which went through the old workflow (tone rules plus de-AI-tone pass). agy run `20261209-203647-b39e` (its run folder was cleaned up; this file is the record).

## What the gates caught that the old workflow did not

- No single claim: nine top-level sections side by side, an ending that reads as a status report. The only claim-shaped sentence ("对个人和家庭用的 agent 来说，Discord 是我能找到的最合适的管理平台") covers one section.
- Re-headed lists: eight equal subsections under the architecture heading; the Discord section says it ranks its reasons but gives the last three equal length.
- 11 paragraphs failed the copy-paste test, mostly signposts ("这篇记录三件事…", "下面按模块说明…") and generic platform facts.
- Pain points with the scene smoothed away: "wiki 的读写权限经常失效，需要回到电脑前处理" says neither how often nor what it interrupted. The real incidents (a wrong first morning reminder, quota used up twice in a day) are one sentence each.
- Side-by-side clauses hiding cause: the SQLite queue sentence is really "persisted, so a restart loses nothing; but capped at 3 tries to avoid loops".
- Brief locks the text could not fill became five questions for Eric (reader, claim, frequencies, incident scenes, what he would not recommend).

## What the trial changed in the gates

- Overview posts may take a higher-level claim, or should be split (agy: forcing "Discord is best" would cut half the post).
- Transitions that state a causal step are kept; only empty signposts are cut.
- Rule 7 vs the locks: abstract what changes; keep the numbers and scenes that explain a decision.

## Not yet verified

The gates have not run on a new post with Eric answering the lock questions. Next post through `#blog`: record the number of feedback rounds against the earlier cases.
