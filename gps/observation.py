"""Checking an observation deductively.

An *observation* is a row of facts supplied from outside: a measurement, a state, a
record. An *invariant* is a predicate over those facts. Checking one against the other
asks whether a state consistent with the observation can violate the invariant, which is
satisfiability, and therefore deductive.

Nothing here infers an invariant from data. That step is induction and it belongs to
whoever writes the invariant. The checker only refuses to let a row and a constraint be
true at the same time when they cannot be.

Time is supplied (`Observation.at`), never read.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

import z3

Value = int | bool
Invariant = Callable[[Mapping[str, z3.ExprRef]], z3.BoolRef]


@dataclass(frozen=True)
class Observation:
    """One row of observed facts. `at` is a supplied coordinate, not a clock reading."""

    at: int
    values: Mapping[str, Value]


@dataclass(frozen=True)
class Verdict:
    at: int
    admissible: bool
    failed: tuple[str, ...]
    witness: Mapping[str, Value] | None = None


def _z3_var(name: str, value: Value) -> z3.ExprRef:
    if isinstance(value, bool):
        return z3.Bool(name)
    return z3.Int(name)


def _pin(solver: z3.Solver, obs: Observation) -> dict[str, z3.ExprRef]:
    """Pin each variable to what was observed, so any model must agree with the row."""
    vars_: dict[str, z3.ExprRef] = {}
    for name, value in obs.values.items():
        var = _z3_var(name, value)
        vars_[name] = var
        solver.add(var == value)
    return vars_


def check(
    observations: Iterable[Observation],
    invariants: Mapping[str, Invariant],
) -> list[Verdict]:
    """Return one verdict per observation, naming every invariant the row violates."""
    verdicts: list[Verdict] = []
    for obs in observations:
        failed: list[str] = []
        witness: dict[str, Value] | None = None

        for label, invariant in invariants.items():
            solver = z3.Solver()
            vars_ = _pin(solver, obs)
            solver.add(z3.Not(invariant(vars_)))
            if solver.check() == z3.sat:
                failed.append(label)
                if witness is None:
                    model = solver.model()
                    witness = {
                        name: (z3.is_true(model[var]) if isinstance(obs.values[name], bool)
                               else model[var].as_long())
                        for name, var in vars_.items()
                        if model[var] is not None
                    }

        verdicts.append(
            Verdict(at=obs.at, admissible=not failed, failed=tuple(failed), witness=witness)
        )
    return verdicts
