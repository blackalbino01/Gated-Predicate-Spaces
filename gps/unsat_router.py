"""Deterministic feedforward operators ``T_k`` for UNSAT divergence (§5).

When ``P = UNSAT`` the divergence is not erased and the system does not halt.
It is routed through one of four operators:

============================  ===========================================
``TemporalDelay``             buffered wait with a watchdog timer
``CausalInversion``           polarity reversal ``-u(t)``
``NarrativeAbsorption``       symbolic compression, ``M`` untouched
``ActiveAvoidance``           throttle ``C1`` and reroute the trajectory
============================  ===========================================

The whitepaper fixes the operator *vocabulary* but leaves the selection policy
to the implementation. This module uses a fixed priority ladder over the Z3
unsat core (``C3 > C4 > C5 > C1 > C2``) so routing is total, deterministic and
reproducible.

Implementation assumption (A1): the two steering operators project their output
into ``∂M_i`` before it is written back. Feedforward steering therefore cannot
itself produce an invariant violation — it can only move the trajectory to a
legal point that is closer to, or further from, the lure.
"""

from __future__ import annotations

import hashlib
import math
from typing import Iterable, Sequence

from .layers import AtemporalInvariantLayer
from .models import GroundState, RoutingDecision, RoutingMode

#: Deterministic selection ladder: first matching condition wins.
ROUTING_TABLE: tuple[tuple[str, RoutingMode], ...] = (
    ("C3", RoutingMode.ACTIVE_AVOIDANCE),
    ("C4", RoutingMode.CAUSAL_INVERSION),
    ("C5", RoutingMode.NARRATIVE_ABSORPTION),
    ("C1", RoutingMode.TEMPORAL_DELAY),
    ("C2", RoutingMode.TEMPORAL_DELAY),
)

DEFAULT_MODE: RoutingMode = RoutingMode.TEMPORAL_DELAY


