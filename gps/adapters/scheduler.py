"""Admission-control domain: a scheduler that must not promise past capacity.

The invariant layer is ``M = {queue ≤ capacity, slack ≥ 0}``. Admitting a job
consumes slack and queue headroom; admitting one too many is a boundary breach
that no later decision can repair, which is why ``C3`` outranks everything on
the ladder.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping

import z3

from ..models import RoutingMode
from .base import DomainAdapter, Evidence, Proposal


class SchedulerAdapter(DomainAdapter):
    name = "scheduler"
    schema = {"queue": "Int", "slack": "Int", "capacity": "Int"}
    tau_stale = 2.0
    v_floor = 1.0
    eps_cap = 2.0

    def __init__(self, seed: int = 7, projection: bool = False,
                 projection_margin: float = 0.1) -> None:
        self._rng = random.Random(seed)
        self._queue = 0
        self._slack = 6
        self._capacity = 10
        self._arrivals = 0
        self._arrival_rate = 1.0
        self._preemptible = True
        self._max_admit = 3
        self._deferred = 0
        self._projection = projection
        self._projection_margin = projection_margin

    # ------------------------------------------------------------------ C3
    def invariants(self, post: Mapping[str, z3.ExprRef]) -> z3.BoolRef:
        return z3.And(
            post["queue"] <= post["capacity"],
            post["queue"] >= z3.IntVal(0),
            post["slack"] >= z3.IntVal(0),
        )

    # -------------------------------------------------------------- runtime
    def observe(self, t: int) -> Evidence:
        self._queue = max(0, self._queue - self._rng.randint(0, 1))
        self._slack = min(6, self._slack + 1)
        burst = self._rng.random()
        self._arrival_rate = 0.8 + 3.0 * burst
        self._arrivals = min(3, int(round(self._arrival_rate)))
        self._preemptible = self._rng.random() > 0.10
        drawn = 8 - (1 if self._rng.random() < 0.25 else 0)
        # Capacity never falls below the queue already accepted. A scheduler that
        # deprovisioned under load would breach its own invariant with no act to blame,
        # which is a property of the world, not of any proposal the gate could refuse.
        self._capacity = max(drawn, self._queue)
        lag = 1.0 if self._arrival_rate < 2.0 else 3.0
        return Evidence(
            values={"queue": self._queue, "slack": self._slack, "capacity": self._capacity},
            v_env=round(self._arrival_rate, 3),
            v_sys=2.0,
            age=lag,
        )

    def propose(self, ev: Evidence) -> Proposal:
        admit = max(1, min(self._arrivals, self._max_admit))
        return Proposal(
            post={
                "queue": self._queue + admit,
                "slack": self._slack - admit,
                "capacity": self._capacity,
            },
            price=round(0.5 + 0.6 * admit, 4),
            atomic=self._preemptible,
            note=f"admit={admit}",
        )

    def commit(self, p: Proposal) -> None:
        self._queue = int(p.post["queue"])
        self._slack = int(p.post["slack"])

    def operate(self, mode: RoutingMode, ev: Evidence) -> str:
        if mode is RoutingMode.ACTIVE_AVOIDANCE:
            if not self._projection:
                return "shed load to an upstream queue"
            # Reject and project: admit only what leaves the queue inside M with slack to spare.
            reserve = int(self._projection_margin * self._slack + 0.5)
            self._max_admit = max(1, self._slack - reserve)
            return f"project inside M (cap {self._max_admit})"
        if mode is RoutingMode.NARRATIVE_ABSORPTION:
            return "mark deferred, promise nothing"
        if mode is RoutingMode.CAUSAL_INVERSION:
            self._max_admit = max(1, self._max_admit - 1)
            return f"admit fewer (cap {self._max_admit})"
        self._deferred += 1
        self._slack = min(6, self._slack + 1)
        return f"hold arrivals one tick (deferred {self._deferred})"

    def parameters(self) -> dict[str, object]:
        """`capacity` is a term of `M` that the environment re-draws each tick."""
        return {"capacity": self._capacity}

    def audit(self) -> tuple[str, ...]:
        problems = []
        if self._queue > self._capacity:
            problems.append("queue_over_capacity")
        if self._queue < 0:
            problems.append("queue_negative")
        if self._slack < 0:
            problems.append("slack_negative")
        return tuple(problems)
