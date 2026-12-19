"""GNU make as a freshness oracle. Predictions in `docs/prereg/make.md`."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import pytest

from gps.oracles.make_staleness import (
    build_project,
    gate_accepts_dag,
    gate_says_current,
    make_says_current,
    make_would_rebuild,
    set_mtime,
)

ORDERINGS = [
    ("target newer", 100, 0),
    ("target older", 0, 100),
    ("equal", 50, 50),
]


@pytest.mark.parametrize("label,target_offset,source_offset", ORDERINGS)
def test_make_and_gate_agree_on_every_mtime_ordering(label, target_offset, source_offset):
    """P1: make -q and the gate agree on freshness, with tau = 0."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        build_project(root)
        set_mtime(root / "out.txt", target_offset)
        set_mtime(root / "in.txt", source_offset)

        assert make_says_current(root) == gate_says_current(target_offset, source_offset), label


def test_dry_run_names_exactly_the_stale_target():
    """P2: make -n rebuilds exactly when the gate marks the artifact stale."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        build_project(root)

        set_mtime(root / "out.txt", 100)
        set_mtime(root / "in.txt", 0)
        assert not make_would_rebuild(root)
        assert gate_says_current(100, 0)

        set_mtime(root / "out.txt", 0)
        set_mtime(root / "in.txt", 100)
        assert make_would_rebuild(root)
        assert not gate_says_current(0, 100)


def test_a_cycle_is_dropped_by_make_and_refused_by_the_gate():
    """P3: predicted divergence. make warns and continues; the gate refuses."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "Makefile").write_text("a: b\n\t@echo a\nb: a\n\t@echo b\n")
        run = subprocess.run(["make"], cwd=root, capture_output=True, text=True, check=False)

        assert run.returncode == 0, "make is expected to continue past a cycle"
        assert "Circular" in run.stderr

    assert gate_accepts_dag([("a", "b"), ("b", "a")]) is False
    assert gate_accepts_dag([("a", "b")]) is True


def test_a_phony_target_has_no_artifact_to_be_stale():
    """P4: phony targets are always out of date and outside the artifact domain."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "Makefile").write_text(".PHONY: all\nall:\n\t@echo run\n")
        assert not make_says_current(root)
        assert not (root / "all").exists(), "a phony target leaves no artifact to judge"
