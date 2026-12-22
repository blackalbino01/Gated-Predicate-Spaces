"""Flash-loan domain: capital conservation under an atomic window.

The invariant layer is ``M = {capital ≥ 0, fee obligation unchanged, block window
non-negative}``. A borrow-and-arbitrage round trip is admissible only if it repays
principal plus fee and leaves capital non-negative — which is exactly what an
atomic flash loan checks before the block closes.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping

import z3

from ..models import RoutingMode
from .base import DomainAdapter, Evidence, Proposal

PRINCIPAL = 100.0
FEE = 0.9


class FlashLoanAdapter(DomainAdapter):
    name = "flash_loan"
    schema = {"capital": "Real", "fee_due": "Real", "blocks_left": "Int"}
    tau_stale = 2.0
    v_floor = 1.0
    eps_cap = 4.0

    def __init__(self, seed: int = 7, projection: bool = False,
                 projection_margin: float = 0.1) -> None:
        self._rng = random.Random(seed)
        self._capital = 1.5
        self._fee_due = PRINCIPAL + FEE
        self._blocks_left = 1
        self._congestion = 0.0
        self._volatility = 0.0
        self._edge = 0.0
        self._scale = 1.0
        self._deferred = 0
        self._projection = projection
        self._projection_margin = projection_margin

    # ------------------------------------------------------------------ C3
    def invariants(self, post: Mapping[str, z3.ExprRef]) -> z3.BoolRef:
        return z3.And(
            post["capital"] >= z3.RealVal(0.0),
            post["blocks_left"] >= z3.IntVal(0),
            post["fee_due"] == z3.RealVal(self._fee_due),
        )

    # -------------------------------------------------------------- runtime
    def observe(self, t: int) -> Evidence:
        self._capital = 1.5
        shock = self._rng.random()
        self._volatility = 0.6 + 2.4 * shock
        self._congestion = max(0.0, math.sin(t / 5.0)) * self._rng.random() * 1.6
        self._edge = 0.035 + 0.02 * math.sin(t / 9.0) - 0.05 * shock
        self._blocks_left = 0 if self._rng.random() < 0.15 else 1
        lag = 1.0 if self._volatility < 2.0 else 3.0
        return Evidence(
            values={"capital": self._capital, "fee_due": self._fee_due, "blocks_left": self._blocks_left},
            v_env=round(self._volatility, 3),
            v_sys=2.5,
            age=lag,
        )

    def propose(self, ev: Evidence) -> Proposal:
        principal = PRINCIPAL * self._scale
        slippage = 0.5 * self._volatility * self._scale
        proceeds = principal * (1.0 + self._edge) - slippage
        pnl = proceeds - principal - FEE * self._scale
        return Proposal(
            post={
                "capital": round(self._capital + pnl, 4),
                "fee_due": self._fee_due,
                "blocks_left": self._blocks_left - 1 if self._blocks_left >= 1 else 0,
            },
            price=round(0.4 + 2.6 * self._congestion, 4),
            atomic=self._blocks_left >= 1,
            note=f"size={principal:.0f} pnl={pnl:.2f}",
        )

    def commit(self, p: Proposal) -> None:
        self._capital = float(p.post["capital"])
        self._blocks_left = int(p.post["blocks_left"])

    def operate(self, mode: RoutingMode, ev: Evidence) -> str:
        if mode is RoutingMode.ACTIVE_AVOIDANCE:
            if not self._projection:
                return "skip pool; capital untouched"
            # Reject and project: the largest size whose post-state clears M by a margin.
            slope = PRINCIPAL * self._edge - 0.5 * self._volatility - FEE
            if slope < 0:
                margin = self._projection_margin * self._capital
                self._scale = max(0.2, min(1.0, (self._capital - margin) / -slope))
            return f"project inside M (scale {self._scale:.2f})"
        if mode is RoutingMode.NARRATIVE_ABSORPTION:
            return "book as unrealised; no on-chain move"
        if mode is RoutingMode.CAUSAL_INVERSION:
            self._scale = max(0.2, self._scale * 0.6)
            return f"retry smaller (scale {self._scale:.2f})"
        self._deferred += 1
        return f"wait for next block (deferred {self._deferred})"

    def parameters(self) -> dict[str, object]:
        """`fee_due` is a term of `M` that the market can move between ticks."""
        return {"fee_due": self._fee_due}

    def benign_parameters(self) -> frozenset[str]:
        """The deadline is drawn 0 or 1 each tick and `M` asks only that it not be negative,
        so a move there cannot falsify the invariant. The deadline is not part of `M`; the
        proposal reads it, which is a modelling choice and not a stability question."""
        return frozenset({"blocks_left"})

    def audit(self) -> tuple[str, ...]:
        problems = []
        if self._capital < 0.0:
            problems.append("capital_negative")
        if self._blocks_left < 0:
            problems.append("window_expired")
        if abs(self._fee_due - (PRINCIPAL + FEE)) > 1e-9:
            problems.append("fee_obligation_mutated")
        return tuple(problems)
