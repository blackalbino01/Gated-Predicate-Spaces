"""Refinement: what happens to admissibility when the frame is cut finer.

The schema claims to quantify over models. That claim is only worth something if it
says what happens when you change the model, so this file tests the one operation
that changes a model without changing the world: refining the state space.

Lemma R. Let F = (S, π, M, ε, ε_max) and F′ = (S′, π′, M′, ε, ε_max), with π = ρ∘π′.

  (i)   M′ = ρ⁻¹(M)  →  p′ admissible in F′  ⟺  ρ(p′) admissible in F
  (ii)  M′ ⊊ ρ⁻¹(M)  →  admissible in F′  ⟹  admissible in F        (conservative)
  (iii) M′ ⊋ ρ⁻¹(M)  →  admissible in F′  ⇏  admissible in F        (permissive, unsafe)

(i) says a lossless refinement is free. (iii) is the warning: refining a model can
*silently widen* what it permits, because the finer frame no longer carries the
constraint the coarse one did. That is not a hypothetical — it is the standard way a
model upgrade turns into a safety regression.
"""

from __future__ import annotations

import itertools

import pytest
import z3

from gps.adapters import FlashLoanAdapter, SchemaGate
from gps.adapters.base import Proposal

FEE = 100.9


# --------------------------------------------------------------- the two frames
def _base_invariant() -> tuple[z3.BoolRef, z3.ExprRef]:
    capital, fee, blocks = z3.Real("capital"), z3.Real("fee_due"), z3.Int("blocks_left")
    m = z3.And(capital >= 0, blocks >= 0, fee == z3.RealVal(FEE))
    return m, capital


def _lift(m: z3.BoolRef, capital: z3.ExprRef) -> tuple[z3.BoolRef, z3.ExprRef, z3.ExprRef]:
    """The same constraint, written over a finer state space: capital = cash + collateral."""
    cash, collateral = z3.Real("cash"), z3.Real("collateral")
    return z3.substitute(m, (capital, cash + collateral)), cash, collateral


def _holds(expr: z3.BoolRef, **binds: float | int) -> bool:
    pairs = [
        (z3.Real(name), z3.RealVal(value)) if isinstance(value, float) else (z3.Int(name), z3.IntVal(value))
        for name, value in binds.items()
    ]
    return z3.is_true(z3.simplify(z3.substitute(expr, *pairs)))


GRID = [
    dict(cash=float(c), collateral=float(d), fee_due=FEE, blocks_left=b)
    for c, d, b in itertools.product((-5.0, 0.0, 3.0), (-5.0, 0.0, 10.0), (0, 1))
]


# ------------------------------------------------------------ (i) lossless lift
def test_lossless_refinement_preserves_admissibility():
    """M′ = ρ⁻¹(M): the finer frame admits exactly the images of what the coarse one admits."""
    m, capital = _base_invariant()
    m_refined, _, _ = _lift(m, capital)

    for state in GRID:
        coarse = _holds(m, capital=state["cash"] + state["collateral"], fee_due=state["fee_due"], blocks_left=state["blocks_left"])
        refined = _holds(m_refined, **state)
        assert refined == coarse, state


# ------------------------------------------------- (ii) stricter is conservative
def test_stricter_refinement_only_removes():
    """M′ ⊊ ρ⁻¹(M): anything the finer frame admits, the coarse frame also admits."""
    m, capital = _base_invariant()
    m_refined, cash, _ = _lift(m, capital)
    m_strict = z3.And(m_refined, cash >= 0)

    for state in GRID:
        if _holds(m_strict, **state):
            assert _holds(m, capital=state["cash"] + state["collateral"],
                          fee_due=state["fee_due"], blocks_left=state["blocks_left"])


def test_stricter_refinement_is_not_an_equivalence():
    """And the converse fails: a state the coarse frame admits, the strict one refuses."""
    m, capital = _base_invariant()
    m_refined, cash, _ = _lift(m, capital)
    m_strict = z3.And(m_refined, cash >= 0)

    witness = dict(cash=-5.0, collateral=10.0, fee_due=FEE, blocks_left=1)
    assert _holds(m, capital=5.0, fee_due=FEE, blocks_left=1)
    assert not _holds(m_strict, **witness)


# ------------------------------------------------ (iii) permissive is a hazard
class _PermissiveFlashLoan(FlashLoanAdapter):
    """A refinement that dropped the constraint it was supposed to preserve."""

    def invariants(self, post):
        return z3.And(
            post["capital"] >= z3.RealVal(-10.0),
            post["blocks_left"] >= z3.IntVal(0),
            post["fee_due"] == z3.RealVal(self._fee_due),
        )


def test_permissive_refinement_widens_what_the_gate_admits():
    """In the real gate, not just in Z3: the loose frame admits a losing round trip."""
    strict = FlashLoanAdapter(seed=11)
    loose = _PermissiveFlashLoan(seed=11)

    ev = strict.observe(0)
    proposal = Proposal(
        post={"capital": -3.0, "fee_due": strict._fee_due, "blocks_left": 0},
        price=0.5,
        atomic=True,
    )

    assert "C3" in SchemaGate(strict).evaluate(ev, proposal).failed
    assert "C3" not in SchemaGate(loose).evaluate(ev, proposal).failed


def test_refinement_never_changes_the_other_four():
    """C1, C2, C4 and C5 are properties of evidence and probe, not of the state space."""
    strict = FlashLoanAdapter(seed=11)
    loose = _PermissiveFlashLoan(seed=11)
    ev = strict.observe(0)
    proposal = Proposal(
        post={"capital": -3.0, "fee_due": strict._fee_due, "blocks_left": 0},
        price=0.5,
        atomic=True,
    )

    a = SchemaGate(strict).evaluate(ev, proposal)
    b = SchemaGate(loose).evaluate(ev, proposal)
    assert {k: v for k, v in a.conditions.items() if k != "C3"} == {
        k: v for k, v in b.conditions.items() if k != "C3"
    }
