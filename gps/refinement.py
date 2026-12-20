"""Decide whether a schema change widens admission (Proposition 4).

Refining a state space is the one operation that changes the frame without changing the
world, so it is where a model upgrade turns into a safety regression. A finer frame that
drops a constraint the coarse one carried admits states the coarse frame refused, and none
of the five conditions notices, because each is evaluated against the new region.

Lemma R names three cases. Write ``M'`` for the fine region and ``lift(M)`` for the coarse
region read in the fine space:

  (i)   ``M' == lift(M)``      a lossless refinement is free
  (ii)  ``M' ⊊ lift(M)``       conservative: what the fine frame admits, the coarse one does
  (iii) ``M' ⊋ lift(M)``       permissive: the fine frame admits what the coarse one refused

``compare_regions`` decides which holds, and returns a model witnessing each direction it
finds, so the caller can see the state that moved rather than a verdict about it.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Mapping

import z3


class Relation(str, Enum):
    """Which of Lemma R's cases holds between two regions."""

    EXACT = "exact"
    CONSERVATIVE = "conservative"
    PERMISSIVE = "permissive"
    INCOMPARABLE = "incomparable"
    UNDECIDED = "undecided"


@dataclass(frozen=True, eq=False)
class Refinement:
    """A verdict, with a witness for every direction in which the regions differ.

    ``widening`` is a state the fine region admits and the coarse image refuses: the
    unsafe direction, and the one to show when refusing a migration. ``narrowing`` is the
    safe direction. Both are ``None`` when that direction is empty.
    """

    relation: Relation
    widening: z3.ModelRef | None = None
    narrowing: z3.ModelRef | None = None

    @property
    def safe(self) -> bool:
        """True only when no state was added. An undecided comparison is not safe."""
        return self.relation in (Relation.EXACT, Relation.CONSERVATIVE)


def _lift(coarse: z3.BoolRef, lift: Mapping[z3.ExprRef, z3.ExprRef]) -> z3.BoolRef:
    if not lift:
        return coarse
    return z3.substitute(coarse, *lift.items())


def _witness(positive: z3.BoolRef, negative: z3.BoolRef, timeout_ms: int) -> z3.ModelRef | None:
    """A model of ``positive ∧ ¬negative``, or None when there is none."""
    solver = z3.Solver()
    if timeout_ms:
        solver.set("timeout", timeout_ms)
    solver.add(positive, z3.Not(negative))
    if solver.check() != z3.sat:
        return None
    return solver.model()


def compare_regions(
    coarse: z3.BoolRef,
    fine: z3.BoolRef,
    lift: Mapping[z3.ExprRef, z3.ExprRef] | None = None,
    *,
    timeout_ms: int = 0,
) -> Refinement:
    """Compare a refined region with the coarse region it is meant to replace.

    ``lift`` maps each coarse variable to its reading in the fine space, for example
    ``{capital: cash + collateral}``. A coarse variable absent from the map keeps its name
    in the fine space, which is what a refinement that adds variables without re-reading
    the old ones needs.
    """
    lifted = _lift(coarse, lift or {})

    if z3.is_true(z3.simplify(fine == lifted)):
        return Refinement(Relation.EXACT)

    widening = _witness(fine, lifted, timeout_ms)
    narrowing = _witness(lifted, fine, timeout_ms)

    if widening is not None and narrowing is not None:
        relation = Relation.INCOMPARABLE
    elif widening is not None:
        relation = Relation.PERMISSIVE
    elif narrowing is not None:
        relation = Relation.CONSERVATIVE
    else:
        relation = Relation.EXACT
    return Refinement(relation, widening=widening, narrowing=narrowing)
