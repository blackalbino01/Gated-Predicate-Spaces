"""Documentation does not carry counts that go stale on the next commit.

"252 tests" appeared in the README, in the WALKTHROUGH, and as "233 tests" in the experiments
README. Each was correct when written and wrong within a release, and none was checked. A count in
prose is a copy of something the suite already knows; writing "the suite" costs nothing and cannot
rot.

Version strings are exempt: they are checked against pyproject by test_version.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIBLING = ROOT.parent / "gps-experiments"

# "252 tests", "95 pins", "167 checks" -- a number standing in front of a thing the code counts.
PATTERN = re.compile(r"\b\d{2,4}\s+(tests?|pins|checks|modules|sections|claims)\b", re.I)
SUFFIXES = {".py", ".md", ".sh"}


def test_no_counts_in_prose():
    offenders = []
    for root in filter(None, (ROOT, SIBLING if SIBLING.exists() else None)):
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix not in SUFFIXES:
                continue
            if any(p in {".git", "__pycache__", ".openhands", ".pytest_cache"} for p in path.parts):
                continue
            if path.name in {Path(__file__).name, "paper_facts.py"}:
                continue  # the checks below name these counts on purpose
            for n, line in enumerate(path.read_text(errors="ignore", encoding="utf-8").splitlines(), 1):
                if PATTERN.search(line):
                    offenders.append(f"{path.relative_to(ROOT.parent)}:{n}: {line.strip()[:70]}")
    assert offenders == [], "state what the number is, not how many:\n  " + "\n  ".join(offenders)
