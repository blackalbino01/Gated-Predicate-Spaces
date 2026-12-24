"""The files a reader reads before the paper are the ones the repository has.

Two of them had drifted and nothing noticed. ``docs/src/Gated_Predicate_Spaces.txt`` is the paper as
plain text and sat at v2.7 -- old wording, old ladder, no related work -- because no test read it.
``WALKTHROUGH.md`` pointed at ``gps/gate.py`` for ``SchemaGate`` and at ``gps/adapters/__init__.py``
for ``SchemaLoop``, both of which live in ``gps/adapters/base.py``; a reader who follows a pointer
and finds nothing has been told the code does not exist.

Version, markers and paths are what this holds. Each is what a reader hits first: the header they
see, the section they came for, and the file they were sent to.
"""

from __future__ import annotations

import re
from pathlib import Path

from gps import __version__

ROOT = Path(__file__).resolve().parents[1]
TEXT = ROOT / "docs" / "src" / "Gated_Predicate_Spaces.txt"
WALKTHROUGH = ROOT / "WALKTHROUGH.md"


def test_text_copy_is_the_current_paper():
    lines = TEXT.read_text(encoding="utf-8").splitlines()
    assert lines[0] == f"Gated Predicate Spaces (v{__version__})"
    body = "\n".join(lines)
    for marker in ("Related work", "Status of each claim", "Definition 1"):
        assert marker in body, marker


def _resolve(path: str) -> Path | None:
    target = (ROOT / path).resolve()
    if target.exists():
        return target
    if path.startswith("../gps-experiments/"):
        return None  # companion repository, not always checked out beside this one
    raise AssertionError(f"{path} does not exist")


def test_walkthrough_paths_resolve():
    """Every path the walkthrough names must exist."""
    text = WALKTHROUGH.read_text(encoding="utf-8")
    paths = set(re.findall(r"`([\w./-]+\.(?:py|md|sh|tex))`", text))
    assert paths, "no paths found: the walkthrough changed shape"
    for path in sorted(paths):
        _resolve(path)


def test_walkthrough_names_the_right_file():
    """A path that exists is not enough: the symbol must be in it.

    The original defect pointed at ``gps/gate.py`` for ``SchemaGate``. That file exists, so a
    path check passes and the reader still finds nothing. Each ``path`` (``Name``) pair in the
    walkthrough is held to both halves.
    """
    text = WALKTHROUGH.read_text(encoding="utf-8")
    pairs = re.findall(r"`([\w./-]+\.py)`\s*\(`(\w+)(?:\.\w+)?`\)", text)
    assert pairs, "no path (symbol) pairs found: the walkthrough changed shape"
    for path, name in pairs:
        target = _resolve(path)
        if target is None:
            continue
        source = target.read_text(encoding="utf-8")
        assert re.search(rf"^\s*(?:class|def) {name}\b", source, re.MULTILINE), (
            f"{name} is not defined in {path}"
        )
