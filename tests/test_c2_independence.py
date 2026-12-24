"""C2 does not read the proposal, so no proposal choice can move it.

Theorem 2 says C2 alone admits no repair by altering the proposal. The code side of that claim is
narrower and checkable: C2's verdict is a function of the snapshot's rates, and not of the three
proposal attributes the gate consumes, the post-state, the declared price and the probe
permission. This test varies the proposal over a grid at fixed evidence and asserts that C2 never
moves, while the other conditions do move, so the test cannot pass by holding everything still.

The second polarity matters. A test that only fixed a passing C2 would show the condition was not
involved in that case; running it with C2 failing shows the verdict survives the grid when it is
the thing standing in the way.
"""

from __future__ import annotations

import itertools

import pytest

from types import SimpleNamespace

from gps.gate import CONDITION_NAMES, DeductiveRoutingGate, GateSnapshot
from gps.scenario import build_gate, build_invariant_layer

INSIDE = (100.0, 50.0, 50.0)
OUTSIDE = (100.0, 5.0, 50.0)

PROPOSALS = list(itertools.product([INSIDE, OUTSIDE], [0.0, 1.0], [False, True]))

# (v_env, v_sys), chosen so that C2 holds in one case and fails in the other.
RATE_CASES = [(1.0, 10.0), (10.0, 1.0)]


@pytest.fixture()
def gate() -> DeductiveRoutingGate:
    return build_gate(build_invariant_layer())


def _c2_over_proposals(gate, rates: tuple[float, float]) -> tuple[set[bool], set[tuple]]:
    """C2's verdict, and the verdicts of the proposal-reading conditions, over the grid."""
    v_env, v_sys = rates
    verdicts: set[bool] = set()
    others: set[tuple[bool, bool, bool]] = set()
    for vector, epsilon, permitted in PROPOSALS:
        result = gate.evaluate(
            GateSnapshot(
                vector=vector,
                v_env=v_env,
                v_sys=v_sys,
                epsilon=epsilon,
                age=0.0,
                coupled=True,
                probe_permitted=permitted,
                predicted=vector,
            )
        )
        verdicts.add(result.conditions["C2"])
        others.add((result.conditions["C3"], result.conditions["C4"], result.conditions["C5"]))
    return verdicts, others


@pytest.mark.parametrize("rates", RATE_CASES, ids=["c2-holds", "c2-fails"])
def test_c2_is_constant_over_every_proposal(
    gate: DeductiveRoutingGate, rates: tuple[float, float]
) -> None:
    v_env, v_sys = rates
    verdicts, others = _c2_over_proposals(gate, rates)
    assert verdicts == {v_sys >= v_env}, f"the proposal moved C2: {verdicts}"
    assert len(others) > 1, "the grid changed nothing, so the constancy above is vacuous"


class _C2ReadsThePrice:
    """A gate whose C2 reads the declared price. It does not exist; it is what the check must
    refuse, and it is here so the check cannot pass by being empty."""

    def evaluate(self, snapshot: GateSnapshot):
        conditions = dict.fromkeys(CONDITION_NAMES, True)
        conditions["C2"] = snapshot.epsilon > 0.0
        return SimpleNamespace(conditions=conditions, failed=[], sat=False)


def test_the_check_catches_a_gate_whose_c2_reads_the_proposal() -> None:
    verdicts, _ = _c2_over_proposals(_C2ReadsThePrice(), (1.0, 10.0))
    assert len(verdicts) > 1, "the planted divergence went unnoticed"
