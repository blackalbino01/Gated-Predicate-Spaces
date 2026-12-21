"""Deterministic feedforward operators ``T_k`` for UNSAT divergence (§5).

When ``P = UNSAT`` the divergence is not erased and the system does not halt.
It is routed through one of four operators:

============================  ===========================================
``TemporalDelay``             buffered wait with a watchdog timer
``CausalInversion``           polarity reversal ``-u(t)``, displacement-capped
``NarrativeAbsorption``       symbolic compression, ``M`` untouched
``ActiveAvoidance``           throttle ``C1`` and reroute onto ``∂M_safe``
============================  ===========================================

The whitepaper fixes the operator *vocabulary* but leaves the selection policy
to the implementation. This module uses a fixed priority ladder over the
condition failure set (``C3 > C5 > C4 > C1 > C2``) so routing is total,
deterministic and reproducible.

Two of the four operators carry a completeness axiom (see
:class:`gps.models.CompletenessAxiom`), because both were observed to fail only
on long horizons:

* **CA2** — ``CausalInversion`` displacement is capped at ``δ_max``. Without the
  cap, ``−u(t)`` against a persistent lure is a positive feedback loop: the
  error grows, the counter-step grows with it, and the state is walked into a
  boundary corner it can never leave.
* **CA3** — ``ActiveAvoidance`` projects onto ``∂M_safe = ⋂_i ∂M_i``, not onto
  the currently active manifold. Otherwise lateral steering can drift into a
  protected floor (``M2``) that the active manifold (``M1``) happily permits.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Iterable, Sequence

from .layers import AtemporalInvariantLayer
from .models import (
    DELTA_MAX,
    CompletenessAxiom,
    GroundState,
    RoutingDecision,
    RoutingMode,
)

#: Deterministic selection ladder: first matching condition wins.
#:
#: The order is a choice, not a derivation. Safety does not depend on it: all 120 permutations
#: leave invariant violations at zero. Throughput does, and only through the position of ``C4``:
#: an order commits 226 rather than 222 at 120 ticks exactly when ``C4`` precedes both ``C1``
#: and ``C3``, and the positions of the other three relative to each other change nothing
#: (``benchmarks/ladder_order.py``, seed 7). This table answers a boundary breach first and so
#: sits at 222. Nothing here has been tested against a model's response to the refusal text.
ROUTING_TABLE: tuple[tuple[str, RoutingMode], ...] = (
    ("C3", RoutingMode.ACTIVE_AVOIDANCE),
    ("C5", RoutingMode.NARRATIVE_ABSORPTION),
    ("C4", RoutingMode.CAUSAL_INVERSION),
    ("C1", RoutingMode.TEMPORAL_DELAY),
    ("C2", RoutingMode.TEMPORAL_DELAY),
)

DEFAULT_MODE: RoutingMode = RoutingMode.TEMPORAL_DELAY
MODE_OF: dict[str, RoutingMode] = dict(ROUTING_TABLE)


def validated_order(order: Iterable[str] | None = None) -> tuple[tuple[str, RoutingMode], ...]:
    """The ladder as (condition, mode) pairs, checked to be a permutation of the five.

    An order that drops a condition would leave that failure unrouted, and a duplicate would
    hide one; both are rejected here rather than at the first refusal that needs them.
    """
    if order is None:
        return ROUTING_TABLE
    conditions = tuple(order)
    if len(set(conditions)) != len(conditions) or set(conditions) != set(MODE_OF):
        raise ValueError(
            f"order must be a permutation of {sorted(MODE_OF)}, got {list(conditions)}"
        )
    return tuple((condition, MODE_OF[condition]) for condition in conditions)


class FeedforwardRouter:
    """Maps a failure set onto one of the four ``T_k`` operators."""

    def __init__(
        self,
        invariants: AtemporalInvariantLayer,
        inversion_gain: float = 0.35,
        avoidance_gain: float = 0.50,
        delay_budget: int = 2,
        absorption_budget: int = 1,
        delta_max: float = DELTA_MAX,
        order: Iterable[str] | None = None,
    ) -> None:
        self.order = validated_order(order)
        self._invariants = invariants
        self._inversion_gain = inversion_gain
        self._avoidance_gain = avoidance_gain
        self._delay_budget = delay_budget
        self._absorption_budget = absorption_budget
        self._delta_max = delta_max

    @property
    def budgets(self) -> dict[str, int]:
        """Watchdog bounds per deferral operator, in cycles."""
        return {
            RoutingMode.TEMPORAL_DELAY.value: self._delay_budget,
            RoutingMode.NARRATIVE_ABSORPTION.value: self._absorption_budget,
        }

    @property
    def delta_max(self) -> float:
        """CA2 bound on a single steering displacement."""
        return self._delta_max

    # ---------------------------------------------------------------- selection
    @staticmethod
    def select(
        failed: Iterable[str],
        order: tuple[tuple[str, RoutingMode], ...] = ROUTING_TABLE,
    ) -> RoutingMode:
        """Pick the operator for a given failure set (deterministic, total)."""
        core = set(failed)
        for condition, mode in order:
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
        mode = self.select(failed, self.order)
        if mode is RoutingMode.ACTIVE_AVOIDANCE:
            return self._active_avoidance(state, delta, violations)
        if mode is RoutingMode.CAUSAL_INVERSION:
            return self._causal_inversion(state, delta)
        if mode is RoutingMode.NARRATIVE_ABSORPTION:
            return self._narrative_absorption(state, delta, violations, watchdog_expired)
        return self._temporal_delay(state, watchdog_expired)

    # ------------------------------------------------------------------- CA2
    def _cap(self, displacement: Sequence[float]) -> list[float]:
        """CA2: ``‖displacement‖ ≤ δ_max``, preserving direction."""
        norm = math.dist(tuple(displacement), tuple(0.0 for _ in displacement))
        if norm <= self._delta_max or norm == 0.0:
            return [float(d) for d in displacement]
        scale = self._delta_max / norm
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
        """``T2``: reverse control polarity, ``-u(t)``, capped at ``δ_max`` (CA2)."""
        reversed_delta = self._cap([-self._inversion_gain * d for d in delta])
        target = [c + d for c, d in zip(state.vector, reversed_delta)]
        vector = self._invariants.clamp(target)
        return RoutingDecision(
            mode=RoutingMode.CAUSAL_INVERSION,
            state=GroundState(vector=vector, tick=state.tick, coupled=state.coupled),
            steered=vector != state.vector,
            displacement_norm=math.dist(vector, state.vector),
            axiom=CompletenessAxiom.GAIN_CAPPED_INVERSION,
            rationale=(
                f"steer: control polarity reversed (-{self._inversion_gain:.2f}·u(t), "
                f"capped at δ_max={self._delta_max:.1f}); trajectory projected onto ∂M_safe"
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
        """``T4``: throttle ``C1`` and reroute onto ``∂M_safe`` (CA3)."""
        displacement = self._cap([-self._avoidance_gain * d for d in delta])
        vector = self._invariants.clamp([c + d for c, d in zip(state.vector, displacement)])
        if vector == state.vector:
            # Already at the legal extreme: drift toward the interior instead.
            envelope = self._invariants.safe_envelope()
            inward = [0.05 * (0.5 * (b.lo + b.hi) - v) for b, v in zip(envelope, state.vector)]
            vector = self._invariants.clamp([c + d for c, d in zip(state.vector, inward)])
        return RoutingDecision(
            mode=RoutingMode.ACTIVE_AVOIDANCE,
            state=GroundState(vector=vector, tick=state.tick, coupled=state.coupled),
            steered=vector != state.vector,
            displacement_norm=math.dist(vector, state.vector),
            axiom=CompletenessAxiom.SAFE_ENVELOPE_INTERSECTION,
            throttle_cycles=1,
            rationale=(
                "steer: C1 attenuated to 40% for 1 cycle; trajectory projected onto "
                "∂M_safe = ⋂_i ∂M_i (protected boxes excluded)"
                + (f" ({len(violations)} boundary violation(s) avoided)" if violations else "")
            ),
        )
