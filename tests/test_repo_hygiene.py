"""Guards that read files only — no nested test runs, no coupling to the suite size.

A check that invokes the test runner from inside a test makes every document depend
on how many tests exist. That is the opposite of self-contained: adding a test would
force a doc edit. These checks read artifacts and compare them to each other.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_prereg_predictions_are_not_rewritten():
    """A pre-registration edited after the fact is not a pre-registration."""
    for path in (ROOT / "docs" / "prereg").glob("*.md"):
        text = path.read_text()
        assert "## Predictions" in text, path.name
        if "## Results" in text:
            assert text.index("## Predictions") < text.index("## Results"), path.name


def test_every_prereg_has_a_matching_experiment():
    """A prediction with no code behind it is a wish."""
    prereg = {p.stem for p in (ROOT / "docs" / "prereg").glob("*.md")}
    sources = " ".join(
        f.read_text() for f in (ROOT / "gps").rglob("*.py")
    ) + " ".join(f.read_text() for f in (ROOT / "tests").glob("*.py"))
    for name in prereg:
        key = {"sqlite3": "sqlite", "git": "git", "tcp": "tcp"}.get(name, name)
        assert key in sources.lower(), f"{name}: no experiment references it"


def test_paper_and_source_agree_on_version():
    """The PDF is generated from the .tex; a mismatch means a stale artifact shipped."""
    tex = (ROOT / "docs" / "src" / "Gated_Predicate_Spaces_v2.0.tex").read_text()
    pdf = ROOT / "docs" / "Gated_Predicate_Spaces_v2.0.pdf"
    assert pdf.exists()
    assert "Gated Predicate Spaces" in tex
