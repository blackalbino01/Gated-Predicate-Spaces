"""Checking observations deductively. Predictions in `docs/prereg/observation.md`."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from gps.observation import Observation, check

ROOT = Path(__file__).resolve().parents[1]

SUM_IS_TOTAL = {"sum_is_total": lambda v: v["a"] + v["b"] == v["c"]}


def test_a_consistent_row_is_admitted():
    rows = [Observation(at=0, values={"a": 2, "b": 3, "c": 5})]
    verdicts = check(rows, SUM_IS_TOTAL)
    assert verdicts[0].admissible is True
    assert verdicts[0].failed == ()


def test_an_inconsistent_row_is_refused():
    rows = [Observation(at=0, values={"a": 2, "b": 3, "c": 6})]
    verdicts = check(rows, SUM_IS_TOTAL)
    assert verdicts[0].admissible is False
    assert verdicts[0].failed == ("sum_is_total",)


def test_the_witness_agrees_with_the_row():
    """The checker returns the assignment it found, not a bare verdict."""
    rows = [Observation(at=7, values={"a": 2, "b": 3, "c": 6})]
    verdict = check(rows, SUM_IS_TOTAL)[0]
    assert verdict.witness == {"a": 2, "b": 3, "c": 6}


def test_every_violated_invariant_is_named():
    rows = [Observation(at=0, values={"a": 2, "b": 3, "c": 6})]
    invariants = {
        "sum_is_total": lambda v: v["a"] + v["b"] == v["c"],
        "a_nonnegative": lambda v: v["a"] >= 0,
        "b_is_large": lambda v: v["b"] > 100,
    }
    verdict = check(rows, invariants)[0]
    assert verdict.failed == ("sum_is_total", "b_is_large")


def test_boolean_fields_are_supported():
    invariants = {"flag_holds": lambda v: v["flag"]}
    ok = check([Observation(at=0, values={"flag": True})], invariants)[0]
    bad = check([Observation(at=1, values={"flag": False})], invariants)[0]
    assert ok.admissible is True
    assert bad.admissible is False


def _sample(at: int) -> Observation:
    st = os.statvfs(ROOT)
    block = st.f_frsize
    return Observation(
        at=at,
        values={
            "total": st.f_blocks * block,
            "used": (st.f_blocks - st.f_bfree) * block,
            "free": st.f_bavail * block,
            "reserved": (st.f_bfree - st.f_bavail) * block,
        },
    )


INVARIANTS = {
    "naive_identity": lambda v: v["used"] + v["free"] == v["total"],
    "capacity_identity": lambda v: v["used"] + v["free"] + v["reserved"] == v["total"],
    "used_within_total": lambda v: v["used"] <= v["total"],
    "free_nonnegative": lambda v: v["free"] >= 0,
}


def test_the_corrected_capacity_identity_holds_on_the_real_filesystem():
    """P2: exact, with no tolerance."""
    rows = [_sample(t) for t in range(3)]
    for verdict in check(rows, INVARIANTS):
        assert "capacity_identity" not in verdict.failed


def test_the_naive_identity_fails_by_exactly_the_reservation():
    """P1: the deficit is the reserved block count, not approximately it."""
    obs = _sample(0)
    if obs.values["reserved"] == 0:
        pytest.skip("this filesystem reserves nothing; the deficit cannot be observed")

    verdict = check([obs], INVARIANTS)[0]
    assert "naive_identity" in verdict.failed

    gap = obs.values["total"] - (obs.values["used"] + obs.values["free"])
    assert gap == obs.values["reserved"]


def test_used_and_free_stay_inside_total_in_every_sample():
    """P4: the coarse bounds hold even where the identity does not."""
    rows = [_sample(t) for t in range(3)]
    for verdict in check(rows, INVARIANTS):
        assert "used_within_total" not in verdict.failed
        assert "free_nonnegative" not in verdict.failed
