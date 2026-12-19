"""Conformance across domains: the schema holds where the domains differ.

The claim under test is structural, not statistical. If the five conditions were
an artifact of the cognitive domain, adapting three unrelated state spaces would
require changing the gate. These tests assert that it does not: the adapters
supply sorts and one predicate, and the gate, the ladder and the loop are shared
and unmodified.
"""

from __future__ import annotations

import pytest

from gps.adapters import ADAPTERS, DomainAdapter, SchemaGate, SchemaLoop
from gps.models import RoutingMode
from gps.unsat_router import FeedforwardRouter

TICKS = 120
SEED = 7

LADDER = {
    "C3": RoutingMode.ACTIVE_AVOIDANCE,
    "C5": RoutingMode.NARRATIVE_ABSORPTION,
    "C4": RoutingMode.CAUSAL_INVERSION,
    "C1": RoutingMode.TEMPORAL_DELAY,
    "C2": RoutingMode.TEMPORAL_DELAY,
}


def run(cls: type[DomainAdapter], ticks: int = TICKS):
    return SchemaLoop(cls(seed=SEED)).run(ticks=ticks)


@pytest.mark.parametrize("cls", ADAPTERS, ids=lambda c: c.name)
def test_no_invariant_violation(cls):
    """Nothing illegal is ever committed, in any domain."""
    report = run(cls)
    assert report.violations == ()


@pytest.mark.parametrize("cls", ADAPTERS, ids=lambda c: c.name)
def test_domain_actually_commits_and_refuses(cls):
    """The domain is not trivially safe because it never moves."""
    report = run(cls)
    assert report.commits > 0
    assert report.refusals > 0


@pytest.mark.parametrize("cls", ADAPTERS, ids=lambda c: c.name)
def test_loop_is_deterministic(cls):
    assert run(cls) == run(cls)


@pytest.mark.parametrize("cls", ADAPTERS, ids=lambda c: c.name)
def test_adapters_do_not_override_the_gate_or_the_loop(cls):
    """The reasoning is shared: no adapter redefines evaluate() or run()."""
    assert "evaluate" not in cls.__dict__
    assert "run" not in cls.__dict__
    assert SchemaGate.evaluate.__qualname__.startswith("SchemaGate.")


@pytest.mark.parametrize("cls", ADAPTERS, ids=lambda c: c.name)
def test_expensive_probe_is_refused_not_taken(cls):
    """C4 binds: with a budget below any price, nothing is committed."""
    adapter = cls(seed=SEED)
    adapter.eps_cap = 1e-6
    report = SchemaLoop(adapter).run(ticks=TICKS)
    assert report.commits == 0
    assert report.violations == ()


@pytest.mark.parametrize("cls", ADAPTERS, ids=lambda c: c.name)
def test_affordable_probe_is_admitted(cls):
    """The gate is not a blanket refusal: raise the budget and commits resume."""
    adapter = cls(seed=SEED)
    adapter.eps_cap = 1e9
    assert SchemaLoop(adapter).run(ticks=TICKS).commits > 0


def test_state_spaces_share_no_structure():
    """Each adapter declares its own fields; none is another one renamed."""
    fields = {tuple(sorted(cls.schema)) for cls in ADAPTERS}
    assert len(fields) == len(ADAPTERS)
    sorts = set().union(*(set(cls.schema.values()) for cls in ADAPTERS))
    assert {"Real", "Int", "Bool"} <= sorts


@pytest.mark.parametrize("condition,expected", sorted(LADDER.items()))
def test_ladder_maps_each_condition(condition, expected):
    assert FeedforwardRouter.select([condition]) is expected


@pytest.mark.parametrize(
    "failed,expected",
    [
        (["C1", "C3"], RoutingMode.ACTIVE_AVOIDANCE),
        (["C1", "C5"], RoutingMode.NARRATIVE_ABSORPTION),
        (["C1", "C4"], RoutingMode.CAUSAL_INVERSION),
        (["C1", "C2"], RoutingMode.TEMPORAL_DELAY),
        ([], RoutingMode.TEMPORAL_DELAY),
    ],
)
def test_ladder_priority_is_irreversibility_order(failed, expected):
    """C3 ≻ C5 ≻ C4 ≻ C1 ≻ C2, regardless of the domain."""
    assert FeedforwardRouter.select(failed) is expected


def test_every_operator_is_reachable_across_domains():
    """All four operators fire somewhere, and no domain needs a new one."""
    used = set()
    for cls in ADAPTERS:
        used |= {mode for mode, n in run(cls).modes.items() if n > 0}
    assert used == {mode.value for mode in RoutingMode}


@pytest.mark.parametrize("cls", ADAPTERS, ids=lambda c: c.name)
def test_c3_is_what_the_adapter_supplies(cls):
    """A proposal that breaks M is refused on C3, not on some other condition."""
    adapter = cls(seed=SEED)
    gate = SchemaGate(adapter)
    ev = adapter.observe(0)
    good = adapter.propose(ev)
    # The proposal may fail on freshness or rate at t=0; what matters is that C3
    # is not among the reasons, and becomes a reason when M is broken.
    assert "C3" not in gate.evaluate(ev, good).failed

    broken = type(good)(
        post={**good.post, **{field: _breaker(adapter, field) for field in adapter.schema}},
        price=good.price,
        atomic=good.atomic,
    )
    result = gate.evaluate(ev, broken)
    assert not result.sat
    assert "C3" in result.failed


def _breaker(adapter: DomainAdapter, field: str):
    """A value of the right sort that violates every adapter's invariant."""
    sort = adapter.schema[field]
    if sort == "Bool":
        return False
    return -10**6
