"""An anchor decides C1 where the router could only default to it.

The router's totality test shows what happens without one: an unnamed failure is treated as
staleness it cannot rule out. The anchor tests show what happens with one -- the comparison admits
a commit whose world has not moved and refuses one whose world has, and the refusal is C1 with a
reason rather than C1 by default.
"""

from __future__ import annotations

import pytest

from gps.anchor import AnchorGuard, SnapshotAnchor, digest
from gps.observation import Observation
from gps.scenario import build_invariant_layer, build_sandbox, build_temporal_layer


def obs(**values: int | bool | None) -> Observation:
    return Observation(at=1, values=values)


def test_the_digest_does_not_depend_on_the_order_fields_arrive_in():
    assert digest({"a": 1, "b": 2}) == digest({"b": 2, "a": 1})


def test_the_digest_distinguishes_values_that_differ():
    assert digest({"a": 1}) != digest({"a": 2})
    assert digest({"a": True}) != digest({"a": 1}), "a boolean is not its integer"


def test_an_unobserved_field_is_part_of_the_identity():
    assert digest({"a": 1, "b": None}) != digest({"a": 1})
    assert digest({"a": 1, "b": None}) != digest({"a": 1, "b": 0})


def test_an_anchor_describes_the_world_it_was_taken_from():
    world = obs(balance=100, locked=False)
    assert SnapshotAnchor.of(world).describes(world)


def test_an_anchor_does_not_describe_a_world_that_moved():
    before = obs(balance=100, locked=False)
    after = obs(balance=100, locked=True)
    assert not SnapshotAnchor.of(before).describes(after)


def test_the_guard_admits_an_unchanged_world_and_refuses_a_moved_one():
    guard = AnchorGuard()
    anchor = SnapshotAnchor.of(obs(balance=100))
    assert guard.decide(anchor, obs(balance=100)) is True
    assert guard.decide(anchor, obs(balance=99)) is False
    assert (guard.admitted, guard.refused) == (1, 1)


@pytest.mark.parametrize("field,value", [("balance", 99), ("locked", True), ("version", 2)])
def test_every_observed_field_can_invalidate_the_snapshot(field: str, value: int | bool) -> None:
    world = obs(balance=100, locked=False, version=1)
    moved = obs(**{**world.values, field: value})
    assert not SnapshotAnchor.of(world).describes(moved), f"{field} moved and the anchor did not see it"


# ----------------------------------------------------------------- the probe
def _sandbox():
    temporal = build_temporal_layer()
    return build_sandbox(temporal, build_invariant_layer()), (0.0,) * temporal.x.dim


def test_the_probe_refuses_when_the_world_moved_under_the_decision():
    sandbox, delta = _sandbox()
    anchor = SnapshotAnchor.of(obs(balance=100))
    out = sandbox.probe(delta, anchor=anchor, world=obs(balance=99))
    assert out.committed is False
    assert "C1" in out.reason
    assert out.epsilon == 0.0, "a refusal for staleness costs nothing; no shadow copy was taken"


def test_the_probe_proceeds_when_the_world_is_where_the_decision_left_it():
    sandbox, delta = _sandbox()
    anchor = SnapshotAnchor.of(obs(balance=100))
    out = sandbox.probe(delta, anchor=anchor, world=obs(balance=100))
    assert out.committed is True


def test_a_probe_without_an_anchor_behaves_as_it_always_has():
    sandbox, delta = _sandbox()
    out = sandbox.probe(delta)
    assert out.committed is True
