"""Trace investigation and LLM-output validation tests."""

from __future__ import annotations

from backend.analysis.investigate import investigate
from backend.analysis.llm_review import LLMIssue, LLMReview, validate

SRC = {"svc/auth.py": 'import os\ndef check(user):\n    return user["name"]\n\ndef login(u):\n    return check(u)\n'}

TRACE = """Traceback (most recent call last):
  File "/srv/app/svc/auth.py", line 4, in login
    return check(u)
  File "/srv/app/svc/auth.py", line 2, in check
    return user["name"]
KeyError: "name"
"""


def test_innermost_repo_frame_is_first_candidate() -> None:
    inv = investigate(TRACE, list(SRC), SRC.get)
    assert inv.exception == "KeyError"
    assert inv.frames_in_repo == 2
    assert [(c.path, c.line, c.function) for c in inv.candidates] == [
        ("svc/auth.py", 2, "check"),
        ("svc/auth.py", 4, "login"),
    ]
    assert inv.candidates[0].confidence > inv.candidates[1].confidence
    assert "not a proven root cause" in inv.note


def test_no_mapped_frame_says_so() -> None:
    inv = investigate(TRACE, ["other/file.py"], lambda p: None)
    assert inv.candidates == []
    assert inv.frames_in_repo == 0
    assert "No frame maps" in inv.note


def test_llm_issue_with_missing_line_is_dropped() -> None:
    text = "a = 1\nb = eval(x)\n"
    review = LLMReview(
        issues=[
            LLMIssue(
                line=2,
                category="security",
                severity="high",
                confidence=0.95,
                title="eval",
                explanation="e",
                fixed_line="b = ast.literal_eval(x)",
            ),
            LLMIssue(
                line=99,
                category="security",
                severity="high",
                confidence=0.9,
                title="ghost",
                explanation="e",
                fixed_line="x",
            ),
            LLMIssue(
                line=1,
                category="made-up",
                severity="high",
                confidence=0.9,
                title="bad cat",
                explanation="e",
                fixed_line="x",
            ),
        ]
    )
    kept = validate("app/x.py", text, review)
    assert [k["title"] for k in kept] == ["eval"]
    assert kept[0]["confidence"] == 0.7  # capped
    assert kept[0]["source"] == "llm"
    assert kept[0]["snippet"] == "b = eval(x)"