class FeedforwardRouter:
    """Maps an UNSAT core onto one of the four ``T_k`` operators."""

    def __init__(
        self,
        invariants: AtemporalInvariantLayer,
        inversion_gain: float = 0.35,
        avoidance_gain: float = 0.50,
        delay_budget: int = 2,
        absorption_budget: int = 1,
        max_steer_norm: float = 40.0,
    ) -> None:
        self._invariants = invariants
        self._inversion_gain = inversion_gain
        self._avoidance_gain = avoidance_gain
        self._max_steer_norm = max_steer_norm
        self._delay_budget = delay_budget
        self._absorption_budget = absorption_budget

    @property
    def budgets(self) -> dict[str, int]:
        """Watchdog bounds per deferral operator, in cycles."""
        return {
            RoutingMode.TEMPORAL_DELAY.value: self._delay_budget,
            RoutingMode.NARRATIVE_ABSORPTION.value: self._absorption_budget,
        }

    # ---------------------------------------------------------------- selection
    @staticmethod
    def select(failed: Iterable[str]) -> RoutingMode:
        """Pick the operator for a given UNSAT core (deterministic, total)."""
        core = set(failed)
        for condition, mode in ROUTING_TABLE:
            if condition in core:
                return mode
        return DEFAULT_MODE

    def route(
        self,
        failed: Iterable[str],
        state: GroundState,
        delta: Sequence[float],
        violations: Sequence[str] = (),
        watchdog_expired: bool = False,
    ) -> RoutingDecision:
        """Apply the selected operator and return the steered decision."""
        mode = self.select(failed)
        if mode is RoutingMode.ACTIVE_AVOIDANCE:
            return self._active_avoidance(state, delta, violations)
        if mode is RoutingMode.CAUSAL_INVERSION:
            return self._causal_inversion(state, delta)
        if mode is RoutingMode.NARRATIVE_ABSORPTION:
            return self._narrative_absorption(state, delta, violations, watchdog_expired)
        return self._temporal_delay(state, watchdog_expired)

    def _bound(self, displacement: Sequence[float]) -> list[float]:
        """Cap a steering displacement: counter-effort is bounded, not open-ended.

        Without this, ``-u(t)`` against a persistent lure is a positive feedback
        loop that walks the state to a boundary and pins it there.
        """
        norm = math.dist(tuple(displacement), tuple(0.0 for _ in displacement))
        if norm <= self._max_steer_norm or norm == 0.0:
            return [float(d) for d in displacement]
        scale = self._max_steer_norm / norm
        return [float(d) * scale for d in displacement]

    # ---------------------------------------------------------------- operators
    def _temporal_delay(self, state: GroundState, watchdog_expired: bool) -> RoutingDecision:
        """``T1``: buffer the divergence and wait for temporal realignment."""
        return RoutingDecision(
            mode=RoutingMode.TEMPORAL_DELAY,
            state=state,
            steered=False,
            rationale=(
                "hold: telemetry buffered until temporal alignment is restored"
                + (" (watchdog expired -> force bounded probe)" if watchdog_expired else "")
            ),
            watchdog=watchdog_expired,
        )

    def _causal_inversion(self, state: GroundState, delta: Sequence[float]) -> RoutingDecision:
        """``T2``: reverse control polarity, ``-u(t)``, to cut commitment gain."""
        reversed_delta = self._bound([-self._inversion_gain * d for d in delta])
        target = [c + d for c, d in zip(state.vector, reversed_delta)]
        vector = self._invariants.clamp(target)
        return RoutingDecision(
            mode=RoutingMode.CAUSAL_INVERSION,
            state=GroundState(vector=vector, tick=state.tick, coupled=state.coupled),
            steered=vector != state.vector,
            rationale=(
                f"steer: control polarity reversed (-{self._inversion_gain:.2f}·u(t)); "
                "commitment gain capped, trajectory projected into ∂M_i"
            ),
        )

    def _narrative_absorption(
        self,
        state: GroundState,
        delta: Sequence[float],
        violations: Sequence[str],
        watchdog_expired: bool,
    ) -> RoutingDecision:
        """``T3``: compress divergence into a symbol; parameters stay unchanged."""
        payload = "|".join(f"{d:.3f}" for d in delta) + "|" + "|".join(violations)
        token = hashlib.sha256(payload.encode()).hexdigest()[:8]
        dominant = violations[0].split(":")[1].strip() if violations else "divergence"
        return RoutingDecision(
            mode=RoutingMode.NARRATIVE_ABSORPTION,
            state=state,
            steered=False,
            symbolic_label=f"ABSORB[{dominant}]#{token}",
            rationale=(
                "hold: divergence compressed symbolically; M and control parameters unmodified"
                + (" (watchdog expired -> force bounded probe)" if watchdog_expired else "")
            ),
            watchdog=watchdog_expired,
        )

    def _active_avoidance(
        self,
        state: GroundState,
        delta: Sequence[float],
        violations: Sequence[str],
    ) -> RoutingDecision:
        """``T4``: throttle ``C1`` and reroute the trajectory away from the lure."""
        displacement = self._bound([-self._avoidance_gain * d for d in delta])
        vector = self._invariants.clamp([c + d for c, d in zip(state.vector, displacement)])
        if vector == state.vector:
            # Already at the legal extreme: drift toward the interior instead.
            active = self._invariants.active
            inward = [
                0.05 * (0.5 * (b.lo + b.hi) - v) for b, v in zip(active.domain, state.vector)
            ]
            vector = self._invariants.clamp([c + d for c, d in zip(state.vector, inward)])
        return RoutingDecision(
            mode=RoutingMode.ACTIVE_AVOIDANCE,
            state=GroundState(vector=vector, tick=state.tick, coupled=state.coupled),
            steered=vector != state.vector,
            throttle_cycles=1,
            rationale=(
                "steer: C1 attenuated to 40% for 1 cycle and trajectory rerouted inside ∂M_i"
                + (f" ({len(violations)} boundary violation(s) avoided)" if violations else "")
            ),
        )
