"""The refinement decision as a call, not a table checked by hand.

``tests/test_refinement.py`` walks a grid and asserts Lemma R case by case. These tests
exercise the decision procedure that replaces the grid: given two regions it returns the
case, and a model witnessing each direction in which they differ.
"""

from __future__ import annotations

import z3

from gps.adapters import FlashLoanAdapter, SchemaGate
from gps.adapters.base import Proposal
from gps.refinement import Relation, Refinement, compare_regions

FEE = 100.9


def _coarse() -> tuple[z3.BoolRef, z3.ExprRef]:
    capital = z3.Real("capital")
    return z3.And(capital >= 0), capital


def test_a_lossless_lift_is_exact_and_safe():
    coarse, capital = _coarse()
    cash, collateral = z3.Real("cash"), z3.Real("collateral")
    fine = z3.substitute(coarse, (capital, cash + collateral))

    result = compare_regions(coarse, fine, {capital: cash + collateral})
    assert result.relation is Relation.EXACT
    assert result.safe
    assert result.widening is None and result.narrowing is None


def test_a_stricter_region_is_conservative():
    coarse, capital = _coarse()
    cash, collateral = z3.Real("cash"), z3.Real("collateral")
    lifted = z3.substitute(coarse, (capital, cash + collateral))
    fine = z3.And(lifted, cash >= 0)

    result = compare_regions(coarse, fine, {capital: cash + collateral})
    assert result.relation is Relation.CONSERVATIVE
    assert result.safe
    assert result.widening is None
    assert result.narrowing is not None, "the states the strict region removed are witnessed"


def test_a_looser_region_is_permissive_and_names_the_state():
    coarse, capital = _coarse()
    fine = capital >= -10

    result = compare_regions(coarse, fine)
    assert result.relation is Relation.PERMISSIVE
    assert not result.safe
    assert result.narrowing is None
    value = result.widening[capital]
    assert value is not None
    assert float(value.as_fraction()) < 0, "the added states are the negative ones"


def test_trading_one_constraint_for_another_is_incomparable():
    coarse, capital = _coarse()
    cash, collateral = z3.Real("cash"), z3.Real("collateral")
    fine = cash >= 0

    result = compare_regions(coarse, fine, {capital: cash + collateral})
    assert result.relation is Relation.INCOMPARABLE
    assert not result.safe
    assert result.widening is not None and result.narrowing is not None


class _LooseFlashLoan(FlashLoanAdapter):
    """The permissive refinement of the real adapter: a floor at -10 where it was 0."""

    def invariants(self, post):
        return z3.And(
            post["capital"] >= z3.RealVal(-10.0),
            post["blocks_left"] >= z3.IntVal(0),
            post["fee_due"] == z3.RealVal(self._fee_due),
        )


def test_the_decision_matches_the_gate_on_its_own_witness():
    """The state the comparison reports is one where the two gates disagree."""
    strict = FlashLoanAdapter(seed=11)
    loose = _LooseFlashLoan(seed=11)
    constants = strict.constants()

    result = compare_regions(strict.invariants(constants), loose.invariants(constants))
    assert result.relation is Relation.PERMISSIVE

    value = result.widening[constants["capital"]]
    assert value is not None
    capital = float(value.as_fraction())

    ev = strict.observe(0)
    proposal = Proposal(
        post={"capital": capital, "fee_due": strict._fee_due, "blocks_left": 0},
        price=0.5,
        atomic=True,
    )
    assert "C3" in SchemaGate(strict).evaluate(ev, proposal).failed
    assert "C3" not in SchemaGate(loose).evaluate(ev, proposal).failed


def test_an_undecided_comparison_is_not_safe():
    """A timeout must not be read as permission."""
    assert not Refinement(Relation.UNDECIDED).safe
    assert Refinement(Relation.EXACT).safe
    assert Refinement(Relation.CONSERVATIVE).safe
    assert not Refinement(Relation.PERMISSIVE).safe
    assert not Refinement(Relation.INCOMPARABLE).safe
