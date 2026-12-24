"""Every file is read and written as UTF-8, on every platform.

The default encoding of ``open`` is the platform's, not UTF-8. On Linux it is UTF-8, so a missing
``encoding=`` is invisible; on Windows it is cp1252, where this repository's operators decode to
other characters. ``test_no_hardcoded_paper_sections`` failed on Windows for exactly that reason:
the three bytes of ``\u2227`` are ``E2 88 A7``, and ``A7`` is ``\u00a7`` in cp1252, so the docstring
line ``0 \u2264 queue \u2264 buffer \u2227 0 \u2264 inflight`` decoded to ``\u00a7 0`` and looked
like a citation of section zero.

This holds the calls rather than the platform: no ``read_text``, ``write_text`` or text-mode
``open`` may omit ``encoding``, so the suite behaves the same wherever it runs.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIBLING = ROOT.parent / "gps-experiments"
SKIP = {".git", "__pycache__", ".pytest_cache", ".openhands"}
CALLS = {"read_text", "write_text", "open"}


def _sources():
    roots = [ROOT] + ([SIBLING] if SIBLING.exists() else [])
    for root in roots:
        for path in root.rglob("*.py"):
            if SKIP & set(path.parts):
                continue
            yield path


def _text_mode(node: ast.Call) -> bool:
    """``open`` in binary mode takes no encoding; everything else does."""
    mode = None
    if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
        mode = node.args[1].value
    for keyword in node.keywords:
        if keyword.arg == "mode" and isinstance(keyword.value, ast.Constant):
            mode = keyword.value.value
    return not (isinstance(mode, str) and "b" in mode)


def test_every_file_call_names_its_encoding():
    offenders = []
    for path in _sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
            if name not in CALLS:
                continue
            if name == "open" and not isinstance(node.func, ast.Name):
                continue  # os.open and friends take flags, not an encoding
            if any(keyword.arg == "encoding" for keyword in node.keywords):
                continue
            if name == "open" and not _text_mode(node):
                continue
            offenders.append(f"{path.relative_to(ROOT.parent)}:{node.lineno}: {name}()")
    assert offenders == [], "name the encoding:\n  " + "\n  ".join(offenders)
