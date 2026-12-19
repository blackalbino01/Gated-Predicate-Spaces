"""Checking observations deductively. Predictions in `docs/prereg/observation.md`."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from gps.observation import Observation, Outcome, check

ROOT = Path(__file__).resolve().parents[1]
SUM_SCHEMA = {"a": "Int", "b": "Int", "c": "Int"}
SUM = {"sum": lambda v: v["a"] + v["b"] == v["c"]}


def test_a_complete_consistent_row_holds():
    verdict = check([Observation(at=0, values={"a": 2, "b": 3, "c": 5})], SUM, SUM_SCHEMA)[0]
    assert verdict.outcome is Outcome.HOLDS
    assert verdict.detail["sum"] is Outcome.HOLDS
    assert verdict.violating is None


def test_a_complete_inconsistent_row_is_violated():
    verdict = check([Observation(at=0, values={"a": 2, "b": 3, "c": 6})], SUM, SUM_SCHEMA)[0]
    assert verdict.outcome is Outcome.VIOLATED
    assert verdict.violating == {"a": 2, "b": 3, "c": 6}


def test_a_partial_row_can_be_undetermined():
    """The solver's reason for existing: an unobserved field is filled, not assumed."""
    verdict = check([Observation(at=0, values={"a": 2, "b": 3, "c": None})], SUM, SUM_SCHEMA)[0]
    assert verdict.outcome is Outcome.UNDETERMINED
    assert verdict.violating is not None
    assert verdict.violating["c"] != 5, "the violating completion must break the sum"
    assert verdict.violating["a"] == 2 and verdict.violating["b"] == 3


def test_an_underdetermined_row_can_still_hold():
    """With `c` free but `a` and `b` fixed, some completion satisfies the invariant."""
    verdict = check([Observation(at=0, values={"a": 2, "b": None, "c": 5})], SUM, SUM_SCHEMA)[0]
    assert verdict.detail["sum"] is Outcome.UNDETERMINED
    assert verdict.satisfying["b"] == 3


def test_a_row_with_nothing_observed_is_undetermined():
    verdict = check(
        [Observation(at=0, values={"a": None, "b": None, "c": None})], SUM, SUM_SCHEMA
    )[0]
    assert verdict.outcome is Outcome.UNDETERMINED


def test_every_invariant_is_reported_separately():
    invariants = {
        "sum": lambda v: v["a"] + v["b"] == v["c"],
        "a_nonnegative": lambda v: v["a"] >= 0,
        "b_is_large": lambda v: v["b"] > 100,
    }
    verdict = check([Observation(at=0, values={"a": 2, "b": 3, "c": 6})], invariants, SUM_SCHEMA)[0]
    assert verdict.detail["sum"] is Outcome.VIOLATED
    assert verdict.detail["a_nonnegative"] is Outcome.HOLDS
    assert verdict.detail["b_is_large"] is Outcome.VIOLATED


def test_boolean_fields_are_supported():
    schema = {"flag": "Bool"}
    invariants = {"flag_holds": lambda v: v["flag"]}
    ok = check([Observation(at=0, values={"flag": True})], invariants, schema)[0]
    bad = check([Observation(at=1, values={"flag": False})], invariants, schema)[0]
    assert ok.outcome is Outcome.HOLDS
    assert bad.outcome is Outcome.VIOLATED


def test_an_unknown_field_is_rejected_rather_than_ignored():
    with pytest.raises(KeyError):
        check([Observation(at=0, values={"zzz": 1})], SUM, SUM_SCHEMA)


def test_an_unknown_kind_is_rejected():
    with pytest.raises(ValueError):
        check([Observation(at=0, values={"a": 1})], SUM, {"a": "Real", "b": "Int", "c": "Int"})


CAPACITY_SCHEMA = {"total": "Int", "used": "Int", "free": "Int", "reserved": "Int"}
CAPACITY = {
    "naive": lambda v: v["used"] + v["free"] == v["total"],
    "corrected": lambda v: v["used"] + v["free"] + v["reserved"] == v["total"],
}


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


def test_the_corrected_capacity_identity_holds_on_the_real_filesystem():
    """P2: exact, with no tolerance."""
    for verdict in check([_sample(0), _sample(1)], CAPACITY, CAPACITY_SCHEMA):
        assert verdict.detail["corrected"] is Outcome.HOLDS


def test_the_naive_identity_is_refuted_by_exactly_the_reservation():
    """P1: the deficit is the reserved block count, not approximately it."""
    obs = _sample(0)
    if obs.values["reserved"] == 0:
        pytest.skip("this filesystem reserves nothing; the deficit cannot be observed")

    verdict = check([obs], CAPACITY, CAPACITY_SCHEMA)[0]
    assert verdict.detail["naive"] is Outcome.VIOLATED

    gap = obs.values["total"] - (obs.values["used"] + obs.values["free"])
    assert gap == obs.values["reserved"]


def test_without_observing_the_reservation_the_correction_is_undetermined():
    """The gap is visible; its cause is not. What you conclude is bounded by what you saw."""
    obs = _sample(0)
    if obs.values["reserved"] == 0:
        pytest.skip("no reservation on this filesystem")

    partial = Observation(at=0, values={**obs.values, "reserved": None})
    verdict = check([partial], CAPACITY, CAPACITY_SCHEMA)[0]
    assert verdict.detail["naive"] is Outcome.VIOLATED
    assert verdict.detail["corrected"] is Outcome.UNDETERMINED
