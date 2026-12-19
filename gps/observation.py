"""Checking an observation deductively.

An *observation* is a row of facts supplied from outside: a measurement, a state, a record.
Some fields may be unobserved. An *invariant* is a predicate over those facts. Checking one
against the other asks whether a state consistent with the observation can violate the
invariant, which is satisfiability, and therefore deductive.

Three answers, not two, because an incomplete observation often decides nothing:

    HOLDS         no completion of the row violates the invariant
    VIOLATED      no completion of the row satisfies the invariant
    UNDETERMINED  some completion does each; the observation does not decide it

Nothing here infers an invariant from data. That step is induction and it belongs to
whoever writes the invariant. The checker only refuses to let a row and a constraint be
true at the same time when they cannot be.

Time is supplied (`Observation.at`), never read.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import Enum

import z3

Value = int | bool
Kind = str  # "Int" or "Bool"
Invariant = Callable[[Mapping[str, z3.ExprRef]], z3.BoolRef]


class Outcome(str, Enum):
    HOLDS = "holds"
    VIOLATED = "violated"
    UNDETERMINED = "undetermined"


@dataclass(frozen=True)
class Observation:
    """One row of observed facts.

    A value of `None` means *not observed*: the field is left free, and the checker reports
    what follows from the rest of the row rather than assuming anything about it.
    """

    at: int
    values: Mapping[str, Value | None]


@dataclass(frozen=True)
class Verdict:
    at: int
    outcome: Outcome
    detail: Mapping[str, Outcome]
    violating: Mapping[str, Value] | None = None
    satisfying: Mapping[str, Value] | None = None


def _variables(schema: Mapping[str, Kind]) -> dict[str, z3.ExprRef]:
    vars_: dict[str, z3.ExprRef] = {}
    for name, kind in schema.items():
        if kind == "Bool":
            vars_[name] = z3.Bool(name)
        elif kind == "Int":
            vars_[name] = z3.Int(name)
        else:
            raise ValueError(f"{name!r}: kind must be 'Int' or 'Bool', got {kind!r}")
    return vars_


def _constraints(
    vars_: Mapping[str, z3.ExprRef], values: Mapping[str, Value | None]
) -> list[z3.BoolRef]:
    unknown = set(values) - set(vars_)
    if unknown:
        raise KeyError(f"observed field(s) not in schema: {sorted(unknown)}")
    return [vars_[name] == value for name, value in values.items() if value is not None]


def _read(model: z3.ModelRef, vars_: Mapping[str, z3.ExprRef]) -> dict[str, Value]:
    out: dict[str, Value] = {}
    for name, var in vars_.items():
        value = model.eval(var, model_completion=True)
        out[name] = z3.is_true(value) if z3.is_bool(value) else value.as_long()
    return out


def _solve(
    constraints: list[z3.BoolRef], goal: z3.BoolRef, vars_: Mapping[str, z3.ExprRef]
) -> tuple[bool, dict[str, Value] | None]:
    """Is `goal` reachable given the constraints? If so, one assignment that reaches it."""
    solver = z3.Solver()
    solver.add(*constraints)
    solver.add(goal)
    if solver.check() != z3.sat:
        return False, None
    return True, _read(solver.model(), vars_)


def check(
    observations: Iterable[Observation],
    invariants: Mapping[str, Invariant],
    schema: Mapping[str, Kind],
) -> list[Verdict]:
    """Return one verdict per observation, with a per-invariant outcome."""
    verdicts: list[Verdict] = []

    for obs in observations:
        vars_ = _variables(schema)
        constraints = _constraints(vars_, obs.values)

        detail: dict[str, Outcome] = {}
        violating: dict[str, Value] | None = None
        satisfying: dict[str, Value] | None = None

        for label, invariant in invariants.items():
            expr = invariant(vars_)
            can_violate, v_model = _solve(constraints, z3.Not(expr), vars_)
            can_hold, s_model = _solve(constraints, expr, vars_)

            if not can_violate:
                detail[label] = Outcome.HOLDS
            elif not can_hold:
                detail[label] = Outcome.VIOLATED
            else:
                detail[label] = Outcome.UNDETERMINED

            violating = violating or v_model
            satisfying = satisfying or s_model

        outcomes = set(detail.values())
        if Outcome.VIOLATED in outcomes:
            overall = Outcome.VIOLATED
        elif Outcome.UNDETERMINED in outcomes:
            overall = Outcome.UNDETERMINED
        else:
            overall = Outcome.HOLDS

        verdicts.append(
            Verdict(
                at=obs.at,
                outcome=overall,
                detail=detail,
                violating=violating if overall is not Outcome.HOLDS else None,
                satisfying=satisfying,
            )
        )
    return verdicts
