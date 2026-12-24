"""The library must not read a clock. Time is an input, not an ambient fact.

This is the mechanical form of the rule: if `gps/` never imports `time` or `datetime`,
no result can depend on when it ran. A harness may measure real time and pass it in —
that is the edge, and it is outside this check.
"""

from __future__ import annotations

import ast
from pathlib import Path

LIB = Path(__file__).resolve().parents[1] / "gps"
FORBIDDEN = {"time", "datetime", "calendar"}


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


def test_library_never_imports_a_clock():
    offenders = {}
    for path in LIB.rglob("*.py"):
        hits = _imported_modules(path) & FORBIDDEN
        if hits:
            offenders[str(path.relative_to(LIB))] = sorted(hits)
    assert not offenders, f"ambient clock imported in: {offenders}"


def test_the_rule_is_actually_checkable():
    """Guard against the check silently passing because it found no files."""
    assert len(list(LIB.rglob("*.py"))) > 10
