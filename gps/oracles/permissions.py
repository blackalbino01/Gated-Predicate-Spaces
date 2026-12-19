"""The kernel's permission check as an authority oracle (C3).

`gps/analysis/errno_map.py` classifies EACCES, EPERM and EROFS as `C3`, reading authority as
an invariant: an act is admissible only if the state permits it. This compares that reading
with the kernel that produces those codes.
"""

from __future__ import annotations

import stat
from collections.abc import Mapping
from pathlib import Path

import z3

from gps.adapters.base import DomainAdapter, Evidence, Proposal, SchemaGate
from gps.models import RoutingMode


class PermissionAdapter(DomainAdapter):
    """The invariant is authority: the state must permit the act."""

    name = "permissions"
    schema = {"permitted": "Bool"}
    tau_stale = 1e9
    v_floor = 1.0
    eps_cap = 100.0

    def __init__(self, permitted: bool) -> None:
        self.permitted = permitted

    def invariants(self, post: Mapping[str, z3.ExprRef]) -> z3.BoolRef:
        return post["permitted"]

    def observe(self, t: int) -> Evidence:
        return Evidence(values={"permitted": self.permitted}, v_env=1.0, v_sys=2.0, age=0.0)

    def propose(self, ev: Evidence) -> Proposal:
        return Proposal(post={"permitted": self.permitted}, price=1.0, atomic=True)

    def commit(self, p: Proposal) -> None:
        return None

    def operate(self, mode: RoutingMode, ev: Evidence) -> str:
        return mode.value

    def audit(self) -> tuple[str, ...]:
        return ()


def gate_permits(mode: int, write: bool = True) -> bool:
    """What the gate's C3 says, reading the invariant off the mode."""
    bit = stat.S_IWUSR if write else stat.S_IRUSR
    adapter = PermissionAdapter(bool(mode & bit))
    result = SchemaGate(adapter).evaluate(adapter.observe(0), adapter.propose(None))
    return result.sat


def kernel_permits(path: Path, write: bool = True) -> bool:
    """What the kernel says, by attempting the operation."""
    try:
        if write:
            with open(path, "a", encoding="utf-8"):
                pass
        else:
            with open(path, "rb"):
                pass
        return True
    except PermissionError:
        return False
