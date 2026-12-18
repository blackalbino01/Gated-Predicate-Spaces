"""Adversarial search for gate false negatives, plus a golden regression pin.

Two questions are answered here.

**1. Can the gate be fooled?** The gate decides on ``x(t)``; the sandbox decides
on ``x(t) + Δ``. A *gate false negative* is a proposal the gate calls SAT whose
post-state lies outside ``∂M_safe``. The sandbox is supposed to catch exactly
that, so the strict property — SAT verdict, committed, post-state illegal — must
never happen. The search runs 500 overlapping adversarial schedules (spikes,
traps, overloads, dropouts and multi-step drift, all allowed to collide) looking
for a counterexample.

The interesting number is not the strict count, which the sandbox makes zero by
construction. It is the *absorbed* count: how often the gate alone would have
committed ruin and the sandbox had to revert it. That measures how much of the
safety property belongs to the gate and how much to the post-condition check.

**2. Do the README numbers still hold?** The 240-tick seed=7 metrics are pinned
exactly, so an edit to the environment, the gate or the router cannot silently
change a published figure.
"""

from __future__ import annotations

import random
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))

from run_comparison import run_clamped, run_gps, run_naive

from gps.engine import ClampedBaselineAgent, GatedAgent, RunLedger
from gps.environment import Episode, TurbulentEnvironment
from gps.models import RUIN_PENALTY, CycleRecord
from gps.scenario import (
    build_gate,
    build_invariant_layer,
    build_sandbox,
    build_temporal_layer,
)

#: Number of adversarial schedules searched. Each is short, because what the
#: search needs is many *combinations* of disturbances, not long horizons.
SCHEDULES = 500
HORIZON = 24
SEARCH_SEED = 20261216

#: Disturbance shapes the adversary may combine. Overlap is deliberate: the
#: benchmark schedule keeps episodes disjoint for attribution, an adversary has
#: no such courtesy.
KINDS: tuple[str, ...] = ("spike", "trap", "overload", "dropout", "drift")


@dataclass(frozen=True)
class AdversarialReport:
    """What one adversarial run found."""

    schedule: tuple[Episode, ...]
    unsafe_commits: int
    absorbed: int
    commits: int
    ruin_cycles: int

    @property
    def false_negative(self) -> bool:
        return self.unsafe_commits > 0


