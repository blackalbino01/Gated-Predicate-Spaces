"""TCP congestion control as a domain: the only one with a real rate.

Every other adapter in this package has `C2` vacuously true, because nothing in them
moves fast enough for the system's own rate to matter. A bottleneck queue does have a
rate, and that makes this the one domain where `C2` can be wrong.

This is a model of RFC 5681's window dynamics, not the kernel. The honest claim is
therefore narrower: the rate condition in the gate corresponds to the queue-stability
condition in the protocol, and the lead time it buys is computable.

    service  = min(cwnd, capacity)          the rate the path can absorb   (v_sys)
    arrivals                                the rate being offered          (v_env)
    queue'   = queue + admitted - service   the bottleneck buffer
    M        = 0 ≤ queue ≤ buffer ∧ 0 ≤ inflight ≤ cwnd

The capacity–obligation law is literal here: `inflight ≤ cwnd` is an obligation
against a capacity, and it is the same law as `ε ≤ ε_max` one level up.
"""

from __future__ import annotations

import random
from collections.abc import Mapping

import z3

from ..models import RoutingMode
from .base import DomainAdapter, Evidence, Proposal

CAPACITY = 5
BUFFER = 12
CWND = 30


class TcpCongestionAdapter(DomainAdapter):
    name = "tcp_congestion"
    schema = {"queue": "Int", "inflight": "Int", "cwnd": "Int"}
    tau_stale = 2.0
    v_floor = 1.0
    eps_cap = 8.0

    def __init__(self, seed: int = 7, respond: bool = True, overload_until: int | None = 55,
                 projection: bool = False, projection_margin: float = 0.1) -> None:
        self._rng = random.Random(seed)
        self._respond = respond
        self._overload_until = overload_until
        self._queue = 0
        self._inflight = 0
        self._cwnd = CWND
        self._arrivals = 2
        self._service = CAPACITY
        self._throttled = False
        self._headroom = 0
        self._projection = projection
        self._projection_margin = projection_margin
        self._last_admit = 0
        self.dropped = 0
        self.admitted = 0

    # ------------------------------------------------------------------ C3
    def invariants(self, post: Mapping[str, z3.ExprRef]) -> z3.BoolRef:
        return z3.And(
            post["queue"] >= z3.IntVal(0),
            post["queue"] <= z3.IntVal(BUFFER),
            post["inflight"] >= z3.IntVal(0),
            post["inflight"] <= post["cwnd"],
        )

    # -------------------------------------------------------------- runtime
    def observe(self, t: int) -> Evidence:
        if t < 20:
            self._arrivals = 2
        elif t < 40:
            self._arrivals = 4
        elif self._overload_until is not None and t >= self._overload_until:
            self._arrivals = 4
        else:
            self._arrivals = 6
        self._service = min(self._cwnd, CAPACITY)
        return Evidence(
            values={"queue": self._queue, "inflight": self._inflight, "cwnd": self._cwnd},
            v_env=float(self._arrivals),
            v_sys=float(self._service),
            age=0.0,
        )

    def propose(self, ev: Evidence) -> Proposal:
        admit = self._arrivals
        if self._throttled:
            admit = min(admit, max(0, self._service - self._headroom))
        self._last_admit = admit
        queue = max(0, self._queue + admit - self._service)
        inflight = max(0, self._inflight + admit - self._service)
        return Proposal(
            post={"queue": queue, "inflight": inflight, "cwnd": self._cwnd},
            price=1.0,
            atomic=True,
            note=f"admit={admit}",
        )

    def commit(self, p: Proposal) -> None:
        self.admitted += self._last_admit
        self._queue = int(p.post["queue"])
        self._inflight = int(p.post["inflight"])
        self._throttled = False
        self._headroom = 0

    def force_commit(self, p: Proposal) -> None:
        """Ungated path: apply the proposal and count whatever overflows the buffer."""
        queue = int(p.post["queue"])
        if queue > BUFFER:
            self.dropped += queue - BUFFER
            queue = BUFFER
        self.admitted += self._last_admit
        self._queue = queue
        self._inflight = min(int(p.post["inflight"]), self._cwnd)

    def operate(self, mode: RoutingMode, ev: Evidence) -> str:
        if self._respond:
            # Admit at most what the path can absorb: the rate deficit is absorbed
            # by deferral rather than pushed into the buffer.
            self._throttled = True
            if mode is RoutingMode.ACTIVE_AVOIDANCE and self._projection:
                self._headroom = int(self._projection_margin * self._service + 0.5)
            return f"{mode.value}: admit ≤ service"
        return f"{mode.value}: no response"

    def audit(self) -> tuple[str, ...]:
        problems = []
        if not 0 <= self._queue <= BUFFER:
            problems.append("buffer_overflow")
        if not 0 <= self._inflight <= self._cwnd:
            problems.append("window_violation")
        return tuple(problems)
