"""Tests for skills/communication/blog-writing/scripts/check_style.py (agent-crew FB-160)."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "skills/communication/blog-writing/scripts/check_style.py"
spec = importlib.util.spec_from_file_location("check_style", SCRIPT)
check_style = importlib.util.module_from_spec(spec)
sys.modules["check_style"] = check_style
spec.loader.exec_module(check_style)


def hits(text: str, level: str = "error") -> list[str]:
    return [f.rule for f in check_style.check(text) if f.level == level]


@pytest.mark.parametrize(
    ("sentence", "rule"),
    [
        ("上下文很快就会变脏。", "strong-wording"),
        ("主 agent 很快就扛不住。", "strong-wording"),
        ("这个功能直接拉满。", "hype"),
        ("就像往清水里倒泥沙。", "metaphor"),
        ("实践证明这是对的。", "assertive-stance"),
        ("说白了很难收尾。", "colloquial"),
        ("所以啊，要拆开。", "colloquial"),
        ("验收质量显著提升。", "vague-effect"),
    ],
)
def test_wording_eric_rejected_is_an_error(sentence, rule):
    assert hits(sentence) == [rule]


@pytest.mark.parametrize(
    "sentence",
    [
        "上下文保持专注，由另一个会话做对抗性检查验证。",
        "综上所述，这个方案在 4 小时的任务里可用。",  # Eric picked this wording in the quiz
        "返工从 5 次降到 2 次，明显的代价是人要多切换几次。",
        "Eric 说过「上下文不脏」这种写法不好，`说白了` 也不要用。",
    ],
)
def test_plain_wording_and_quoted_mentions_pass(sentence):
    assert hits(sentence) == []


def test_a_literal_comparison_only_warns():
    text = "很难像常驻会话那样逐轮打磨。"
    assert hits(text) == []
    assert hits(text, "warn") == ["comparison"]


def test_a_term_warns_once_unless_the_first_use_has_chinese():
    assert hits("用 subagent 分工，再开一个 subagent。", "warn") == ["bare-term"]
    assert hits("用子代理（subagent）分工，再开一个 subagent。", "warn") == []


def test_code_blocks_allow_wording_but_no_chinese():
    assert hits("```text\nrun it\n```\n正文。") == []
    assert hits("```text\n运行\n```\n正文。") == ["cjk-in-code"]


def test_private_values_are_reported_without_being_printed():
    findings = check_style.check("联系 someone@mail.test，频道 1584933497272012926。")
    assert {f.rule for f in findings} == {"privacy-email", "privacy-account-id"}
    assert "1584933497272012926" not in "".join(map(str, findings))


def test_frontmatter_title_language_and_allowed_words():
    assert hits("---\ntitle: 你好：为什么建，以及怎么搭\n---\n正文。") == ["stacked-title"]
    assert hits("---\nstyle_allow: [说白了]\n---\n说白了，就像这样。") == ["metaphor"]
    assert hits("---\nstyle_allow:\n  - 说白了\n---\n说白了。") == []
    assert hits("---\nlang: en\n---\nThis is a game-changer.") == ["hype-en"]
    findings = check_style.check("---\ntitle: x\n---\n第一行\n说白了")
    assert findings[0].line == 5


def test_exit_code(tmp_path, capsys):
    good, bad = tmp_path / "good.md", tmp_path / "bad.md"
    good.write_text("正文。", encoding="utf-8")
    bad.write_text("说白了。", encoding="utf-8")
    assert check_style.main([str(good)]) == 0
    assert check_style.main([str(good), str(bad)]) == 1
    assert "L1 [error] colloquial" in capsys.readouterr().out
