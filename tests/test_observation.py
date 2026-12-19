"""Checking observations deductively. The filesystem conformance lives with the
other oracles, in the companion experiments repository."""

from __future__ import annotations

import pytest

from gps.observation import Observation, Outcome, check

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
