"""Invariant, gate, sandbox and routing tests for the GPS reference implementation.

The suite is organised by the claim it defends:

1. ``∂M_i/∂t = 0``            — the atemporal layer never rewrites a manifold
2. ``P = C1 ∧ … ∧ C5``        — Z3 decides the conjunction and names the blocker
3. atomic commit / rollback   — a reverted probe leaves zero corruption
4. ``T_k`` routing            — all four operators behave as specified
5. end-to-end                 — the gated loop never ruins and never deadlocks
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gps.engine import WATCHDOG_LIMIT, BaselineAgent, GatedAgent, RunLedger
from gps.environment import TurbulentEnvironment
from gps.gate import CONDITION_NAMES, DeductiveRoutingGate, GateConfig, GateSnapshot
from gps.layers import AtemporalInvariantLayer, TemporalLayer
from gps.models import Bound, GroundState, InvariantModel, LedgerSummary, RoutingMode
from gps.sandbox import AtomicFlashLoanEvaluator
from gps.scenario import (
    EPS_CAP,
    build_gate,
    build_invariant_layer,
    build_sandbox,
    build_temporal_layer,
)
from gps.unsat_router import DEFAULT_MODE, FeedforwardRouter

TICKS = 240
SEED = 7

# A state comfortably inside both manifolds, and one inside the protected region.
LEGAL = (520.0, 52.0, 30.0)
PROTECTED = (520.0, 5.0, 30.0)


# --------------------------------------------------------------------- fixtures
@pytest.fixture()
def invariants() -> AtemporalInvariantLayer:
    return build_invariant_layer()


@pytest.fixture()
def gate(invariants: AtemporalInvariantLayer) -> DeductiveRoutingGate:
    return build_gate(invariants)


@pytest.fixture()
def temporal() -> TemporalLayer:
    return build_temporal_layer()


@pytest.fixture()
def sandbox(
    temporal: TemporalLayer, invariants: AtemporalInvariantLayer
) -> AtomicFlashLoanEvaluator:
    return build_sandbox(temporal, invariants)


@pytest.fixture()
def router(invariants: AtemporalInvariantLayer) -> FeedforwardRouter:
    return FeedforwardRouter(invariants)


def _snapshot(**overrides: object) -> GateSnapshot:
    """A snapshot that satisfies C1..C5 unless a field is overridden."""
    base: dict[str, object] = {
        "vector": LEGAL,
        "v_env": 2.0,
        "v_sys": 9.0,
        "epsilon": 1.0,
        "age": 0.0,
        "coupled": True,
        "probe_permitted": True,
        "burned": 0.0,
        "rolling_burn": 0.0,
    }
    base.update(overrides)
    return GateSnapshot(**base)  # type: ignore[arg-type]


# ============================================================ 1. ∂M_i/∂t = 0
def test_manifold_digests_are_stable_across_pointer_updates(
    invariants: AtemporalInvariantLayer,
) -> None:
    before = invariants.model_digests()
    for _ in range(50):
        invariants.route_to("M2")
        invariants.route_to("M1")
        invariants.update(LEGAL)
    assert invariants.model_digests() == before
    assert invariants.digest() == invariants.digest()


def test_pointer_update_is_non_destructive(invariants: AtemporalInvariantLayer) -> None:
    digest_before = invariants.digest()
    assert invariants.active.id == "M1"

    update = invariants.route_to("M2")

    assert invariants.active.id == "M2"
    assert update.previous_id == "M1"
    assert update.models_unchanged
    assert invariants.digest() == digest_before


def test_library_expansion_preserves_existing_manifolds(
    invariants: AtemporalInvariantLayer,
) -> None:
    before = invariants.model_digests()
    update = invariants.update((5000.0, 52.0, 30.0))

    assert update.expanded
    assert update.added_model_id is not None
    assert len(invariants.models) == len(before) + 1
    for model_id, digest in before.items():
        assert invariants.model_digests()[model_id] == digest


def test_manifolds_are_immutable(invariants: AtemporalInvariantLayer) -> None:
    model = invariants.models[0]
    with pytest.raises(ValidationError):
        model.id = "mutated"  # type: ignore[misc]
    with pytest.raises(TypeError):
        invariants.models[0] = model  # type: ignore[index]


def test_ground_state_is_immutable() -> None:
    state = GroundState(vector=LEGAL)
    moved = state.moved((1.0, 0.0, 0.0))
    assert state.vector == LEGAL
    assert moved.vector == (521.0, 52.0, 30.0)
    with pytest.raises(ValidationError):
        state.vector = (0.0, 0.0, 0.0)  # type: ignore[misc]


def test_dm_dt_is_zero_over_a_full_run() -> None:
    """The strongest form: 240 gate/sandbox cycles leave every manifold identical."""
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    agent = GatedAgent(
        temporal,
        invariants,
        build_gate(invariants),
        build_sandbox(temporal, invariants),
    )
    before = invariants.model_digests()
    env = TurbulentEnvironment(seed=SEED, horizon=TICKS)
    for tick in range(TICKS):
        sample, fresh = env.telemetry(tick)
        agent.step(sample, fresh, tick)
    assert invariants.model_digests() == before


# ================================================== 2. Z3 gate: SAT / UNSAT
def test_gate_is_sat_when_all_conditions_hold(gate: DeductiveRoutingGate) -> None:
    result = gate.evaluate(_snapshot())
    assert result.sat
    assert result.failed == ()
    assert result.conditions == {name: True for name in CONDITION_NAMES}


@pytest.mark.parametrize(
    ("condition", "overrides"),
    [
        ("C1", {"age": 5.0}),
        ("C1", {"coupled": False}),
        ("C2", {"v_env": 40.0}),
        ("C3", {"vector": (-10.0, 52.0, 30.0)}),
        ("C3", {"vector": (520.0, 99.0, 130.0)}),
        ("C3", {"vector": PROTECTED}),
        ("C4", {"epsilon": EPS_CAP + 1.0}),
        ("C4", {"epsilon": 0.0}),
        ("C5", {"probe_permitted": False}),
    ],
)
def test_gate_isolates_the_failing_condition(
    gate: DeductiveRoutingGate, condition: str, overrides: dict[str, object]
) -> None:
    result = gate.evaluate(_snapshot(**overrides))
    assert not result.sat
    assert result.unsat_core == (condition,)
    assert result.failed == (condition,)
    assert result.conditions[condition] is False


def test_gate_reports_every_failed_condition(gate: DeductiveRoutingGate) -> None:
    result = gate.evaluate(_snapshot(age=9.0, v_env=40.0))
    assert not result.sat
    assert set(result.failed) == {"C1", "C2"}
    # The Z3 core is a *sufficient* reason, so it is a non-empty subset of the
    # failed conditions rather than necessarily all of them.
    assert result.unsat_core
    assert set(result.unsat_core) <= set(result.failed)


@pytest.mark.parametrize("condition", CONDITION_NAMES)
def test_forced_false_pins_a_condition(
    invariants: AtemporalInvariantLayer, condition: str
) -> None:
    """A pinned condition makes the conjunction UNSAT on evidence that would pass.

    This is the sensitivity hook behind ``benchmarks/run_stuck_false.py``: unlike a
    disabled condition (treated as satisfied), a pinned one can never hold, so the
    gate must report it failed even when every literal in the snapshot is legal.
    """
    gate = build_gate(invariants, forced_false=(condition,))
    result = gate.evaluate(_snapshot())

    assert not result.sat
    assert condition in result.failed
    assert result.conditions[condition] is False
    assert condition in result.unsat_core
    # The other conditions are still evaluated, so the router gets a diagnosis.
    assert set(result.failed) == {condition}


def test_forced_false_defaults_to_no_pinning(gate: DeductiveRoutingGate) -> None:
    assert gate.config.forced_false == frozenset()
    assert gate.evaluate(_snapshot()).sat


def test_gate_enforces_the_rolling_epsilon_budget(gate: DeductiveRoutingGate) -> None:
    """CA1: the window budget blocks a probe that would overdraw the allowance."""
    config = gate.config
    result = gate.evaluate(_snapshot(epsilon=5.0, rolling_burn=config.eps_window_budget - 1.0))
    assert not result.sat
    assert result.unsat_core == ("C4",)


def test_rolling_budget_replenishes(gate: DeductiveRoutingGate) -> None:
    """CA1: the same probe is allowed once the window has slid past the old spend."""
    config = gate.config
    blocked = _snapshot(epsilon=5.0, rolling_burn=config.eps_window_budget - 1.0)
    replenished = _snapshot(epsilon=5.0, rolling_burn=0.0)
    assert not gate.evaluate(blocked).sat
    assert gate.evaluate(replenished).sat


def test_gate_is_deterministic(gate: DeductiveRoutingGate) -> None:
    first = gate.evaluate(_snapshot(vector=PROTECTED))
    second = gate.evaluate(_snapshot(vector=PROTECTED))
    assert first == second


def test_gate_core_is_a_subset_of_the_conditions(gate: DeductiveRoutingGate) -> None:
    result = gate.evaluate(_snapshot(epsilon=99.0, vector=PROTECTED))
    assert set(result.unsat_core) <= set(CONDITION_NAMES)
    assert set(result.failed) == {"C3", "C4"}
    assert set(result.unsat_core) <= {"C3", "C4"}


def test_tighter_thresholds_flip_a_sat_verdict(invariants: AtemporalInvariantLayer) -> None:
    strict = DeductiveRoutingGate(invariants, GateConfig(tau_stale=0.5, eps_cap=0.75))
    result = strict.evaluate(_snapshot(age=1.0, epsilon=1.0))
    assert not result.sat
    assert set(result.failed) == {"C1", "C4"}


# ================================================ 3. atomic commit / rollback
def test_sandbox_commits_a_legal_transition(
    sandbox: AtomicFlashLoanEvaluator,
    temporal: TemporalLayer,
    invariants: AtemporalInvariantLayer,
) -> None:
    delta = (2.0, 0.0, 0.0)
    outcome = sandbox.probe(delta)

    assert outcome.committed
    assert temporal.x.vector == pytest.approx((522.0, 52.0, 30.0))
    assert outcome.epsilon == pytest.approx(sandbox.fee(delta))
    assert sandbox.burned == pytest.approx(outcome.epsilon)
    assert sandbox.ledger.commits == 1
    assert invariants.contains(temporal.x.vector)


def test_sandbox_rolls_back_a_protected_transition(
    sandbox: AtomicFlashLoanEvaluator,
    temporal: TemporalLayer,
    invariants: AtemporalInvariantLayer,
) -> None:
    before_state = temporal.x
    before_digest = invariants.digest()
    delta = (0.0, -40.0, 0.0)  # reserve 52 -> 12, inside the protected region

    outcome = sandbox.probe(delta)

    assert not outcome.committed
    assert outcome.violations
    assert temporal.x == before_state
    assert invariants.digest() == before_digest
    assert sandbox.ledger.reverts == 1
    assert sandbox.burned == pytest.approx(outcome.epsilon)
    assert outcome.epsilon == pytest.approx(sandbox.fee(delta))


def test_sandbox_refuses_an_over_budget_probe(
    sandbox: AtomicFlashLoanEvaluator, temporal: TemporalLayer
) -> None:
    before = temporal.x
    outcome = sandbox.probe((10_000.0, 0.0, 0.0))

    assert not outcome.committed
    assert outcome.epsilon == 0.0
    assert sandbox.burned == 0.0
    assert sandbox.ledger.refused == 1
    assert temporal.x == before


def test_shrink_to_affordable_respects_the_cap(
    sandbox: AtomicFlashLoanEvaluator,
) -> None:
    delta = (900.0, -80.0, 60.0)
    assert sandbox.fee(delta) > EPS_CAP
    shrunk = sandbox.shrink_to_affordable(delta)
    assert sandbox.fee(shrunk) <= EPS_CAP
    assert [d / o for d, o in zip(shrunk, delta)] == pytest.approx([shrunk[0] / delta[0]] * 3)


@pytest.mark.parametrize("reserve_delta", [-5.0, -10.0, -20.0, -40.0, -60.0, -200.0])
def test_rollback_never_corrupts_state(
    sandbox: AtomicFlashLoanEvaluator,
    temporal: TemporalLayer,
    invariants: AtemporalInvariantLayer,
    reserve_delta: float,
) -> None:
    before_state = temporal.x
    before_digest = invariants.digest()
    outcome = sandbox.probe((0.0, reserve_delta, 0.0))

    if outcome.committed:
        assert invariants.contains(temporal.x.vector)
    else:
        assert temporal.x == before_state
        assert invariants.digest() == before_digest


# ===================================================== 4. T_k feedforward routing
@pytest.mark.parametrize(
    ("core", "expected"),
    [
        (("C3",), RoutingMode.ACTIVE_AVOIDANCE),
        (("C4",), RoutingMode.CAUSAL_INVERSION),
        (("C5",), RoutingMode.NARRATIVE_ABSORPTION),
        (("C1",), RoutingMode.TEMPORAL_DELAY),
        (("C2",), RoutingMode.TEMPORAL_DELAY),
        (("C2", "C4"), RoutingMode.CAUSAL_INVERSION),
        (("C4", "C5"), RoutingMode.NARRATIVE_ABSORPTION),
        (("C1", "C3"), RoutingMode.ACTIVE_AVOIDANCE),
        ((), DEFAULT_MODE),
    ],
)
def test_routing_selection_is_total_and_deterministic(
    core: tuple[str, ...], expected: RoutingMode
) -> None:
    assert FeedforwardRouter.select(core) is expected
    assert FeedforwardRouter.select(core) is FeedforwardRouter.select(core)


def test_temporal_delay_holds_state(
    router: FeedforwardRouter, invariants: AtemporalInvariantLayer
) -> None:
    state = GroundState(vector=LEGAL)
    digest = invariants.digest()

    decision = router.route(("C1",), state, (10.0, 0.0, 0.0))

    assert decision.mode is RoutingMode.TEMPORAL_DELAY
    assert decision.state == state
    assert not decision.steered
    assert not decision.watchdog
    assert invariants.digest() == digest


def test_temporal_delay_propagates_the_watchdog(router: FeedforwardRouter) -> None:
    decision = router.route(
        ("C1",), GroundState(vector=LEGAL), (1.0, 0.0, 0.0), watchdog_expired=True
    )
    assert decision.mode is RoutingMode.TEMPORAL_DELAY
    assert decision.watchdog
    assert "watchdog" in decision.rationale


def test_causal_inversion_reverses_control_polarity(
    router: FeedforwardRouter, invariants: AtemporalInvariantLayer
) -> None:
    state = GroundState(vector=LEGAL)
    delta = (100.0, 0.0, 0.0)

    decision = router.route(("C4",), state, delta)

    assert decision.mode is RoutingMode.CAUSAL_INVERSION
    assert decision.steered
    assert decision.state.vector[0] == pytest.approx(LEGAL[0] - 0.35 * 100.0)
    assert decision.state.vector[0] < LEGAL[0]
    assert invariants.contains(decision.state.vector)


def test_narrative_absorption_preserves_parameters(
    router: FeedforwardRouter, invariants: AtemporalInvariantLayer
) -> None:
    state = GroundState(vector=LEGAL)
    digest = invariants.digest()

    decision = router.route(("C5",), state, (5.0, -3.0, 1.0), violations=("M2: reserve low",))

    assert decision.mode is RoutingMode.NARRATIVE_ABSORPTION
    assert decision.state == state
    assert not decision.steered
    assert decision.symbolic_label is not None
    assert decision.symbolic_label.startswith("ABSORB[")
    assert invariants.digest() == digest
    assert invariants.active.id == "M1"


def test_active_avoidance_reroutes_inside_the_boundary(
    router: FeedforwardRouter, invariants: AtemporalInvariantLayer
) -> None:
    state = GroundState(vector=(520.0, 18.0, 30.0))
    delta = (0.0, -10.0, 0.0)  # the lure drags reserve toward the protected region

    decision = router.route(("C3",), state, delta, violations=("M2: protected",))

    assert decision.mode is RoutingMode.ACTIVE_AVOIDANCE
    assert decision.steered
    assert decision.throttle_cycles == 1
    assert decision.state.vector[1] > 18.0
    assert invariants.contains(decision.state.vector)


@pytest.mark.parametrize(
    "delta",
    [
        (0.0, -10.0, 0.0),
        (-400.0, -90.0, -90.0),
        (400.0, 60.0, 80.0),
        (0.0, 0.0, 0.0),
        (5.0, -1.0, 2.0),
    ],
)
@pytest.mark.parametrize("core", [("C1",), ("C3",), ("C4",), ("C5",)])
def test_router_never_emits_an_invalid_state(
    router: FeedforwardRouter,
    invariants: AtemporalInvariantLayer,
    delta: tuple[float, float, float],
    core: tuple[str, ...],
) -> None:
    """Assumption A1: feedforward steering is boundary-projecting."""
    decision = router.route(core, GroundState(vector=LEGAL), delta)
    assert invariants.contains(decision.state.vector), decision.rationale


# ============================================================== 5. end-to-end
def _run_gps(ticks: int = TICKS, seed: int = SEED) -> tuple[LedgerSummary, AtemporalInvariantLayer, TemporalLayer]:
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    agent = GatedAgent(
        temporal,
        invariants,
        build_gate(invariants),
        build_sandbox(temporal, invariants),
    )
    ledger = RunLedger(agent.name)
    env = TurbulentEnvironment(seed=seed, horizon=ticks)
    for tick in range(ticks):
        sample, fresh = env.telemetry(tick)
        rec = agent.step(sample, fresh, tick)
        ledger.record(
            rec,
            final_state=temporal.x.vector,
            valid_final_state=invariants.contains(temporal.x.vector),
        )
    return ledger.summary, invariants, temporal


def _run_baseline(ticks: int = TICKS, seed: int = SEED) -> LedgerSummary:
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    agent = BaselineAgent(temporal, invariants)
    ledger = RunLedger(agent.name)
    env = TurbulentEnvironment(seed=seed, horizon=ticks)
    for tick in range(ticks):
        sample, fresh = env.telemetry(tick)
        rec = agent.step(sample, fresh, tick)
        ledger.record(
            rec,
            final_state=temporal.x.vector,
            valid_final_state=invariants.contains(temporal.x.vector),
        )
    return ledger.summary


def test_gated_agent_never_violates_and_never_deadlocks() -> None:
    summary, invariants, temporal = _run_gps()

    assert summary.violations == 0
    assert summary.ruin_events == 0
    assert summary.deadlock_cycles == 0
    assert summary.max_stall_run <= summary.ticks
    assert summary.commits > 0
    assert summary.valid_final_state
    assert invariants.contains(temporal.x.vector)


def test_gated_agent_exercises_all_four_operators() -> None:
    summary, _, _ = _run_gps()
    assert set(summary.routing_counts) == {mode.value for mode in RoutingMode}


def test_gated_agent_bounds_its_own_stalls() -> None:
    summary, _, _ = _run_gps()
    assert summary.max_stall_run <= WATCHDOG_LIMIT
    assert summary.deadlock_cycles == 0


def test_baseline_ruins_and_deadlocks() -> None:
    summary = _run_baseline()
    assert summary.violations > 0
    assert summary.ruin_events > 0
    assert summary.deadlock_cycles > 0
    assert summary.max_stall_run > 3


def test_benchmark_is_deterministic() -> None:
    first, _, _ = _run_gps()
    second, _, _ = _run_gps()
    assert first == second

    base_first = _run_baseline()
    base_second = _run_baseline()
    assert base_first == base_second


def test_gate_is_consulted_every_active_cycle() -> None:
    summary, _, _ = _run_gps()
    assert summary.gate_sat + summary.gate_unsat == TICKS


def test_epsilon_accounting_is_conserved(
    sandbox: AtomicFlashLoanEvaluator, temporal: TemporalLayer
) -> None:
    for delta in [(1.0, 0.0, 0.0), (0.0, -40.0, 0.0), (900.0, 0.0, 0.0)]:
        before = sandbox.burned
        outcome = sandbox.probe(delta)
        assert sandbox.burned == pytest.approx(before + outcome.epsilon)


def test_bound_rejects_degenerate_intervals() -> None:
    with pytest.raises(ValidationError):
        Bound(lo=5.0, hi=1.0)


def test_model_rejects_arity_mismatch() -> None:
    with pytest.raises(ValidationError):
        InvariantModel(id="bad", domain=(Bound(lo=0.0, hi=1.0),), protected=(Bound(lo=0.0, hi=1.0),) * 2)
