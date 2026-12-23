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
    return TEX.read_text()


def test_every_section_is_in_the_pdf(pdf_text: str, source: str) -> None:
    titles = re.findall(r"\\section\{([^}]*)\}", source)
    assert titles, "no sections parsed from the source"
    missing = [t for t in titles if re.sub(r"\s+", " ", t) not in pdf_text]
    assert missing == [], f"the PDF is behind the source; rebuild it. Missing: {missing}"


def test_generated_numbers_are_rendered(pdf_text: str) -> None:
    # 2{,}000 has a brace group inside the value, so [^}]* stops early
    values = re.findall(r"\\newcommand\{\\fact\w+\}\{((?:[^{}]|\{[^{}]*\})*)\}", FACTS.read_text())
    assert values, "facts.tex defines nothing"
    missing = [v for v in values if v.replace("{,}", ",") not in pdf_text]
    assert missing == [], f"facts.tex generates numbers the PDF does not print: {missing}"


def test_the_version_in_the_pdf_is_the_declared_one(pdf_text: str) -> None:
    declared = re.search(r'^version = "(\d+\.\d+)\.', (ROOT / "pyproject.toml").read_text(), re.M)
    assert declared is not None
    assert f"v{declared.group(1)}" in pdf_text, f"the PDF was not built from version {declared.group(1)}"
