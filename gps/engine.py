"""The three control loops compared by the benchmark.

:class:`GatedAgent` is the full GPS loop of the whitepaper::

    observe -> P(x) --SAT--> sandbox.probe -> atomic commit
                     --UNSAT-> T_k steering -> (bounded) retry

:class:`NaiveBaselineAgent` is the first control: a classical blocking
``IF-TRUE`` gate with no atomic evaluation boundary. It validates the *candidate
state against the outer envelope only*, then writes it directly to the live
state. It has no freshness check (``C1``), no velocity check (``C2``), no
protected-state check, no bounded cost check (``C4``), no speculative probe
permission (``C5``) and no UNSAT routing at all — when the envelope check fails
it enters ``WHILE P(x) == False: WAIT`` with no watchdog.

:class:`ClampedBaselineAgent` is the *matched-capability* control, and the one
that makes the comparison honest. It knows the outer envelope ``M1``, it clamps
every step into it, and it enforces a fixed per-step budget — so it never leaves
``M1`` and never overruns a cost ceiling. What it lacks is exactly the three
things the gated loop adds: the ``M2`` protected-state intersection, the
five-condition pre-check, and ``T_k`` feedforward routing. If the gate earns its
complexity, it has to beat *this*, not just the blocking baseline.

Neither baseline is a strawman: both never write a state outside ``M1``.
Everything they get wrong follows from what they do not model.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from .gate import CONDITION_NAMES, DeductiveRoutingGate, GateSnapshot
from .layers import AtemporalInvariantLayer, TemporalLayer
from .models import (
    RUIN_PENALTY,
    CycleRecord,
    GroundState,
    LedgerSummary,
    RoutingMode,
    Vector,
)
from .sandbox import AtomicFlashLoanEvaluator
from .unsat_router import FeedforwardRouter

#: Opportunity cost of one stalled cycle (time, attention, metabolic energy).
DEFAULT_IDLE_COST: float = 0.5

#: A stall run longer than this counts as deadlock rather than bounded deferral.
#:
#: The gated loop's own defer budget is 3 cycles, but a velocity episode (``C2``
#: unsatisfied because ``v_env > v_sys``) is a genuine incapacity that no watchdog
#: can override — the system has to let reality slow down. The limit therefore
#: allows a deferral window plus a short velocity episode before calling it
#: deadlock, while still flagging the baseline's open-ended waits.
WATCHDOG_LIMIT: int = 8


def pursuit_delta(
    current: Sequence[float], target: Sequence[float], gain: float, deadband: float
) -> Vector:
    """Proportional pursuit controller: ``u(t) = gain · (target − current)``."""
    if math.dist(current, target) <= deadband:
        return tuple(0.0 for _ in current)
    return tuple(gain * (t - c) for c, t in zip(current, target))


class GatedAgent:
    """GPS loop: five-condition gate, atomic sandbox, feedforward UNSAT routing."""

    name = "GPS Gated Agent"

    def __init__(
        self,
        temporal: TemporalLayer,
        invariants: AtemporalInvariantLayer,
        gate: DeductiveRoutingGate,
        sandbox: AtomicFlashLoanEvaluator,
        router: FeedforwardRouter | None = None,
        gain: float = 0.45,
        deadband: float = 6.0,
        certainty_lock_after: int = 2,
        productive_tolerance: float = 25.0,
    ) -> None:
        self.temporal = temporal
        self.invariants = invariants
        self.gate = gate
        self.sandbox = sandbox
        self.router = router or FeedforwardRouter(invariants)
        self._gain = gain
        self._deadband = deadband
        self._certainty_lock_after = certainty_lock_after
        self._productive_tolerance = productive_tolerance

        self._watchdog_budget = sum(self.router.budgets.values())
        self._throttle_until: int = -1
        self._consecutive_unsat: int = 0
        self._no_commit_run: int = 0
        self._force_probe: bool = False
        self._lock_until: int = -1
        self._throttle_gain: float = 1.0
        self._gain_scale: float = 1.0

    # -------------------------------------------------------------------- step
    def step(self, telemetry: Sequence[float], fresh: bool, tick: int) -> CycleRecord:
        """Run one gate → probe → route cycle at ``tick``."""
        try:
            return self._step(telemetry, fresh, tick)
        finally:
            self.temporal.end_cycle()

    def _step(self, telemetry: Sequence[float], fresh: bool, tick: int) -> CycleRecord:
        coupled = fresh
        self.temporal.observe(telemetry, tick, coupled=coupled)

        current = self.temporal.x
        v_env = self.temporal.v_env
        v_sys = self.temporal.v_sys
        # A throttled channel is *degraded*, not blind: the loop keeps running on
        # attenuated telemetry instead of freezing (that is ActiveAvoidance's point).
        # ``_gain_scale`` is safeguard 2 in adaptive form: cost pressure shrinks the
        # proposal instead of being absorbed by ever-larger counter-effort.
        gain = self._gain * self._gain_scale
        gain *= self._throttle_gain if tick <= self._throttle_until else 1.0
        delta = pursuit_delta(current.vector, telemetry, gain, self._deadband)

        if not any(delta):
            self.temporal.record_routing_ops(1)
            return CycleRecord(
                tick=tick,
                v_env=v_env,
                v_sys=v_sys,
                proposed_delta=delta,
                epsilon=0.0,
                sat=True,
                committed=False,
                note="idle: within deadband, no probe required",
            )

        epsilon = self.sandbox.fee(delta)
        forced = self._force_probe
        if forced:
            # Safeguard 2: cap commitment gain so the forced probe stays affordable.
            delta = self.sandbox.shrink_to_affordable(delta)
            epsilon = self.sandbox.fee(delta)
        # C5: repeated failure to commit re-arms a *bounded* certainty lock, which
        # spends exactly one cycle on symbolic consolidation before reality resumes.
        if self._consecutive_unsat >= self._certainty_lock_after and tick >= self._lock_until:
            self._lock_until = tick + 1
            self._consecutive_unsat = 0
        probe_permitted = forced or tick >= self._lock_until

        # Safeguard 3: an expired simulation watchdog defaults to a bounded ground
        # probe, overriding C1 (staleness) and C5 (certainty lock) — never C3/C4.
        # C3 is a pre-condition on the *transition*: the gate is asked about
        # x(t) + Δ_pred, so an illegal post-state is refused before the probe fee
        # is spent rather than after the sandbox reverts it.
        snapshot = GateSnapshot(
            vector=current.vector,
            predicted=tuple(c + d for c, d in zip(current.vector, delta)),
            v_env=v_env,
            v_sys=v_sys,
            epsilon=epsilon,
            age=0.0 if forced else self.temporal.sample_age(tick),
            coupled=True if forced else coupled,
            probe_permitted=probe_permitted,
            burned=self.sandbox.burned,
            rolling_burn=self.sandbox.rolling_burn(tick, self.gate.config.eps_window),
        )
        self.temporal.record_routing_ops(len(CONDITION_NAMES) + 1)
        verdict = self.gate.evaluate(snapshot)
        self._force_probe = False

        if verdict.sat:
            outcome = self.sandbox.probe(delta, tick)
            self.temporal.record_routing_ops(2)
            if outcome.committed:
                self._consecutive_unsat = 0
                self._no_commit_run = 0
                self._gain_scale = 1.0
                return CycleRecord(
                    tick=tick,
                    v_env=v_env,
                    v_sys=v_sys,
                    proposed_delta=delta,
                    epsilon=outcome.epsilon,
                    sat=True,
                    committed=True,
                    productive=outcome.state.is_close(telemetry, self._productive_tolerance),
                    note="SAT commit (atomic, post-conditions verified)",
                )
            self._consecutive_unsat += 1
            return self._route(
                tick=tick,
                v_env=v_env,
                v_sys=v_sys,
                delta=delta,
                epsilon=outcome.epsilon,
                sat=True,
                failed=("C3",),
                violations=outcome.violations,
                note=f"revert: {outcome.reason}",
                forced=forced,
            )

        self._consecutive_unsat += 1
        return self._route(
            tick=tick,
            v_env=v_env,
            v_sys=v_sys,
            delta=delta,
            epsilon=0.0,
            sat=False,
            failed=verdict.failed,
            violations=(),
            note=verdict.explain(),
            forced=forced,
        )

    # ------------------------------------------------------------------- route
    def _route(
        self,
        *,
        tick: int,
        v_env: float,
        v_sys: float,
        delta: Sequence[float],
        epsilon: float,
        sat: bool,
        failed: Sequence[str],
        violations: Sequence[str],
        note: str,
        forced: bool = False,
    ) -> CycleRecord:
        """Apply the feedforward operator selected by the UNSAT core."""
        watchdog_expired = self._no_commit_run >= self._watchdog_budget
        decision = self.router.route(
            failed=failed,
            state=self.temporal.x,
            delta=delta,
            violations=violations,
            watchdog_expired=watchdog_expired,
        )
        if decision.steered:
            self.temporal.commit(decision.state)

        # The watchdog counts cycles *without a commit*, not cycles without
        # movement: steering that never resolves the divergence is still a stall.
        # A forced cycle re-arms the window so the safeguard keeps firing.
        if forced:
            self._no_commit_run = 0
        else:
            self._no_commit_run += 1

        if "C4" in set(failed):
            # Safeguard 2 (cap commitment gain): a step the budget cannot afford is
            # retried smaller, never escalated.
            self._gain_scale = max(self._gain_scale * 0.5, 0.05)

        if decision.throttle_cycles:
            self._throttle_until = tick + decision.throttle_cycles
            self._throttle_gain = 0.4
        if self._no_commit_run >= self._watchdog_budget:
            self._force_probe = True

        return CycleRecord(
            tick=tick,
            v_env=v_env,
            v_sys=v_sys,
            proposed_delta=tuple(delta),
            epsilon=epsilon,
            sat=sat,
            committed=False,
            mode=decision.mode,
            stalled=not decision.steered,
            note=f"{note} -> {decision.mode.value}: {decision.rationale}",
        )


class NaiveBaselineAgent:
    """Blocking ``IF-TRUE`` gate: no sandbox, no routing, no watchdog."""

    name = "Naive Baseline (blocking)"

    def __init__(
        self,
        temporal: TemporalLayer,
        invariants: AtemporalInvariantLayer,
        gain: float = 0.45,
        deadband: float = 6.0,
        fee_base: float = 0.5,
        fee_rate: float = 0.06,
        productive_tolerance: float = 25.0,
    ) -> None:
        self.temporal = temporal
        self.invariants = invariants
        self._gain = gain
        self._deadband = deadband
        self._fee_base = fee_base
        self._fee_rate = fee_rate
        self._productive_tolerance = productive_tolerance
        self._envelope = invariants.models[0]

    def _fee(self, delta: Sequence[float]) -> float:
        return self._fee_base + self._fee_rate * math.dist(tuple(delta), tuple(0.0 for _ in delta))

    def step(self, telemetry: Sequence[float], fresh: bool, tick: int) -> CycleRecord:
        self.temporal.observe(telemetry, tick, coupled=fresh)
        self.temporal.record_routing_ops(1)

        current = self.temporal.x
        v_env = self.temporal.v_env
        v_sys = self.temporal.v_sys
        delta = pursuit_delta(current.vector, telemetry, self._gain, self._deadband)

        if not any(delta):
            return CycleRecord(
                tick=tick,
                v_env=v_env,
                v_sys=v_sys,
                proposed_delta=delta,
                epsilon=0.0,
                sat=True,
                committed=False,
                note="idle: within deadband",
            )

        candidate: GroundState = current.moved(delta)

        if not self._envelope.contains(candidate.vector):
            # IF-TRUE gate blocks; no routing, no watchdog, no bounded probe.
            return CycleRecord(
                tick=tick,
                v_env=v_env,
                v_sys=v_sys,
                proposed_delta=delta,
                epsilon=0.0,
                sat=False,
                committed=False,
                stalled=True,
                note="open-loop WAIT: envelope check failed, no UNSAT routing",
            )

        # Commit without post-condition verification and without any atomic boundary.
        self.temporal.commit(candidate)
        fee = self._fee(delta)
        violations = self.invariants.violations(candidate.vector)
        return CycleRecord(
            tick=tick,
            v_env=v_env,
            v_sys=v_sys,
            proposed_delta=delta,
            epsilon=fee,
            sat=True,
            committed=True,
            productive=candidate.is_close(telemetry, self._productive_tolerance),
            violation="; ".join(violations) if violations else None,
            note="unchecked live commit" if not violations else "unchecked live commit INTO INVARIANT",
        )


class ClampedBaselineAgent:
    """Matched-capability control: envelope clamp + fixed budget, no gate.

    This is the comparison that matters. The agent knows ``M1``, projects every
    step into it, and never spends more than ``per_step_budget`` ε on a probe —
    the same information and the same cost ceiling the gated loop has. It simply
    has no ``M2`` protected-state intersection, no five-condition conjunction,
    and no feedforward routing.

    Whatever the gated loop achieves beyond this agent is attributable to those
    three mechanisms and nothing else.
    """

    name = "Clamped-Budget Baseline"

    def __init__(
        self,
        temporal: TemporalLayer,
        invariants: AtemporalInvariantLayer,
        gain: float = 0.45,
        deadband: float = 6.0,
        per_step_budget: float = 12.0,
        fee_base: float = 0.5,
        fee_rate: float = 0.06,
        productive_tolerance: float = 25.0,
    ) -> None:
        self.temporal = temporal
        self.invariants = invariants
        self._gain = gain
        self._deadband = deadband
        self._per_step_budget = per_step_budget
        self._fee_base = fee_base
        self._fee_rate = fee_rate
        self._productive_tolerance = productive_tolerance
        # M1 only: the protected sub-box of M2 is not modelled here at all.
        self._envelope = invariants.models[0]

    def _fee(self, delta: Sequence[float]) -> float:
        return self._fee_base + self._fee_rate * math.dist(tuple(delta), tuple(0.0 for _ in delta))

    def _fit_budget(self, delta: Vector) -> Vector:
        """Fixed per-step budget: shrink the step until it fits, never block."""
        norm = math.dist(delta, tuple(0.0 for _ in delta))
        fee = self._fee_base + self._fee_rate * norm
        if fee <= self._per_step_budget or norm == 0.0:
            return delta
        headroom = max(self._per_step_budget - self._fee_base, 0.0)
        scale = headroom / (self._fee_rate * norm)
        return tuple(d * scale for d in delta)

    def step(self, telemetry: Sequence[float], fresh: bool, tick: int) -> CycleRecord:
        self.temporal.observe(telemetry, tick, coupled=fresh)
        self.temporal.record_routing_ops(1)

        current = self.temporal.x
        v_env = self.temporal.v_env
        v_sys = self.temporal.v_sys
        delta = pursuit_delta(current.vector, telemetry, self._gain, self._deadband)

        if not any(delta):
            return CycleRecord(
                tick=tick,
                v_env=v_env,
                v_sys=v_sys,
                proposed_delta=delta,
                epsilon=0.0,
                sat=True,
                committed=False,
                note="idle: within deadband",
            )

        delta = self._fit_budget(delta)
        candidate = current.moved(delta)
        vector = self._envelope.clamp(candidate.vector)
        if vector == current.vector:
            return CycleRecord(
                tick=tick,
                v_env=v_env,
                v_sys=v_sys,
                proposed_delta=delta,
                epsilon=0.0,
                sat=True,
                committed=False,
                note="idle: clamp produced no movement",
            )

        state = GroundState(vector=vector, tick=tick, coupled=fresh)
        self.temporal.commit(state)
        fee = self._fee(delta)
        violations = self.invariants.violations(vector)
        return CycleRecord(
            tick=tick,
            v_env=v_env,
            v_sys=v_sys,
            proposed_delta=delta,
            epsilon=fee,
            sat=True,
            committed=True,
            productive=state.is_close(telemetry, self._productive_tolerance),
            violation="; ".join(violations) if violations else None,
            note="clamped commit into M1" if not violations else "clamped commit INTO PROTECTED STATE",
        )


#: Backwards-compatible name for the blocking baseline.
BaselineAgent = NaiveBaselineAgent


class RunLedger:
    """Accumulates :class:`CycleRecord` instances into a :class:`LedgerSummary`."""

    def __init__(
        self,
        agent: str,
        idle_cost: float = DEFAULT_IDLE_COST,
        watchdog_limit: int = WATCHDOG_LIMIT,
        ruin_penalty: float = RUIN_PENALTY,
    ) -> None:
        self._summary = LedgerSummary(agent=agent, ruin_penalty=ruin_penalty)
        self._idle_cost = idle_cost
        self._watchdog_limit = watchdog_limit
        self._stall_run = 0
        self._was_valid = True

    @property
    def summary(self) -> LedgerSummary:
        return self._summary

    def record(self, rec: CycleRecord, *, final_state: Vector, valid_final_state: bool) -> None:
        s = self._summary
        s.ticks += 1
        s.epsilon_burn += rec.epsilon
        s.gate_sat += int(rec.sat)
        s.gate_unsat += int(not rec.sat)
        if rec.committed:
            s.commits += 1
            s.productive_commits += int(rec.productive)
        if rec.sat and not rec.committed and rec.epsilon > 0.0:
            s.reverts += 1
        if rec.mode is not None:
            key = rec.mode.value
            s.routing_counts[key] = s.routing_counts.get(key, 0) + 1

        if rec.violation:
            s.violations += 1
            if self._was_valid:
                s.ruin_events += 1
            self._was_valid = False
        else:
            self._was_valid = True

        if rec.stalled:
            s.stall_cycles += 1
            s.idle_burn += self._idle_cost
            self._stall_run += 1
            s.max_stall_run = max(s.max_stall_run, self._stall_run)
            if self._stall_run > self._watchdog_limit:
                s.deadlock_cycles += 1
        else:
            self._stall_run = 0

        s.final_state = final_state
        s.valid_final_state = valid_final_state
        s.survival_ticks = s.ticks

    def routing_histogram(self) -> dict[str, int]:
        return {mode.value: self._summary.routing_counts.get(mode.value, 0) for mode in RoutingMode}
