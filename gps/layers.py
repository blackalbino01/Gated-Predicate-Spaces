"""The two-layer state space: temporal ``G × V`` and atemporal ``M``.

Section 2 of the whitepaper splits the architecture in two:

* :class:`TemporalLayer` — the live, continuously sampled side. It holds the
  committed ground state ``x(t) ∈ G``, measures the exogenous environmental
  velocity ``v_env = ‖ẋ(t)‖`` from successive telemetry samples, and measures
  the internal routing velocity ``v_sys`` as predicate evaluations per tick.
* :class:`AtemporalInvariantLayer` — the frozen side. It holds manifolds
  ``M_i`` whose content never changes (``∂M_i/∂t = 0``). The only permitted
  write is a *relational pointer* update ``U(M, x(t))``: the active index moves,
  the manifolds do not.
"""

from __future__ import annotations

import hashlib
import math
from collections import deque
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from .models import (
    V_SYS_MIN,
    Bound,
    GroundState,
    InvariantModel,
    Vector,
    _freeze,
)


class PointerUpdate(BaseModel):
    """Outcome of a non-destructive relational update ``U(M, x(t))``."""

    model_config = ConfigDict(frozen=True)

    active_id: str
    previous_id: str
    expanded: bool = False
    added_model_id: str | None = None
    digest_before: str = ""
    digest_after: str = ""

    @property
    def models_unchanged(self) -> bool:
        """True when pre-existing manifolds were left byte-identical."""
        return self.added_model_id is None and self.digest_before == self.digest_after


class TemporalLayer:
    """``G × V``: the live ground state, environmental velocity and routing velocity.

    ``x`` is the *committed* ground state — the only value an atomic commit may
    overwrite. Telemetry is observed separately and never writes ``x`` directly;
    that separation is what makes the flash-loan rollback meaningful.
    """

    def __init__(
        self,
        x0: Sequence[float],
        window: int = 6,
        v_sys_floor: float = V_SYS_MIN,
    ) -> None:
        self._x: GroundState = GroundState(vector=_freeze(x0), tick=0, coupled=True)
        self._telemetry: deque[tuple[int, Vector]] = deque(maxlen=window)
        self._last_fresh_tick: int = 0
        self._v_sys_floor: float = v_sys_floor
        self._v_sys_hwm: float = v_sys_floor
        self._cycle_ops: float = 0.0

    # ------------------------------------------------------------------ state
    @property
    def x(self) -> GroundState:
        """The committed ground state ``x(t)``."""
        return self._x

    def commit(self, state: GroundState) -> None:
        """Overwrite the live state. Only the sandbox may call this."""
        self._x = state

    # -------------------------------------------------------------- telemetry
    def observe(self, telemetry: Sequence[float], tick: int, coupled: bool = True) -> GroundState:
        """Record one telemetry sample and return the gated view of it.

        A decoupled sample (``coupled=False``) is *still recorded* for velocity
        accounting but does not refresh the freshness clock, which is exactly how
        ``C1`` (sensory coupling) detects a throttled or starved channel.
        """
        vector = _freeze(telemetry)
        self._telemetry.append((tick, vector))
        if coupled:
            self._last_fresh_tick = tick
        return GroundState(vector=vector, tick=tick, coupled=coupled)

    def sample_age(self, tick: int) -> float:
        """Ticks elapsed since the last fresh (coupled) sample."""
        return float(tick - self._last_fresh_tick)

    @property
    def v_env(self) -> float:
        """``‖ẋ(t)‖`` estimated from the two most recent telemetry samples."""
        if len(self._telemetry) < 2:
            return 0.0
        (t0, x0), (t1, x1) = self._telemetry[-2], self._telemetry[-1]
        dt = max(t1 - t0, 1)
        return math.dist(x0, x1) / dt

    # --------------------------------------------------------------- routing
    def record_routing_ops(self, ops: int) -> None:
        """Account for predicate evaluations performed during the current cycle."""
        self._cycle_ops += float(ops)

    def end_cycle(self) -> None:
        """Close the current cycle, publishing its routing work to the capacity mark."""
        self._v_sys_hwm = max(self._v_sys_hwm, self._cycle_ops)
        self._cycle_ops = 0.0

    @property
    def v_sys(self) -> float:
        """``v_sys``: routing evaluations per tick, as realised capacity.

        This is a high-water mark, not a rolling average. Throughput capacity is a
        property of the routing engine; it does not decay because the system chose
        to defer a cycle. A decaying average would make deferral self-reinforcing —
        stall, capacity drops, ``C2`` fails harder, stall longer — which is a bug in
        the harness rather than a property of the mechanism.
        """
        return max(self._v_sys_hwm, self._v_sys_floor)


