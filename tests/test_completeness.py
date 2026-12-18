"""Tests for the four long-horizon completeness axioms (CA1–CA4).

These are the stability invariants extracted from the 1,600-tick stress runs.
Each test fails on the implementation that existed *before* the axiom was
enforced, so the suite doubles as a regression record.
"""

from __future__ import annotations

import math

import pytest

from gps.gate import GateConfig, GateSnapshot
from gps.layers import AtemporalInvariantLayer, TemporalLayer
from gps.models import (
    DELTA_MAX,
    EPS_WINDOW,
    EPS_WINDOW_BUDGET,
    V_SYS_MIN,
    Bound,
    CompletenessAxiom,
    GroundState,
    InvariantModel,
    RoutingMode,
)
from gps.scenario import build_gate, build_invariant_layer, build_sandbox, build_temporal_layer
from gps.unsat_router import FeedforwardRouter

LEGAL = (520.0, 52.0, 30.0)


# ------------------------------------------------------------------ CA1: C4
def test_rolling_burn_forgets_charges_outside_the_window() -> None:
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    sandbox = build_sandbox(temporal, invariants)

    sandbox.probe((1.0, 0.0, 0.0), tick=0)
    charged = sandbox.burned
    assert charged > 0.0
    assert sandbox.rolling_burn(tick=5, window=10) == pytest.approx(charged)
    assert sandbox.rolling_burn(tick=20, window=10) == 0.0
    # Total burn is history; the window is the budget.
    assert sandbox.burned == pytest.approx(charged)


def test_rolling_burn_accumulates_inside_the_window() -> None:
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    sandbox = build_sandbox(temporal, invariants)

    fees = [sandbox.probe((1.0, 0.0, 0.0), tick=tick).epsilon for tick in (0, 1, 2)]
    assert sandbox.rolling_burn(tick=2, window=10) == pytest.approx(sum(fees))


def test_long_horizon_run_is_sustainable_not_lifetime_capped() -> None:
    """CA1: a 1,600-tick run keeps committing long after a lifetime cap would bind."""
    from benchmarks.run_comparison import run_gps  # local import keeps tests independent
    from gps.environment import TurbulentEnvironment

    ticks = 1600
    summary = run_gps(TurbulentEnvironment(seed=7, horizon=ticks), ticks).summary

    assert summary.violations == 0
    assert summary.deadlock_cycles == 0
    # A 400-ε lifetime cap would have frozen the loop at roughly tick 500.
    assert summary.total_burn > 400.0
    assert summary.commits > 900


# ------------------------------------------------------------------ CA2: T2
@pytest.mark.parametrize(
    "delta",
    [
        (10_000.0, 0.0, 0.0),
        (0.0, -5_000.0, 0.0),
        (-900.0, -900.0, -900.0),
        (1e6, 1e6, 1e6),
    ],
)
def test_causal_inversion_displacement_is_capped(delta: tuple[float, float, float]) -> None:
    invariants = build_invariant_layer()
    router = FeedforwardRouter(invariants)

    decision = router.route(("C4",), GroundState(vector=LEGAL), delta)

    assert decision.mode is RoutingMode.CAUSAL_INVERSION
    assert decision.axiom is CompletenessAxiom.GAIN_CAPPED_INVERSION
    assert decision.displacement_norm <= DELTA_MAX + 1e-9


def test_inversion_cap_prevents_cornering() -> None:
    """Repeated inversion under a persistent lure must not walk to a boundary corner."""
    invariants = build_invariant_layer()
    router = FeedforwardRouter(invariants)
    state = GroundState(vector=LEGAL)

    for _ in range(200):
        state = router.route(("C4",), state, (1e6, 1e6, 1e6)).state
        assert invariants.contains(state.vector)

    envelope = invariants.safe_envelope()
    # Still inside the box and, crucially, not pinned on the corner it was pushed to.
    assert all(b.lo <= v <= b.hi for b, v in zip(envelope, state.vector))
    assert state.vector[0] > envelope[0].lo


def test_router_exposes_the_cap() -> None:
    router = FeedforwardRouter(build_invariant_layer(), delta_max=7.5)
    assert router.delta_max == 7.5
    decision = router.route(("C4",), GroundState(vector=LEGAL), (1000.0, 0.0, 0.0))
    assert decision.displacement_norm <= 7.5 + 1e-9


