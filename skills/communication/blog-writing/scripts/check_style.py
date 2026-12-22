#!/usr/bin/env python3
"""Check a blog draft against the style rules that can be counted (agent-crew FB-160).

Usage: check_style.py DRAFT.md [...]      exit 1 when an error is found; warnings do not fail

Rules that a pattern can decide live here, not as prose in SKILL.md. agent-crew's `blog_draft` tool runs this file
before it writes to Notion, so a draft with errors cannot be saved there. Standard library only: it also runs in the Pod.

Not checked, because the author is naming the words and not using them: quoted text, inline code, URLs.
Eric can allow a word for one post with frontmatter `style_allow: [word, ...]`.

Adding a rule: only for feedback Eric really gave. Add the bad sentence and a sentence that must pass to
scripts/test_blog_style.py. Start with "warn" when the pattern also hits text Eric approved.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

ERROR, WARN = "error", "warn"
CJK = r"\u4e00-\u9fff\u3040-\u30ff"


@dataclass(frozen=True)
class Rule:
    id: str
    level: str
    langs: tuple[str, ...]
    pattern: str
    fix: str


@dataclass(frozen=True)
class Finding:
    line: int
    level: str
    rule: str
    text: str
    fix: str

    def __str__(self) -> str:
        return f"L{self.line} [{self.level}] {self.rule}: {self.text} -> {self.fix}"


RULES = (
    Rule("strong-wording", ERROR, ("zh",),
         r"上下文[^，。；]{0,6}脏|变脏|唱黑脸|外包短工|扛住|扛不住|硬扛|定死|白烧|挑刺|ICU|集体失忆|断片|暴殄天物|榨干|很脆",
         "平和地直接描述事实，不用浓烈或拟人化的说法（如「上下文保持专注」「对抗性检查验证」）"),
    Rule("hype", ERROR, ("zh",),
         r"拉满|炸裂|封神|王炸|杀疯了|天花板|绝绝子|重磅|颠覆|震惊",
         "去掉网络流行语和营销词"),
    Rule("metaphor", ERROR, ("zh",),
         r"就像|好比|仿佛|宛如|犹如",
         "不用比喻，直接写发生了什么"),
    Rule("comparison", WARN, ("zh",),  # warn: the approved multi-session post compares literally (像常驻会话那样)
         r"(?<!就)像[^，。；！？\n]{1,24}(?:一样|似的|那样)",
         "如果是比喻就改成直接描述；真实的同类比较可以留"),
    Rule("assertive-stance", ERROR, ("zh",),
         r"实践证明|最佳方案|亲测|直接翻倍|是时候[^，。\n]{0,8}了",
         "写清解决了什么、代价是什么、样本多大，结论留讨论余地"),
    Rule("colloquial", ERROR, ("zh",),
         r"说白了|那?问题来了|所以啊|瞎忙|瞎折腾|搞半天|搞定",
         "改成书面或中性的说法"),
    Rule("vague-effect", ERROR, ("zh",),
         r"(?:显著|大幅|极大)(?:度)?地?(?:提升|提高|改善|降低|减少|优化|增强|缩短|节省)",
         "写实测数字（前后对比、次数、时长）；没有数字就删掉这句"),
    Rule("hype-en", ERROR, ("en",),
         r"(?i)\b(?:game[- ]chang(?:er|ing)|revolutionary|mind-blowing|blazing(?:ly)? fast|in conclusion|it is worth noting)\b",
         "say plainly what happened, or cut it"),
)

# English terms that have a settled Chinese name; the first use in prose is written 中文（English）.
TERMS = {
    "subagent": "子代理",
    "session": "会话",
    "orchestrator": "编排者",
    "workflow": "工作流",
    "pipeline": "流水线",
}

FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
MENTION_RE = re.compile(r"`[^`\n]*`|「[^」\n]*」|『[^』\n]*』|“[^”\n]*”|\"[^\"\n]*\"|https?://[^\s)>]+|\]\([^)\n]*\)")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}")
SNOWFLAKE_RE = re.compile(r"(?<!\d)\d{17,20}(?!\d)")
TITLE_RE = re.compile(r"[：:].*，\s*(?:以及|并且|还有)")


def _split_frontmatter(lines: list[str]) -> tuple[dict[str, tuple[int, str]], int]:
    """Return {key: (line number, raw value)} and the index of the first body line."""
    if not lines or lines[0].strip() != "---":
        return {}, 0
    meta: dict[str, tuple[int, str]] = {}
    key = ""
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return meta, i + 1
        item = re.match(r"\s*-\s+(.+)", line)
        field = re.match(r"([A-Za-z_]+):\s*(.*)", line)
        if field:
            key = field.group(1)
            meta[key] = (i + 1, field.group(2).strip())
        elif item and key:
            meta[key] = (meta[key][0], f"{meta[key][1]},{item.group(1)}")
    return {}, 0


def check(text: str) -> list[Finding]:
    """Return every finding in a Markdown draft, in line order."""
    lines = text.splitlines()
    meta, start = _split_frontmatter(lines)
    lang = meta.get("lang", (0, "zh"))[1].strip("'\"") or "zh"
    allowed = {w.strip(" '\"") for w in meta.get("style_allow", (0, ""))[1].strip("[]").split(",")} - {""}
    rules = [r for r in RULES if lang in r.langs]
    found: list[Finding] = []
    seen_terms: set[str] = set()

    def add(line: int, level: str, rule: str, matched: str, fix: str) -> None:
        if not any(word in matched for word in allowed):
            found.append(Finding(line, level, rule, matched, fix))

    def prose(line_no: int, line: str) -> None:
        for private, name in ((EMAIL_RE, "email"), (SNOWFLAKE_RE, "account-id")):
            if private.search(line):  # never echo the value
                found.append(Finding(line_no, ERROR, f"privacy-{name}", "(hidden)", "删掉或打码"))
        clean = MENTION_RE.sub(lambda m: " " * len(m.group()), line)
        for rule in rules:
            for match in re.finditer(rule.pattern, clean):
                add(line_no, rule.level, rule.id, match.group(), rule.fix)
        if lang != "zh":
            return
        for term, chinese in TERMS.items():
            match = re.search(rf"(?i)(?<![A-Za-z]){term}s?(?![A-Za-z])", clean)
            if match and term not in seen_terms:
                seen_terms.add(term)
                if not re.search(rf"[{CJK}]\s*[（(]\s*$", clean[: match.start()]):
                    add(line_no, WARN, "bare-term", match.group(), f"第一次出现写成「{chinese}（{term}）」")

    if "title" in meta:
        line_no, title = meta["title"]
        prose(line_no, title.strip("'\""))
        if TITLE_RE.search(title):
            add(line_no, ERROR, "stacked-title", title, "标题写短，只说主题，不用「X：A，以及 B」")

    fence = ""
    for i, line in enumerate(lines[start:], start=start + 1):
        marker = FENCE_RE.match(line)
        if fence:
            if marker and line.strip().startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
            elif re.search(f"[{CJK}]", line):
                add(i, ERROR, "cjk-in-code", line.strip()[:40], "代码块里只用英文，中文移到正文")
        elif marker:
            fence = marker.group(1)
        else:
            prose(i, line)
    return found


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    failed = False
    for name in argv:
        findings = check(Path(name).read_text(encoding="utf-8"))
        errors = sum(f.level == ERROR for f in findings)
        failed = failed or errors > 0
        print(f"{name}: {errors} errors, {len(findings) - errors} warnings")
        for finding in findings:
            print(f"  {finding}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
