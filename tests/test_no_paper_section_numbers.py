"""No file outside the paper cites a section of it by number.

Section numbers rot. Two subsections exist and seventeen sections do not: the docs asserted
"Section 3.3", "Section 4.2", "§5" and "§6" in eleven places, and none of them pointed at the
section it claimed to describe. A name survives an insertion; a number does not, and nothing was
checking.

The paper itself is exempt: it uses ``\\ref``, which cannot rot. Files cite a section by its title.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIBLING = ROOT.parent / "gps-experiments"

PATTERNS = (re.compile(r"§\s*\d"), re.compile(r"Sections?\s+\d"))
SUFFIXES = {".py", ".md", ".sh", ".cff", ".yml", ".toml"}


def _files() -> list[Path]:
    roots = [ROOT] + ([SIBLING] if SIBLING.exists() else [])
    found = []
    for root in roots:
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix not in SUFFIXES:
                continue
            if any(part in {".git", "__pycache__", ".openhands", ".pytest_cache"} for part in path.parts):
                continue
            if path.name == Path(__file__).name:
                continue
            if path.parent.name == "src" and path.suffix == ".tex":
                continue
            found.append(path)
    return found


def test_no_hardcoded_paper_sections():
    offenders = []
    for path in _files():
        for number, line in enumerate(path.read_text(errors="ignore", encoding="utf-8").splitlines(), 1):
            if any(p.search(line) for p in PATTERNS):
                shown = path.relative_to(ROOT.parent)
                offenders.append(f"{shown}:{number}: {line.strip()[:70]}")
    assert offenders == [], "cite the section by name, not by number:\n  " + "\n  ".join(offenders)
