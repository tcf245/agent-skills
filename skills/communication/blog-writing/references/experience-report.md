# Experience report: the reasoning chain

For a post about practice and trade-offs: ways of working that were tried, compared and judged. Added 2026-12-22 (agent-crew FB-162) after Eric found that a finished post had correct sections but no line of reasoning the reader could follow. The order is his: first way, its drawbacks, next way, its drawbacks, current practice with benefits and drawbacks, then the causes, then a comparison, then a personal view of which scenario suits which way.

## 1. Write `chain.md` first

It sits next to `zh.md` and holds the reasoning without prose. The draft's frontmatter says `genre: experience`; `check_style.py` then refuses the draft until the chain is complete. Keys are English, values are in the language of the post.

```text
main line: <one sentence: what I now think, and the path that led there>

## Step: <a way that was tried>
- why: <what problem it was meant to solve; for step 2 onward, the problem the previous step left>
- did: <what was done>
- solved: <what it did solve; every way that was tried solved something>
- left: <the problem that remained; the last step has one too>
- source: <link, file path, [[page]], date, FB number or 「verbatim words」>

## Cause: <one reason behind the difference>
- phenomenon: <what was observed>
- mechanism: <how that comes about, step by step>
- evidence: <the run, the number or the page that supports it>
- type: measured | cited | inferred
- against: <a source or fact that points the other way; at least one cause has it>
```

A field with no material is a question for Eric, not something to fill in. The first version of the multi-session post stated that "standards drifted after a few rounds" and that a problem "came right in the second round"; neither had a source, and both were cut. When a motive is worked out from later remarks and not stated by Eric, say so in `source` and list it in the report.

## 2. Draft from the chain

1. **Opening:** one sentence with the current conclusion, then the main line in brief (what was tried, in what order, why it changed), then the size of the evidence. A reader who does not know the main line gets lost in the process (Eric, 2026-12-22).
2. **Steps, in the order they happened.** Each opens with the problem left by the one before.
3. **Causes.** One subsection per cause. Keep measured, cited and inferred apart in the wording ("这次运行里", "某篇文章提到", "我的推测是"). Put the opposing source in the text, not only in the chain.
4. **Comparison table:** pros, cons and fitting scenario for each way. Do not repeat it in prose.
5. **Conclusion:** which way I would choose under which conditions, as a personal view. No overall winner.

## 3. Review by a reader who did not write it

Give the draft (without the chain) to another model or person and ask for these four, with quotes:

1. The first sentence of each section, read in a row, forms one line of reasoning.
2. Swapping any two steps breaks the post. If it does not, the link between them is missing.
3. Every 我试过 or 我发现 has a source in `chain.md` (give the reviewer the chain for this one, after the other three).
4. The reviewer can say in their own words why each change of approach happened, and which way fits their own work.
