"""z3's resource limit as a C4 oracle.

C4 is the condition the errno enumeration found almost nowhere: 1 of 133 constants. z3
exposes a resource limit and reports what the probe actually consumed, so epsilon stops
being an abstraction — for a fixed instance it is a countable number of units.
"""

from __future__ import annotations

from collections.abc import Mapping

import z3

from gps.adapters.base import DomainAdapter, Evidence, Proposal, SchemaGate
from gps.models import RoutingMode


def pigeonhole(n: int) -> list[z3.BoolRef]:
    """n+1 pigeons, n holes: UNSAT, and exponentially expensive in n."""
    x = [[z3.Bool(f"x_{i}_{j}") for j in range(n)] for i in range(n + 1)]
    constraints: list[z3.BoolRef] = [z3.Or(row) for row in x]
    constraints += [
        z3.Not(z3.And(x[i][j], x[k][j]))
        for j in range(n)
        for i in range(n + 1)
        for k in range(i + 1, n + 1)
    ]
    return constraints


def easy(n: int) -> list[z3.BoolRef]:
    """n variables in a chain of implications: SAT, and cheap in n."""
    v = [z3.Bool(f"e{i}") for i in range(n)]
    return [z3.Implies(v[i], v[i + 1]) for i in range(n - 1)]


_previous_count: int | None = None


def probe(constraints: list[z3.BoolRef], rlimit: int) -> tuple[str, int]:
    """Run the solver under a budget. Returns (verdict, cumulative units consumed).

    z3's "rlimit count" is cumulative across every solve in the process, so this value
    overstates any single probe by the sum of all earlier ones. Use `measure` for the
    cost of one probe.
    """
    solver = z3.Solver()
    solver.set("rlimit", rlimit)
    solver.add(constraints)
    verdict = str(solver.check())
    stats = solver.statistics()
    # z3's Statistics is not a dict: `"rlimit count" in stats` is False even when the
    # key is present, so the membership test has to go through keys().
    cumulative = (
        int(stats.get_key_value("rlimit count"))  # noqa: SIM118
        if "rlimit count" in stats.keys()
        else 0
    )
    return verdict, cumulative


def measure(constraints: list[z3.BoolRef], rlimit: int) -> tuple[str, int]:
    """Run one probe and return (verdict, units that probe alone spent)."""
    global _previous_count
    if _previous_count is None:
        # Anything may have run before us, including the gate's own solvers, so the
        # baseline has to come from the live counter rather than from zero.
        _previous_count = probe([], 1)[1]
    verdict, cumulative = probe(constraints, rlimit)
    spent = cumulative - _previous_count
    _previous_count = cumulative
    return verdict, spent


class BudgetAdapter(DomainAdapter):
    """The invariant is that the probe established something; the budget bounds its cost."""

    name = "z3_budget"
    schema = {"decided": "Bool"}
    tau_stale = 1e9
    v_floor = 1.0
    eps_cap = 50_000.0

    def __init__(self, decided: bool) -> None:
        self.decided = decided

    def invariants(self, post: Mapping[str, z3.ExprRef]) -> z3.BoolRef:
        return post["decided"]

    def observe(self, t: int) -> Evidence:
        return Evidence(values={"decided": self.decided}, v_env=1.0, v_sys=2.0, age=0.0)

    def propose(self, ev: Evidence) -> Proposal:
        return Proposal(post={"decided": self.decided}, price=1.0, atomic=True)

    def commit(self, p: Proposal) -> None:
        return None

    def operate(self, mode: RoutingMode, ev: Evidence) -> str:
        return mode.value

    def audit(self) -> tuple[str, ...]:
        return ()


def gate_on(verdict: str, cost: int, eps_cap: float | None = None) -> tuple[bool, tuple[str, ...]]:
    """Run the gate over a probe result. Returns (admissible, failed conditions)."""
    adapter = BudgetAdapter(verdict != "unknown")
    if eps_cap is not None:
        adapter.eps_cap = eps_cap
    proposal = Proposal(post={"decided": verdict != "unknown"}, price=float(cost), atomic=True)
    result = SchemaGate(adapter).evaluate(adapter.observe(0), proposal)
    return result.sat, result.failed
