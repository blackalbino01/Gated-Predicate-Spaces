"""Atomic flash-loan evaluator: the atomic boundary the paper requires.

A candidate transition is executed twice: first against an isolated in-memory
copy of the state with ``ẋ(t) = 0`` (the "off-chain symbolic simulation"), and
only if every post-condition holds is the result committed to the live state.
An UNSAT candidate is discarded with the invariant library untouched, charging
only the bounded probe fee ``ε``.

The class enforces the atomicity contract on itself: after a revert it verifies
that the live state and the manifold digests are bit-identical to their
pre-probe values, and raises :class:`AtomicityViolation` otherwise.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from .anchor import SnapshotAnchor
from .layers import AtemporalInvariantLayer, TemporalLayer
from .observation import Observation
from .models import GroundState, ProbeOutcome


class AtomicityViolation(RuntimeError):
    """Raised when a rolled-back probe leaves any trace on canonical state."""


class SandboxLedger(BaseModel):
    """Accounting for one evaluator instance."""

    model_config = ConfigDict(frozen=True)

    probes: int = 0
    commits: int = 0
    reverts: int = 0
    refused: int = 0
    burned: float = 0.0


class AtomicFlashLoanEvaluator:
    """Execute, verify and atomically commit candidate transitions."""

    def __init__(
        self,
        temporal: TemporalLayer,
        invariants: AtemporalInvariantLayer,
        fee_base: float = 0.5,
        fee_rate: float = 0.06,
        eps_cap: float = 12.0,
    ) -> None:
        self._temporal = temporal
        self._invariants = invariants
        self._fee_base = fee_base
        self._fee_rate = fee_rate
        self._eps_cap = eps_cap
        self._probes = 0
        self._commits = 0
        self._reverts = 0
        self._refused = 0
        self._burned = 0.0
        # Bounded history: any realistic rolling window fits inside this ring.
        self._charges: deque[tuple[int, float]] = deque(maxlen=8192)

    # ------------------------------------------------------------------ ledger
    @property
    def burned(self) -> float:
        """Total irreversible probe cost paid so far."""
        return self._burned

    @property
    def ledger(self) -> SandboxLedger:
        return SandboxLedger(
            probes=self._probes,
            commits=self._commits,
            reverts=self._reverts,
            refused=self._refused,
            burned=self._burned,
        )

    def rolling_burn(self, tick: int, window: int) -> float:
        """CA1: ε charged inside the rolling window ending at ``tick``.

        The budget replenishes: a charge older than ``window`` ticks stops
        counting against the allowance. This is what makes a long-horizon run
        sustainable instead of a guaranteed march toward exhaustion.
        """
        horizon = tick - window
        return sum(fee for charge_tick, fee in self._charges if charge_tick > horizon)

    def _charge(self, tick: int, fee: float) -> None:
        self._burned += fee
        self._charges.append((tick, fee))

    def fee(self, delta: Sequence[float]) -> float:
        """Probe cost ``ε``: a fixed base plus a term linear in step magnitude."""
        return self._fee_base + self._fee_rate * math.dist(tuple(delta), tuple(0.0 for _ in delta))

    def max_affordable_norm(self, fraction: float = 0.9) -> float:
        """Largest step magnitude whose fee still fits under ``ε_max``."""
        return max((self._eps_cap * fraction - self._fee_base) / self._fee_rate, 0.0)

    def shrink_to_affordable(self, delta: Sequence[float]) -> tuple[float, ...]:
        """Cap commitment gain: scale a step down until ``C4`` can hold.

        Safeguard 2 of the whitepaper — a bounded probe must stay cheap enough
        that the gate does not classify it as an existential threat to ``M``.
        """
        norm = math.dist(tuple(delta), tuple(0.0 for _ in delta))
        limit = self.max_affordable_norm()
        if norm <= limit or norm == 0.0:
            return tuple(float(d) for d in delta)
        scale = limit / norm
        return tuple(float(d) * scale for d in delta)

    # ------------------------------------------------------------------- probe
    def probe(
        self,
        delta: Sequence[float],
        tick: int = 0,
        anchor: SnapshotAnchor | None = None,
        world: Observation | None = None,
    ) -> ProbeOutcome:
        """Run one atomic candidate transition from the current live state.

        Supplying ``anchor`` and ``world`` makes C1 a comparison rather than an assumption: if the
        world is no longer the one the decision was computed from, the candidate is refused before
        the shadow copy is taken. Without them the probe behaves as it always has.
        """
        current = self._temporal.x
        if len(delta) != current.dim:
            raise ValueError("delta arity mismatch")

        if anchor is not None and world is not None and not anchor.describes(world):
            # C1 with evidence: the snapshot the decision read no longer describes the world.
            self._refused += 1
            return ProbeOutcome(
                committed=False,
                state=current,
                epsilon=0.0,
                reason="refused: C1, the world moved under the decision",
            )

        fee = self.fee(delta)
        if fee > self._eps_cap:
            # C4 would have blocked this before broadcast; never touch live state.
            self._refused += 1
            return ProbeOutcome(
                committed=False,
                state=current,
                epsilon=0.0,
                reason=f"refused: ε={fee:.2f} exceeds ε_max={self._eps_cap:.2f}",
            )

        self._probes += 1
        state_before = current
        digest_before = self._invariants.digest()

        # Off-chain symbolic simulation: a frozen copy, ẋ(t) = 0.
        shadow = current.moved(delta)
        violations = tuple(self._invariants.violations(shadow.vector))

        if violations:
            self._reverts += 1
            self._charge(tick, fee)
            self._assert_atomic(state_before, digest_before)
            return ProbeOutcome(
                committed=False,
                state=state_before,
                epsilon=fee,
                reason="post-condition violation: " + "; ".join(violations),
                violations=violations,
            )

        # SAT: commit atomically and move the relational pointer.
        self._temporal.commit(shadow)
        self._invariants.update(shadow.vector)
        self._commits += 1
        self._charge(tick, fee)
        return ProbeOutcome(
            committed=True,
            state=shadow,
            epsilon=fee,
            reason="post-conditions satisfied; committed atomically",
        )

    # -------------------------------------------------------------- invariants
    def _assert_atomic(self, state_before: GroundState, digest_before: str) -> None:
        """Post-revert check: zero invariant corruption, zero state drift."""
        if self._temporal.x.vector != state_before.vector:
            raise AtomicityViolation("live state drifted across a reverted probe")
        if self._invariants.digest() != digest_before:
            raise AtomicityViolation("manifold library mutated across a reverted probe")
