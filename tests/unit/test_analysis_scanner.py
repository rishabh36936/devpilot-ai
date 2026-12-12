"""Scanner tests against a fixture with known planted issues. Expected lines are located by their marker comment."""

from __future__ import annotations

from pathlib import Path

from backend.analysis.scanner import scan_text, should_scan

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "analysis_repo"


def _line(text: str, marker: str) -> int:
    for i, ln in enumerate(text.splitlines(), start=1):
        if marker in ln:
            return i
    raise AssertionError(f"marker not found: {marker}")


def test_planted_issues_detected_at_exact_lines() -> None:
    text = (FIX / "app" / "settings.py").read_text()
    found = {(f.rule_id, f.line) for f in scan_text("app/settings.py", text)}
    assert ("SECRET-ANTHROPIC_KEY", _line(text, "planted: fake secret")) in found
    assert ("PY-YAML-UNSAFE-LOAD", _line(text, "planted: unsafe yaml load")) in found
    assert ("PY-PICKLE-LOAD", _line(text, "planted: unsafe deserialization")) in found
    assert ("PY-SHELL-TRUE", _line(text, "planted: shell=True")) in found
    assert ("PY-SQL-FSTRING", _line(text, "planted: SQL f-string")) in found


def test_clean_controls_are_not_flagged() -> None:
    text = (FIX / "app" / "settings.py").read_text()
    flagged_lines = {f.line for f in scan_text("app/settings.py", text)}
    safe_yaml = _line(text, "yaml.safe_load")
    safe_list = _line(text, '["ls", path]')
    assert safe_yaml not in flagged_lines
    assert safe_list not in flagged_lines


def test_clean_file_has_no_findings() -> None:
    assert scan_text("app/clean.py", (FIX / "app" / "clean.py").read_text()) == []


def test_secret_is_redacted_in_snippet() -> None:
    text = (FIX / "app" / "settings.py").read_text()
    secret = [f for f in scan_text("app/settings.py", text) if f.rule_id.startswith("SECRET-")]
    assert secret, "planted secret not detected"
    for f in secret:
        assert "sk-ant" not in f.snippet
        assert "[REDACTED]" in f.snippet


def test_fix_diff_is_a_unified_diff_citing_the_line() -> None:
    text = (FIX / "app" / "settings.py").read_text()
    f = next(x for x in scan_text("app/settings.py", text) if x.rule_id == "PY-YAML-UNSAFE-LOAD")
    assert f.fix_diff.startswith("--- a/app/settings.py")
    assert "+data = yaml.safe_load(stream)" in f.fix_diff
    assert f"@@ line {f.line} @@" in f.fix_diff


def test_should_scan_skips_vendor_and_binary_extensions() -> None:
    assert should_scan("app/x.py", 10)
    assert not should_scan("node_modules/lib/x.js", 10)
    assert not should_scan("app/logo.png", 10)
    assert not should_scan("app/big.py", 10_000_000)
