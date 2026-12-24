"""Every shipped module is in the map, and the map names nothing that is gone.

README section 7 is the map from module to purpose, and it is the only place a reader sees the whole
package at once. It is written by hand, so it drifts: a module added without a line, or a line left
behind after a rename, stays invisible until someone reads both. This compares the map against the
package on disk in both directions, so the map is a checked statement rather than a description that
was true when it was written.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "gps"
README = ROOT / "README.md"

ENTRY_POINTS = {"__init__", "__main__"}


def _mapped() -> set[str]:
    """Module names in the ``gps/`` block of section 7, and only those."""
    text = README.read_text(encoding="utf-8")
    start = text.index("## 7. Layout")
    layout = text[start : text.index("## 8.", start)]
    block = layout[layout.index("gps/") :]
    lines = []
    for line in block.splitlines()[1:]:
        if line and not line.startswith(" "):
            break
        lines.append(line)
    return set(re.findall(r"([a-z_]+)\.py", "\n".join(lines)))


def _on_disk() -> set[str]:
    return {p.stem for p in PACKAGE.glob("*.py")} - ENTRY_POINTS


def test_every_module_is_in_the_map():
    missing = _on_disk() - _mapped()
    assert missing == set(), f"modules missing from README section 7: {sorted(missing)}"


def test_the_map_names_no_module_that_is_gone():
    stale = _mapped() - _on_disk()
    assert stale == set(), f"README section 7 names modules that do not exist: {sorted(stale)}"