# ------------------------------------------------------------------ CA3: T4
def test_safe_envelope_is_the_intersection_of_every_domain() -> None:
    tight = InvariantModel(id="A", domain=(Bound(lo=0.0, hi=10.0), Bound(lo=0.0, hi=10.0)))
    loose = InvariantModel(id="B", domain=(Bound(lo=-5.0, hi=7.0), Bound(lo=2.0, hi=20.0)))
    layer = AtemporalInvariantLayer([tight, loose])

    envelope = layer.safe_envelope()

    assert (envelope[0].lo, envelope[0].hi) == (0.0, 7.0)
    assert (envelope[1].lo, envelope[1].hi) == (2.0, 10.0)


def test_protected_boxes_are_exposed() -> None:
    invariants = build_invariant_layer()
    boxes = invariants.protected_boxes()
    assert boxes
    assert boxes[0][1].hi == pytest.approx(14.99)


@pytest.mark.parametrize(
    "start",
    [
        (520.0, 16.0, 30.0),
        (520.0, 15.01, 30.0),
        (1000.0, 100.0, 100.0),
        (0.0, 15.0, 0.0),
    ],
)
def test_avoidance_never_drifts_into_a_protected_floor(start: tuple[float, float, float]) -> None:
    """CA3: lateral steering is projected onto the intersection, not the active model."""
    invariants = build_invariant_layer()
    router = FeedforwardRouter(invariants)

    for delta in [(0.0, -80.0, 0.0), (-400.0, -80.0, -80.0), (0.0, 80.0, 0.0)]:
        decision = router.route(("C3",), GroundState(vector=start), delta)
        assert decision.axiom is CompletenessAxiom.SAFE_ENVELOPE_INTERSECTION
        assert invariants.contains(decision.state.vector), (
            f"{start} + {delta} -> {decision.state.vector} violates ∂M_safe"
        )


def test_clamp_lands_inside_every_manifold() -> None:
    invariants = build_invariant_layer()
    for vector in [(-1e6, -1e6, -1e6), (1e6, 1e6, 1e6), (520.0, 5.0, 30.0), (520.0, 52.0, 30.0)]:
        assert invariants.contains(invariants.clamp(vector))


# ------------------------------------------------------------------ CA4: C2
def test_routing_velocity_never_decays_below_the_floor() -> None:
    temporal = TemporalLayer(LEGAL, v_sys_floor=V_SYS_MIN)
    for _ in range(50):
        temporal.end_cycle()  # idle cycles with zero routing work
        assert temporal.v_sys >= V_SYS_MIN


def test_gate_rejects_a_decayed_routing_velocity() -> None:
    gate = build_gate(build_invariant_layer())
    snapshot = GateSnapshot(
        vector=LEGAL, v_env=0.0, v_sys=V_SYS_MIN / 2.0, epsilon=1.0
    )
    result = gate.evaluate(snapshot)

    assert not result.sat
    assert "C2" in result.failed


def test_c2_holds_when_the_environment_is_still() -> None:
    """A still environment must not make C2 vacuous if capacity has collapsed."""
    gate = build_gate(build_invariant_layer())
    assert gate.evaluate(GateSnapshot(vector=LEGAL, v_env=0.0, v_sys=9.0, epsilon=1.0)).sat


def test_capacity_is_a_high_water_mark() -> None:
    temporal = build_temporal_layer()
    temporal.record_routing_ops(8)
    temporal.end_cycle()
    peak = temporal.v_sys
    for _ in range(20):
        temporal.record_routing_ops(1)
        temporal.end_cycle()
    assert temporal.v_sys == pytest.approx(peak)


# --------------------------------------------------------------- axiom registry
def test_all_four_axioms_are_documented() -> None:
    from gps.models import COMPLETENESS_AXIOMS

    assert len(COMPLETENESS_AXIOMS) == 4
    assert set(COMPLETENESS_AXIOMS) == set(CompletenessAxiom)
    for text in COMPLETENESS_AXIOMS.values():
        assert text.startswith("CA")


def test_gate_config_defaults_encode_the_axioms() -> None:
    config = GateConfig()
    assert config.eps_window == EPS_WINDOW
    assert config.eps_window_budget == EPS_WINDOW_BUDGET
    assert config.eps_lifetime_budget is None
    assert config.v_sys_floor == V_SYS_MIN
    assert math.isfinite(DELTA_MAX)
