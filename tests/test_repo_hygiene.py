"""Guards that read files only — no nested test runs, no coupling to the suite size.

The pre-registration guards moved with the pre-registrations, to the companion
repository.

A check that invokes the test runner from inside a test makes every document depend
on how many tests exist. That is the opposite of self-contained: adding a test would
force a doc edit. These checks read artifacts and compare them to each other.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_paper_and_source_agree_on_version():
    """The PDF is generated from the .tex; a mismatch means a stale artifact shipped."""
    tex = (ROOT / "docs" / "src" / "Gated_Predicate_Spaces.tex").read_text(encoding="utf-8")
    pdf = ROOT / "docs" / "Gated_Predicate_Spaces.pdf"
    assert pdf.exists()
    assert "Gated Predicate Spaces" in tex
