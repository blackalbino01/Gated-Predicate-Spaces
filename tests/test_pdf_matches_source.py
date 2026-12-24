"""The checked-in PDF says what the source says.

``docs/Gated_Predicate_Spaces.pdf`` is what a reader downloads, and nothing compared it to the tex.
A section inserted into the source and not rebuilt leaves the PDF one section behind, with every
number in it still internally consistent -- the gate reads the tex, so it has no opinion.

Structure is what this holds: every section title in the source appears in the PDF, every number
``facts.tex`` generates is rendered, and the version is the one ``pyproject`` declares. Prose edited
without a rebuild moves none of those, and a stale build is what a reader would notice first.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pypdf = pytest.importorskip("pypdf")

ROOT = Path(__file__).resolve().parents[1]
TEX = ROOT / "docs" / "src" / "Gated_Predicate_Spaces.tex"
FACTS = ROOT / "docs" / "src" / "facts.tex"
PDF = ROOT / "docs" / "Gated_Predicate_Spaces.pdf"


@pytest.fixture(scope="module")
def pdf_text() -> str:
    assert PDF.exists(), f"{PDF} is missing"
    reader = pypdf.PdfReader(PDF)
    return re.sub(r"\s+", " ", "".join(page.extract_text() or "" for page in reader.pages))


@pytest.fixture(scope="module")
def source() -> str:
    return TEX.read_text(encoding="utf-8")


def test_every_section_is_in_the_pdf(pdf_text: str, source: str) -> None:
    titles = re.findall(r"\\section\{([^}]*)\}", source)
    assert titles, "no sections parsed from the source"
    missing = [t for t in titles if re.sub(r"\s+", " ", t) not in pdf_text]
    assert missing == [], f"the PDF is behind the source; rebuild it. Missing: {missing}"


def test_generated_numbers_are_rendered(pdf_text: str) -> None:
    # 2{,}000 has a brace group inside the value, so [^}]* stops early
    values = re.findall(r"\\newcommand\{\\fact\w+\}\{((?:[^{}]|\{[^{}]*\})*)\}", FACTS.read_text(encoding="utf-8"))
    assert values, "facts.tex defines nothing"
    missing = [v for v in values if v.replace("{,}", ",") not in pdf_text]
    assert missing == [], f"facts.tex generates numbers the PDF does not print: {missing}"


def test_the_version_in_the_pdf_is_the_declared_one(pdf_text: str) -> None:
    declared = re.search(r'^version = "(\d+\.\d+)\.', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    assert declared is not None
    assert f"v{declared.group(1)}" in pdf_text, f"the PDF was not built from version {declared.group(1)}"


def test_no_double_hyphen_survives_into_the_text(pdf_text: str) -> None:
    """In LaTeX `--` is an en dash and `---` an em dash. One printed literally is a typo."""
    assert "--" not in pdf_text


def dangling_dashes(text: str) -> list[str]:
    return [line for line in text.splitlines() if re.search(r"\s[\u2013\u2014-]$", line)]


def test_no_line_ends_on_a_dash(pdf_text: str) -> None:
    """A break after an em dash leaves it hanging at the margin."""
    dangling = dangling_dashes(pdf_text)
    assert not dangling, f"dash at end of line: {dangling[:3]}"


def test_the_dangling_dash_predicate_catches_one() -> None:
    assert dangling_dashes("a word \u2014\nnext line") == ["a word \u2014"]
    assert dangling_dashes("a word \u2014 next") == []
