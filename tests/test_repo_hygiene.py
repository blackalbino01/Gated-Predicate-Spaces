"""Guards against documentation drift.

The README cites an exact test count, and an exact count that silently disagrees with
reality is a small lie in a repository whose paper has a section on which claims are
measured. This test fails the moment the two diverge, so the number is corrected in
the same commit that changes it. The paper deliberately carries no test count: it
cites experiment sizes, which change when the science changes, not when a test is
added.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"


def collected() -> int:
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    match = re.search(r"(\d+) tests? collected", out.stdout)
    assert match, out.stdout[-2000:]
    return int(match.group(1))


def cited(path: Path, pattern: str) -> int:
    match = re.search(pattern, path.read_text())
    assert match, f"no test count found in {path.name}"
    return int(match.group(1))


def test_readme_count_matches_the_suite():
    assert cited(README, r"# (\d+) tests") == collected()


def test_prereg_predictions_are_not_rewritten():
    """A pre-registration that gets edited after the fact is not a pre-registration."""
    for path in (ROOT / "docs" / "prereg").glob("*.md"):
        text = path.read_text()
        assert "## Predictions" in text, path.name
        if "## Results" in text:
            assert text.index("## Predictions") < text.index("## Results"), path.name
