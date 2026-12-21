"""The ladder's order is a parameter, and the default is the published one."""

from __future__ import annotations

import pytest

from gps.adapters import ADAPTERS, SchemaLoop
from gps.models import RoutingMode
from gps.unsat_router import ROUTING_TABLE, FeedforwardRouter, validated_order

PUBLISHED = tuple(condition for condition, _ in ROUTING_TABLE)
C4_FIRST = ("C4", "C3", "C5", "C1", "C2")


def test_default_order_is_the_published_ladder():
    assert validated_order(None) == ROUTING_TABLE
    assert FeedforwardRouter.select(("C3", "C4")) is RoutingMode.ACTIVE_AVOIDANCE


def test_a_permutation_routes_the_same_failure_set_differently():
    order = validated_order(C4_FIRST)
    assert FeedforwardRouter.select(("C3", "C4"), order) is RoutingMode.CAUSAL_INVERSION


@pytest.mark.parametrize(
    "order",
    [
        ("C3", "C3", "C5", "C1", "C2"),
        ("C3", "C5", "C1"),
        ("X", "C3", "C5", "C1", "C2"),
        (),
    ],
)
def test_an_order_that_is_not_a_permutation_is_rejected(order):
    with pytest.raises(ValueError, match="permutation"):
        validated_order(order)


def _flash_loan(ticks: int, order: tuple[str, ...]) -> int:
    adapter = next(cls for cls in ADAPTERS if cls(seed=7).name == "flash_loan")
    return SchemaLoop(adapter(seed=7), order=order).run(ticks=ticks).commits


def test_running_under_an_order_leaves_the_default_alone():
    before = ROUTING_TABLE
    assert _flash_loan(120, C4_FIRST) == 49
    assert _flash_loan(120, PUBLISHED) == 45
    assert ROUTING_TABLE is before
