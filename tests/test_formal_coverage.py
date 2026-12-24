"""Every theorem and proposition in the paper is accounted for in the formal skeleton.

`formal/` is a mapping from the paper's formal claims to Lean statements. A mapping with a
silent hole is worse than no mapping, because a reader takes it for coverage. This test makes
the hole impossible to leave silently: each label in the paper must appear in
`formal/README.md`, and the README may not name a label the paper does not have.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEX = ROOT / "docs" / "src" / "Gated_Predicate_Spaces.tex"
README = ROOT / "formal" / "README.md"

LABEL = re.compile(r"\b((?:thm|prop):[a-z]+)\b")

# The statements the skeleton was written against. A new theorem or proposition in the paper
# should force a visit to `formal/`, so this set failing is the intended signal.
SKELETON_STATEMENTS = {
    "thm:soundness",
    "prop:asymmetry",
    "prop:capacity",
    "prop:decides",
    "prop:refinement",
    "prop:operators",
}


def _labels(text: str) -> set[str]:
    return set(LABEL.findall(text))


def test_the_paper_still_has_the_statements_the_skeleton_was_written_against() -> None:
    assert _labels(TEX.read_text(encoding="utf-8")) == SKELETON_STATEMENTS


def test_every_formal_claim_in_the_paper_is_mapped() -> None:
    paper = _labels(TEX.read_text(encoding="utf-8"))
    mapped = _labels(README.read_text(encoding="utf-8"))
    assert not paper - mapped, f"unmapped in formal/README.md: {sorted(paper - mapped)}"


def test_the_skeleton_maps_nothing_the_paper_does_not_have() -> None:
    paper = _labels(TEX.read_text(encoding="utf-8"))
    mapped = _labels(README.read_text(encoding="utf-8"))
    assert not mapped - paper, f"formal/README.md names labels the paper lacks: {sorted(mapped - paper)}"


def test_the_skeleton_states_what_it_does_not_prove() -> None:
    """A skeleton that only lists successes reads as complete."""
    text = README.read_text(encoding="utf-8")
    assert "What this does not establish" in text
