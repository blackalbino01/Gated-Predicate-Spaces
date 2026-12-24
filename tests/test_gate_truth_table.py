"""Every combination of the five conditions, decided as the conjunction they claim to be.

The status table calls the check on ``P(p)`` an exhaustive truth-table enumeration. This is it:
for each of the 32 assignments of true and false to ``C1 … C5``, build evidence that realises
exactly that assignment, and assert that the gate admits if and only if all five hold and names
exactly the conditions that failed.

The content is not that ``and`` works. It is that the five conditions are *independently
settable*: no condition's inputs force another's, so a failure set is a real description of what
went wrong rather than an artifact of shared inputs. That is what lets the router route on it.
"""

from __future__ import annotations

import itertools

import pytest

from gps.gate import CONDITION_NAMES, DeductiveRoutingGate, GateSnapshot
from gps.scenario import build_gate, build_invariant_layer

# The invariant layer's two models bound each coordinate and one of them protects a box on the
# second coordinate, so (100, 50, 50) is inside M and (100, 5, 50) is inside the bounds but inside
# the protected box: outside M without leaving the domain.
INSIDE = (100.0, 50.0, 50.0)
OUTSIDE = (100.0, 5.0, 50.0)

COMBINATIONS = list(itertools.product([False, True], repeat=len(CONDITION_NAMES)))


@pytest.fixture()
def gate() -> DeductiveRoutingGate:
    return build_gate(build_invariant_layer())


def _snapshot(combo: tuple[bool, ...]) -> GateSnapshot:
    """Evidence that makes each condition take the truth value in ``combo``."""
    c1, c2, c3, c4, c5 = combo
    return GateSnapshot(
        vector=INSIDE,
        v_env=1.0 if c2 else 10.0,
        v_sys=10.0 if c2 else 1.0,
        epsilon=1.0 if c4 else 0.0,
        age=0.0 if c1 else 5.0,
        coupled=True,
        probe_permitted=c5,
        predicted=INSIDE if c3 else OUTSIDE,
    )


def test_there_are_thirty_two_combinations() -> None:
    assert len(COMBINATIONS) == 32
    assert len(set(COMBINATIONS)) == 32


@pytest.mark.parametrize(
    "combo",
    COMBINATIONS,
    ids=["".join("T" if value else "F" for value in combo) for combo in COMBINATIONS],
)
def test_each_combination_is_realised_and_decided_as_its_conjunction(
    gate: DeductiveRoutingGate, combo: tuple[bool, ...]
) -> None:
    result = gate.evaluate(_snapshot(combo))
    realised = tuple(result.conditions[name] for name in CONDITION_NAMES)
    assert realised == combo, f"asked for {combo}, the evidence gave {realised}"
    assert result.sat is all(combo)
    assert set(result.failed) == {
        name for name, held in zip(CONDITION_NAMES, combo) if not held
    }


def test_only_the_all_true_row_admits(gate: DeductiveRoutingGate) -> None:
    admitted = [combo for combo in COMBINATIONS if gate.evaluate(_snapshot(combo)).sat]
    assert admitted == [(True, True, True, True, True)]
