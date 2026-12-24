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
WALKTHROUGH = ROOT / "WALKTHROUGH.md"


@pytest.fixture(scope="module")
def pdf_text() -> str:
    assert PDF.exists(), f"{PDF} is missing"
    reader = pypdf.PdfReader(PDF)
    return re.sub(r"\s+", " ", "".join(page.extract_text() or "" for page in reader.pages))


@pytest.fixture(scope="module")
def source() -> str:
    return TEX.read_text(encoding="utf-8")


def test_walkthrough_quotes_numbers_the_paper_prints(pdf_text: str) -> None:
    """The walkthrough's table of numbers is the one place a figure is stated without a pin.

    A figure corrected in the paper and not here leaves both readings plausible, and no test
    notices. Every number in that table must appear in the paper, with commas stripped on both
    sides so ``2,156`` and ``2156`` compare equal.
    """
    text = WALKTHROUGH.read_text(encoding="utf-8")
    marker = "## The numbers you will see quoted"
    assert marker in text, f"the walkthrough lost its section: {marker}"
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]

    quoted = set()
    for line in section.splitlines():
        if line.startswith("|"):
            quoted.update(re.findall(r"\d[\d,]*", line.split("|")[1]))
    assert quoted, "no numbers parsed: the table changed shape"

    haystack = pdf_text.replace(",", "")
    missing = sorted(
        number
        for number in (q.replace(",", "") for q in quoted)
        if not re.search(rf"(?<![\d.]){number}(?![\d])", haystack)
    )
    assert not missing, f"the walkthrough quotes {missing}, which the paper does not print"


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
