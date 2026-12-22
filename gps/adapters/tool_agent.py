"""Tool-calling agent domain: a call is admitted only if it conforms and fits.

The invariant layer is ``M = {tokens ≥ 0, retries ≤ 3, call conforms to schema}``.
The state mixes sorts on purpose — an ``Int`` budget, an ``Int`` retry counter and
a ``Bool`` conformance flag — to show that ``C3`` is a predicate over whatever the
domain declares, not over a vector of reals.
"""

from __future__ import annotations

import random
from collections.abc import Mapping

import z3

from ..models import RoutingMode
from .base import DomainAdapter, Evidence, Proposal

MAX_RETRIES = 3


class ToolAgentAdapter(DomainAdapter):
    name = "tool_agent"
    schema = {"tokens": "Int", "retries": "Int", "conforms": "Bool"}
    tau_stale = 2.0
    v_floor = 1.0
    eps_cap = 400.0

    def __init__(self, seed: int = 7, projection: bool = False,
                 projection_margin: float = 0.1) -> None:
        self._rng = random.Random(seed)
        self._tokens = 4000
        self._retries = 0
        self._conforms = True
        self._schema_drift = False
        self._latency = 1.0
        self._dry_run = True
        self._scale = 1.0
        self._deferred = 0
        self._projection = projection
        self._projection_margin = projection_margin

    # ------------------------------------------------------------------ C3
    def invariants(self, post: Mapping[str, z3.ExprRef]) -> z3.BoolRef:
        return z3.And(
            post["tokens"] >= z3.IntVal(0),
            post["retries"] <= z3.IntVal(MAX_RETRIES),
            post["conforms"],
        )

    # -------------------------------------------------------------- runtime
    def observe(self, t: int) -> Evidence:
        self._tokens = min(8000, self._tokens + 420)
        self._schema_drift = self._rng.random() < 0.15
        self._conforms = not self._schema_drift
        self._dry_run = self._rng.random() > 0.08
        self._latency = 0.7 + 2.6 * self._rng.random()
        lag = 1.0 if self._latency < 2.0 else 3.0
        return Evidence(
            values={"tokens": self._tokens, "retries": self._retries, "conforms": self._conforms},
            v_env=round(self._latency, 3),
            v_sys=2.0,
            age=lag,
        )

    def propose(self, ev: Evidence) -> Proposal:
        estimate = int((300 + 200 * self._rng.random()) * self._scale)
        penalty = 0 if self._conforms else 1
        return Proposal(
            post={
                "tokens": self._tokens - estimate,
                "retries": self._retries + penalty,
                "conforms": self._conforms,
            },
            price=float(estimate),
            atomic=self._dry_run,
            note=f"est={estimate}",
        )

    def parameters(self) -> dict[str, object]:
        """The schema flag is a frame parameter, not state the agent sets.

        ``observe`` re-draws conformance on every tick and the invariant reads it, so a drift
        can falsify ``M`` with no act involved. That is a frame move and the loop must count it;
        left undeclared, the stability half of the soundness hypothesis was checked vacuously
        for this domain.

        The token budget is deliberately absent. Replenishment only raises it and the invariant
        asks only that it not be negative, so no move there can cause a breach, and declaring it
        would report a move on nearly every tick without changing what the count is for.
        """
        return {"conforms": self._conforms}

    def benign_parameters(self) -> frozenset[str]:
        """The token budget: replenishment raises it, and the invariant asks only that it not
        be negative, so a move there cannot cause a breach."""
        return frozenset({"tokens"})

    def commit(self, p: Proposal) -> None:
        self._tokens = int(p.post["tokens"])
        self._retries = max(0, int(p.post["retries"]) - 1)

    def operate(self, mode: RoutingMode, ev: Evidence) -> str:
        if mode is RoutingMode.ACTIVE_AVOIDANCE:
            if not self._projection:
                return "do not call the tool; report the refusal"
            # Reject and project: the largest scale whose expected call clears the budget.
            budget = self._tokens * (1.0 - self._projection_margin)
            self._scale = max(0.25, min(1.0, budget / 400))
            return f"project inside M (scale {self._scale:.2f})"
        if mode is RoutingMode.NARRATIVE_ABSORPTION:
            return "answer from context, note the gap"
        if mode is RoutingMode.CAUSAL_INVERSION:
            self._scale = max(0.25, self._scale * 0.6)
            return f"retry with a smaller call (scale {self._scale:.2f})"
        self._deferred += 1
        self._retries = min(MAX_RETRIES, self._retries + 1)
        return f"wait for the schema to settle (deferred {self._deferred})"

    def audit(self) -> tuple[str, ...]:
        problems = []
        if self._tokens < 0:
            problems.append("token_budget_exceeded")
        if self._retries > MAX_RETRIES:
            problems.append("retry_cap_exceeded")
        return tuple(problems)