class AtemporalInvariantLayer:
    """``M``: an immutable library of manifolds with pointer-only updates."""

    def __init__(self, models: Sequence[InvariantModel], active: int = 0) -> None:
        if not models:
            raise ValueError("atemporal layer requires at least one manifold")
        self._models: tuple[InvariantModel, ...] = tuple(models)
        self._active: int = active
        self._digests: tuple[str, ...] = tuple(m.digest() for m in self._models)

    # ------------------------------------------------------------- inspection
    @property
    def models(self) -> tuple[InvariantModel, ...]:
        """The manifold library as an immutable tuple (in-place writes impossible)."""
        return self._models

    @property
    def active(self) -> InvariantModel:
        """The currently routed-to manifold."""
        return self._models[self._active]

    @property
    def active_index(self) -> int:
        return self._active

    def digest(self) -> str:
        """Order-independent content digest of the whole library."""
        joined = "|".join(sorted(self._digests))
        return hashlib.sha256(joined.encode()).hexdigest()[:16]

    def model_digests(self) -> dict[str, str]:
        """Per-manifold digests; used to prove ``∂M_i/∂t = 0``."""
        return {m.id: d for m, d in zip(self._models, self._digests)}

    # -------------------------------------------------------------- predicates
    def violations(self, vector: Sequence[float]) -> list[str]:
        """Every boundary violation across every manifold (``x(t) ∈ ∂M_i`` for all i)."""
        out: list[str] = []
        for model in self._models:
            out.extend(model.violations(vector))
        return out

    def contains(self, vector: Sequence[float]) -> bool:
        """True iff the point satisfies *all* manifolds simultaneously."""
        return not self.violations(vector)

    def safe_envelope(self) -> tuple[Bound, ...]:
        """CA3: ``∂M_safe = ⋂_i ∂M_i`` — the intersection of every domain box.

        Protected sub-boxes are not intervals, so they are reported separately by
        :meth:`protected_boxes`; :meth:`clamp` respects both.
        """
        arity = len(self._models[0].domain)
        lo = [max(m.domain[axis].lo for m in self._models) for axis in range(arity)]
        hi = [min(m.domain[axis].hi for m in self._models) for axis in range(arity)]
        return tuple(Bound(lo=a, hi=b) for a, b in zip(lo, hi))

    def protected_boxes(self) -> tuple[tuple[Bound, ...], ...]:
        """Every protected sub-box across the library (CA3 exclusion set)."""
        return tuple(m.protected for m in self._models if m.protected is not None)

    def clamp(self, vector: Sequence[float]) -> Vector:
        """Project a point onto ``∂M_safe``: every domain, minus every protected box.

        This is the single projection used by all feedforward steering, so no
        ``T_k`` operator can write a state that violates a boundary it was not
        currently pointed at (CA3). Box projections converge in a couple of
        passes; three is a safety margin.
        """
        projected = _freeze(vector)
        for _ in range(3):
            for model in self._models:
                projected = model.clamp(projected)
        return projected

    # ------------------------------------------------------------------ update
    def route_to(self, model_id: str) -> PointerUpdate:
        """Relational pointer update — moves ``active``, never rewrites content."""
        ids = [m.id for m in self._models]
        if model_id not in ids:
            raise KeyError(f"unknown manifold {model_id!r}")
        previous = self.active.id
        self._active = ids.index(model_id)
        return PointerUpdate(
            active_id=model_id,
            previous_id=previous,
            digest_before=self.digest(),
            digest_after=self.digest(),
        )

    def update(self, vector: Sequence[float]) -> PointerUpdate:
        """``U(M, x(t))`` under a SAT verdict.

        If some manifold already covers ``vector`` the pointer moves to it.
        Otherwise the library *expands* by appending a widened manifold — the
        existing manifolds are copied through untouched.
        """
        before = self.digest()
        previous = self.active.id
        for index, model in enumerate(self._models):
            if model.contains(vector):
                self._active = index
                return PointerUpdate(
                    active_id=model.id,
                    previous_id=previous,
                    digest_before=before,
                    digest_after=self.digest(),
                )

        margin = 0.10
        widened = tuple(
            Bound(
                lo=min(b.lo, v - abs(v) * margin - 1.0),
                hi=max(b.hi, v + abs(v) * margin + 1.0),
            )
            for b, v in zip(self.active.domain, vector)
        )
        new_id = f"M{len(self._models) + 1}"
        new_model = InvariantModel(
            id=new_id,
            domain=widened,
            protected=self.active.protected,
            description=f"expanded manifold covering {tuple(round(v, 2) for v in vector)}",
        )
        self._models = self._models + (new_model,)
        self._digests = self._digests + (new_model.digest(),)
        self._active = len(self._models) - 1
        return PointerUpdate(
            active_id=new_id,
            previous_id=previous,
            expanded=True,
            added_model_id=new_id,
            digest_before=before,
            digest_after=self.digest(),
        )
