"""GNU make as a freshness oracle (C1).

make rebuilds a target when the target is missing or older than a prerequisite: `C1` with
tau = 0. This puts make and the gate in front of the same mtime pair and compares them.

Mtimes are set from a fixed epoch, so nothing here depends on when the test runs.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping
from pathlib import Path

import z3

from gps.adapters.base import DomainAdapter, Evidence, Proposal, SchemaGate
from gps.models import RoutingMode

EPOCH = 1_700_000_000


class MakeAdapter(DomainAdapter):
    """One artifact, one input. The invariant: the artifact is not older than the input."""

    name = "make"
    schema = {"target_mtime": "Int", "source_mtime": "Int"}
    tau_stale = 0.0
    v_floor = 1.0
    eps_cap = 100.0

    def __init__(self, target_mtime: int, source_mtime: int) -> None:
        self.target_mtime = target_mtime
        self.source_mtime = source_mtime

    def invariants(self, post: Mapping[str, z3.ExprRef]) -> z3.BoolRef:
        return post["target_mtime"] >= post["source_mtime"]

    def observe(self, t: int) -> Evidence:
        return Evidence(
            values={"target_mtime": self.target_mtime, "source_mtime": self.source_mtime},
            v_env=1.0,
            v_sys=2.0,
            age=float(self.source_mtime - self.target_mtime),
        )

    def propose(self, ev: Evidence) -> Proposal:
        """The act under test: keep the artifact as it is."""
        return Proposal(
            post={"target_mtime": self.target_mtime, "source_mtime": self.source_mtime},
            price=1.0,
            atomic=True,
        )

    def commit(self, p: Proposal) -> None:
        return None

    def operate(self, mode: RoutingMode, ev: Evidence) -> str:
        return mode.value

    def audit(self) -> tuple[str, ...]:
        return ()


def gate_says_current(target_offset: int, source_offset: int) -> bool:
    """True when the gate admits keeping the artifact."""
    adapter = MakeAdapter(EPOCH + target_offset, EPOCH + source_offset)
    result = SchemaGate(adapter).evaluate(adapter.observe(0), adapter.propose(None))
    return result.sat


def build_project(root: Path) -> None:
    (root / "Makefile").write_text("out.txt: in.txt\n\tcp in.txt out.txt\n")
    (root / "in.txt").write_text("payload\n")
    (root / "out.txt").write_text("payload\n")


def set_mtime(path: Path, offset: int) -> None:
    os.utime(path, (EPOCH + offset, EPOCH + offset))


def make_says_current(root: Path) -> bool:
    """`make -q` exits 0 when everything is up to date, 1 when something is stale."""
    run = subprocess.run(["make", "-q"], cwd=root, capture_output=True, text=True, check=False)
    return run.returncode == 0


def make_would_rebuild(root: Path, target: str = "out.txt") -> bool:
    """`make -n` prints a recipe when it would rebuild, and "up to date" when it would not."""
    run = subprocess.run(
        ["make", "-n", target], cwd=root, capture_output=True, text=True, check=False
    )
    return "up to date" not in run.stdout


def gate_accepts_dag(edges: list[tuple[str, str]]) -> bool:
    """C3 over a dependency graph: a cycle has no rank assignment, so it is UNSAT."""
    solver = z3.Solver()
    rank: dict[str, z3.ArithRef] = {}
    for a, b in edges:
        rank.setdefault(a, z3.Int(f"r_{a}"))
        rank.setdefault(b, z3.Int(f"r_{b}"))
        solver.add(rank[b] > rank[a])
    return solver.check() == z3.sat