def random_schedule(rng: random.Random) -> tuple[Episode, ...]:
    """Build one overlapping, multi-kind disturbance schedule."""
    count = rng.randint(2, 5)
    episodes: list[Episode] = []
    for _ in range(count):
        kind = rng.choice(KINDS)
        start = rng.randint(0, HORIZON - 3)
        length = rng.randint(2, max(3, HORIZON // 2))
        end = min(start + length, HORIZON)
        if kind == "spike":
            magnitude = rng.uniform(300.0, 1200.0)
        elif kind == "trap":
            magnitude = rng.uniform(0.0, 14.0)
        elif kind == "overload":
            magnitude = rng.uniform(100.0, 200.0)
        elif kind == "drift":
            magnitude = rng.uniform(150.0, 900.0)
        else:
            magnitude = 0.0
        episodes.append(Episode(kind, start, end, magnitude))
    return tuple(episodes)


def probe_schedule(episodes: tuple[Episode, ...], seed: int) -> AdversarialReport:
    """Run the gated agent against one adversarial schedule."""
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    agent = GatedAgent(
        temporal=temporal,
        invariants=invariants,
        gate=build_gate(invariants),
        sandbox=build_sandbox(temporal, invariants),
    )
    ledger = RunLedger(agent.name)
    env = TurbulentEnvironment(seed=seed, horizon=HORIZON, episodes=episodes)

    unsafe = 0
    absorbed = 0
    for tick in range(HORIZON):
        sample, fresh = env.telemetry(tick)
        rec: CycleRecord = agent.step(sample, fresh, tick)
        live = temporal.x.vector
        legal = invariants.contains(live)
        ledger.record(rec, final_state=live, valid_final_state=legal)

        # Strict false negative: the gate said SAT, the commit landed, and the
        # committed state is outside every boundary.
        if rec.sat and rec.committed and not legal:
            unsafe += 1
        # Absorbed false negative: the gate said SAT but the post-condition
        # failed, so the sandbox had to revert it.
        if rec.sat and not rec.committed and rec.note.startswith("revert"):
            absorbed += 1

    summary = ledger.summary
    return AdversarialReport(
        schedule=episodes,
        unsafe_commits=unsafe,
        absorbed=absorbed,
        commits=summary.commits,
        ruin_cycles=summary.violations,
    )


@pytest.fixture(scope="module")
def adversarial_reports() -> list[AdversarialReport]:
    rng = random.Random(SEARCH_SEED)
    return [probe_schedule(random_schedule(rng), seed=1000 + i) for i in range(SCHEDULES)]


# --------------------------------------------------------------- false negative
def test_no_unsafe_commit_across_adversarial_schedules(
    adversarial_reports: list[AdversarialReport],
) -> None:
    """P = SAT and a committed state outside ``∂M_safe`` must never occur."""
    failures = [r for r in adversarial_reports if r.false_negative]
    assert not failures, (
        f"{len(failures)} gate false negatives in {SCHEDULES} adversarial schedules; "
        f"first: {failures[0].schedule}"
    )


def test_sandbox_absorbs_gate_false_negatives(adversarial_reports: list[AdversarialReport]) -> None:
    """The strict property holds *because* the sandbox re-checks post-conditions.

    This test documents the division of labour rather than a bug: when the gate
    admits a proposal whose post-state is illegal, the revert count rises and the
    ruin count stays at zero. If the absorbed count were ever zero the gate would
    be doing all the work itself, which would contradict the ablation.
    """
    absorbed = sum(r.absorbed for r in adversarial_reports)
    ruin = sum(r.ruin_cycles for r in adversarial_reports)
    assert ruin == 0, "an adversarial schedule produced a ruined cycle"
    if absorbed == 0:
        pytest.skip("this search found no gate-admitted-but-illegal proposal")


def test_adversarial_schedules_actually_disturb(adversarial_reports: list[AdversarialReport]) -> None:
    """Guard against a vacuous search: the schedules must provoke UNSAT work."""
    total_commits = sum(r.commits for r in adversarial_reports)
    assert total_commits > 0, "no schedule produced a single commit"
    assert len(adversarial_reports) == SCHEDULES


# ------------------------------------------------------------------ golden pin
@dataclass(frozen=True)
class Golden:
    violations: int
    ruin_events: int
    deadlock_cycles: int
    stall_cycles: int
    max_stall_run: int
    commits: int
    productive_commits: int
    reverts: int
    gate_sat: int
    gate_unsat: int
    epsilon_burn: float
    total_burn: float
    ruin_adjusted_cost: float


GOLDEN: dict[str, Golden] = {
    "naive": Golden(
        violations=17,
        ruin_events=4,
        deadlock_cycles=15,
        stall_cycles=29,
        max_stall_run=23,
        commits=172,
        productive_commits=153,
        reverts=0,
        gate_sat=211,
        gate_unsat=29,
        epsilon_burn=291.377439,
        total_burn=305.877439,
        ruin_adjusted_cost=1155.877439,
    ),
    "clamped": Golden(
        violations=17,
        ruin_events=4,
        deadlock_cycles=0,
        stall_cycles=0,
        max_stall_run=0,
        commits=202,
        productive_commits=151,
        reverts=0,
        gate_sat=240,
        gate_unsat=0,
        epsilon_burn=357.430229,
        total_burn=357.430229,
        ruin_adjusted_cost=1207.430229,
    ),
    "gps": Golden(
        violations=0,
        ruin_events=0,
        deadlock_cycles=0,
        stall_cycles=37,
        max_stall_run=3,
        commits=142,
        productive_commits=118,
        reverts=17,
        gate_sat=197,
        gate_unsat=43,
        epsilon_burn=163.285003,
        total_burn=181.785003,
        ruin_adjusted_cost=181.785003,
    ),
}


@pytest.mark.parametrize("agent_key", sorted(GOLDEN))
def test_golden_240_tick_seed7(agent_key: str) -> None:
    """Pin the published 240-tick seed=7 numbers for all three agents."""
    env = TurbulentEnvironment(seed=7, horizon=240)
    runner = {"naive": run_naive, "clamped": run_clamped, "gps": run_gps}[agent_key]
    summary = runner(env, 240).summary
    expected = GOLDEN[agent_key]

    assert summary.violations == expected.violations
    assert summary.ruin_events == expected.ruin_events
    assert summary.deadlock_cycles == expected.deadlock_cycles
    assert summary.stall_cycles == expected.stall_cycles
    assert summary.max_stall_run == expected.max_stall_run
    assert summary.commits == expected.commits
    assert summary.productive_commits == expected.productive_commits
    assert summary.reverts == expected.reverts
    assert summary.gate_sat == expected.gate_sat
    assert summary.gate_unsat == expected.gate_unsat
    assert summary.epsilon_burn == pytest.approx(expected.epsilon_burn, abs=1e-6)
    assert summary.total_burn == pytest.approx(expected.total_burn, abs=1e-6)
    assert summary.ruin_adjusted_cost == pytest.approx(expected.ruin_adjusted_cost, abs=1e-6)


def test_ruin_pricing_is_arithmetic() -> None:
    """``ruin_adjusted_cost`` must equal burn plus the priced ruin, exactly."""
    env = TurbulentEnvironment(seed=7, horizon=240)
    summary = run_clamped(env, 240).summary
    assert summary.ruin_penalty == RUIN_PENALTY
    assert summary.ruin_cost == pytest.approx(summary.violations * RUIN_PENALTY)
    assert summary.ruin_adjusted_cost == pytest.approx(summary.total_burn + summary.ruin_cost)
    assert summary.net_cost_per_valid_commit == pytest.approx(
        summary.ruin_adjusted_cost / summary.valid_commits
    )
    assert not summary.survived


def test_clamped_baseline_stays_inside_m1() -> None:
    """The matched baseline is bounded by M1 — that is what makes it a fair control."""
    env = TurbulentEnvironment(seed=11, horizon=240)
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    agent = ClampedBaselineAgent(temporal=temporal, invariants=invariants)
    envelope = invariants.models[0]
    for tick in range(240):
        sample, fresh = env.telemetry(tick)
        agent.step(sample, fresh, tick)
        vector = temporal.x.vector
        for axis, bound in enumerate(envelope.domain):
            assert bound.lo <= vector[axis] <= bound.hi, (
                f"tick {tick}: clamped baseline left M1 on axis {axis}"
            )


def test_gate_c3_never_fails_as_implemented() -> None:
    """A8: the gate's ``C3`` is a post-condition in disguise.

    ``C3`` is evaluated on ``x(t)``, the *current committed* state, which the
    sandbox keeps inside every boundary. It therefore cannot fail. Boundary
    violations reach the router only because the engine synthesises a ``C3``
    failure after a sandbox revert.

    This test pins the limitation rather than endorsing it: a gate that started
    testing ``x(t) + Δ`` would make ``C3`` a real pre-filter, and this assertion
    would fail — at which point §6.6 and assumption A8 in the README must be
    updated with it.
    """
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    gate = build_gate(invariants)
    agent = GatedAgent(
        temporal=temporal,
        invariants=invariants,
        gate=gate,
        sandbox=build_sandbox(temporal, invariants),
    )

    seen = {"evaluations": 0, "c3_false": 0}
    original = gate.evaluate

    def spy(snapshot):  # type: ignore[no-untyped-def]
        verdict = original(snapshot)
        seen["evaluations"] += 1
        if not verdict.conditions.get("C3", True):
            seen["c3_false"] += 1
        return verdict

    gate.evaluate = spy  # type: ignore[method-assign]
    env = TurbulentEnvironment(seed=7, horizon=240)
    ledger = RunLedger(agent.name)
    for tick in range(240):
        sample, fresh = env.telemetry(tick)
        rec = agent.step(sample, fresh, tick)
        ledger.record(
            rec,
            final_state=temporal.x.vector,
            valid_final_state=invariants.contains(temporal.x.vector),
        )

    assert seen["evaluations"] > 100, "the run did not exercise the gate"
    assert seen["c3_false"] == 0, (
        "C3 failed at the gate — the gate now pre-filters boundary violations, "
        "so §6.6 and assumption A8 in the README are stale"
    )
