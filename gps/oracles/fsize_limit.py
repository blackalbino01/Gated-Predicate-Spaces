"""The kernel's own capacity limit, as an oracle for `obligation ≤ capacity`.

`RLIMIT_FSIZE` is a hard bound the kernel enforces on a file: write one byte past it
and the process gets `SIGXFSZ`. That is the capacity–obligation law with nothing added
— not a model of it, the actual check, in the actual kernel.

The gate's prediction is trivial (`bytes ≤ limit`); what makes the test worth running
is that the *kernel* decides, and the two are compared exhaustively around the
boundary where an off-by-one would show up.
"""

from __future__ import annotations

import resource
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path

import z3

from ..adapters.base import DomainAdapter, Evidence, Proposal
from ..models import RoutingMode

_WRITE = """
import sys
n = int(sys.argv[2])
with open(sys.argv[1], "wb") as f:
    f.write(b"x" * n)
"""


def kernel_accepts(n_bytes: int, limit: int) -> bool:
    """Ask the kernel, in a subprocess so a SIGXFSZ cannot take the test runner down."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "payload"

        def _limit() -> None:
            resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))

        result = subprocess.run(
            [sys.executable, "-c", _WRITE, str(path), str(n_bytes)],
            capture_output=True,
            preexec_fn=_limit,
            check=False,
        )
        return result.returncode == 0


class FsizeAdapter(DomainAdapter):
    """One proposal: write `bytes` under a `limit`. C3 is the capacity law."""

    name = "fsize_limit"
    schema = {"bytes": "Int", "limit": "Int"}
    tau_stale = 2.0
    v_floor = 1.0
    eps_cap = 10**9  # C4 vacuous: the probe is a single write

    def __init__(self, n_bytes: int, limit: int) -> None:
        self._n = n_bytes
        self._limit = limit

    def invariants(self, post: Mapping[str, z3.ExprRef]) -> z3.BoolRef:
        return z3.And(post["bytes"] >= z3.IntVal(0), post["bytes"] <= post["limit"])

    def observe(self, t: int) -> Evidence:
        return Evidence(values={"bytes": 0, "limit": self._limit}, v_env=1.0, v_sys=2.0, age=0.0)

    def propose(self, ev: Evidence) -> Proposal:
        return Proposal(post={"bytes": self._n, "limit": self._limit}, price=1.0, atomic=True)

    def commit(self, p: Proposal) -> None:
        return None

    def operate(self, mode: RoutingMode, ev: Evidence) -> str:
        return mode.value

    def audit(self) -> tuple[str, ...]:
        return ()
