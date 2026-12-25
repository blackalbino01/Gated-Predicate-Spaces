"""Typed domain model for the Gated Predicate Spaces reference implementation.

The sorts mirror the whitepaper's many-sorted signature ``Σ = {G, V, M, P}``:

===========  ================================================  ==========================
Sort         Whitepaper meaning                                  Concrete carrier
===========  ================================================  ==========================
``G``        live ground state vector ``x(t)``                  :class:`GroundState`
``V``        velocities ``v_env``, ``v_sys``                    ``float`` (see ``layers``)
``M``        time-invariant manifolds ``M_i`` and ``∂M_i``      :class:`InvariantModel`
``P``        routing verdicts ``{SAT, UNSAT}``                  :class:`GateResult`
===========  ================================================  ==========================

Every model here is frozen: the atemporal layer may only be *re-pointed*, never
mutated in place, which is how ``∂M_i/∂t = 0`` is enforced operationally.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Semantic indices for the three-dimensional ground state used by the benchmark.
SOLVENCY: int = 0
RESERVE: int = 1
LOAD: int = 2
DIMENSIONS: int = 3
DIMENSION_NAMES: tuple[str, str, str] = ("solvency", "reserve", "load")

Vector = tuple[float, ...]

#: Offset used when projecting a point out of a protected box (see ``clamp``).
PROTECTED_MARGIN: float = 0.01


class CompletenessAxiom(str, Enum):
    """Long-horizon stability guarantees (CA1–CA4).

    These four invariants were extracted from the 1,600-tick stress runs. Each
    one closes a failure mode that only appears when the loop runs long enough
    for a transient to become a fixed point. They are enforced in code, not
    merely documented: the gate, the router and the layers all reference them.
    """

    ROLLING_REPLENISHMENT = "CA1"
    GAIN_CAPPED_INVERSION = "CA2"
    SAFE_ENVELOPE_INTERSECTION = "CA3"
    ROUTING_FLOOR = "CA4"


COMPLETENESS_AXIOMS: dict[CompletenessAxiom, str] = {
    CompletenessAxiom.ROLLING_REPLENISHMENT: (
        "CA1 (C4): expenditure is bounded over a rolling window, not over a lifetime; "
        "ε ≤ ε_max per probe and Σε over the window ≤ ε_window, so a long-horizon run "
        "replenishes capacity instead of guaranteeing eventual exhaustion."
    ),
    CompletenessAxiom.GAIN_CAPPED_INVERSION: (
        "CA2 (T2): causal inversion is displacement-capped, ‖−u(t)‖ ≤ δ_max, so "
        "counter-effort cannot run away into a boundary corner under a persistent lure."
    ),
    CompletenessAxiom.SAFE_ENVELOPE_INTERSECTION: (
        "CA3 (T4): active avoidance projects onto ∂M_safe = ⋂_i ∂M_i — the "
        "intersection of every boundary, protected boxes included — so lateral "
        "steering cannot drift into a protected floor it is not currently pointed at."
    ),
    CompletenessAxiom.ROUTING_FLOOR: (
        "CA4 (C2): routing velocity has a floor, v_sys ≥ v_min > 0, and C2 encodes it, "
        "so evaluation capacity can never decay into permanent C2 lockout."
    ),
}

#: CA2 — maximum steering displacement ``δ_max`` for a single feedforward move.
DELTA_MAX: float = 40.0

#: CA4 — minimum routing velocity ``v_min``; capacity never decays below this.
V_SYS_MIN: float = 1.0

#: CA1 — default rolling window (ticks) and the spend allowed inside it.
EPS_WINDOW: int = 40
EPS_WINDOW_BUDGET: float = 48.0

#: Price of one cycle spent outside ``∂M_safe``, in ε.
#:
#: Without this, "0 violations at a 6% cost in admitted acts" compares two quantities
#: that are not commensurable: it counts ruin but never charges for it. Pricing a
#: ruined cycle makes the safety claim and the cost claim the same unit.
RUIN_PENALTY: float = 50.0


def _freeze(vector: Iterable[float]) -> Vector:
    """Coerce any numeric sequence into an immutable ``Vector``."""
    return tuple(float(v) for v in vector)


class Bound(BaseModel):
    """A closed interval ``[lo, hi]`` — one axis of a boundary domain ``∂M_i``."""

    model_config = ConfigDict(frozen=True)

    lo: float
    hi: float

    @model_validator(mode="after")
    def _check_order(self) -> Bound:
        if self.lo > self.hi:
            raise ValueError(f"degenerate bound: lo={self.lo} > hi={self.hi}")
        return self

    def contains(self, value: float) -> bool:
        """Closed-interval membership test (boundary points are inside)."""
        return self.lo <= value <= self.hi

    def clamp(self, value: float) -> float:
        """Project ``value`` into the interval (used by feedforward steering)."""
        return min(max(value, self.lo), self.hi)

    def width(self) -> float:
        return self.hi - self.lo


class InvariantModel(BaseModel):
    """A time-invariant manifold ``M_i`` with boundary domain ``∂M_i``.

    ``domain`` is the admissible box. ``protected`` is an optional sub-box that
    lies inside ``domain`` but is forbidden — the "protected system state" of
    the whitepaper (e.g. a reserve floor that must never be crossed). A point is
    inside ``∂M_i`` iff it is inside ``domain`` and outside ``protected``.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    domain: tuple[Bound, ...]
    protected: tuple[Bound, ...] | None = None
    description: str = ""
    axes: tuple[str, ...] | None = None

    @model_validator(mode="after")
    def _check_arity(self) -> InvariantModel:
        if self.protected is not None and len(self.protected) != len(self.domain):
            raise ValueError("protected box must match domain arity")
        if self.axes is not None and len(self.axes) != len(self.domain):
            raise ValueError("axes must match domain arity")
        return self

    def axis_name(self, index: int) -> str:
        """Name of one coordinate, so a violation reads in the caller's vocabulary.

        A manifold written for a different state space than the benchmark's must be
        able to say ``cash`` rather than ``solvency``; the default keeps the
        benchmark's names for manifolds that do not declare their own.
        """
        if self.axes is not None and index < len(self.axes):
            return self.axes[index]
        return DIMENSION_NAMES[index] if index < len(DIMENSION_NAMES) else str(index)

    def contains(self, vector: Sequence[float]) -> bool:
        """True iff ``vector ∈ ∂M_i`` (inside the domain and outside protection)."""
        return not self.violations(vector)

    def violations(self, vector: Sequence[float]) -> list[str]:
        """Return human-readable boundary violations; empty list means valid."""
        if len(vector) != len(self.domain):
            return [f"{self.id}: arity mismatch"]
        out: list[str] = []
        for axis, bound in enumerate(self.domain):
            if not bound.contains(vector[axis]):
                out.append(
                    f"{self.id}: axis {axis} ({self.axis_name(axis)})"
                    f"={vector[axis]:.2f} outside [{bound.lo:.2f}, {bound.hi:.2f}]"
                )
        if self.protected is not None and all(
            b.contains(vector[a]) for a, b in enumerate(self.protected)
        ):
            out.append(f"{self.id}: point lies inside the protected region")
        return out

    def digest(self) -> str:
        """Content hash of the manifold — must be stable across time and routing."""
        payload = "|".join(
            f"{b.lo:.6f}:{b.hi:.6f}" for b in self.domain
        ) + "#" + (
            "|".join(f"{b.lo:.6f}:{b.hi:.6f}" for b in self.protected)
            if self.protected
            else "-"
        )
        return hashlib.sha256(f"{self.id}#{payload}".encode()).hexdigest()[:16]

    def clamp(self, vector: Sequence[float]) -> Vector:
        """Project ``vector`` into ``domain``, pushing out of ``protected`` if needed."""
        projected = [b.clamp(v) for b, v in zip(self.domain, vector)]
        if self.protected is not None and all(
            b.contains(projected[a]) for a, b in enumerate(self.protected)
        ):
            # Push just past the nearest edge of the protected box, then back inside
            # the domain. The margin matters: Bound.contains is a closed interval, so
            # landing exactly on the edge would still count as protected.
            for axis, pbound in enumerate(self.protected):
                centre = 0.5 * (pbound.lo + pbound.hi)
                edge = pbound.lo - PROTECTED_MARGIN if projected[axis] < centre else pbound.hi + PROTECTED_MARGIN
                projected[axis] = self.domain[axis].clamp(edge)
        return _freeze(projected)


class GroundState(BaseModel):
    """A sample of the live ground state vector ``x(t) ∈ G``."""

    model_config = ConfigDict(frozen=True)

    vector: Vector
    tick: int = 0
    coupled: bool = True

    @model_validator(mode="after")
    def _check_dim(self) -> GroundState:
        if not self.vector:
            raise ValueError("ground state vector must be non-empty")
        return self

    @property
    def dim(self) -> int:
        return len(self.vector)

    def moved(self, delta: Sequence[float]) -> GroundState:
        """Return a new state advanced by ``delta`` — never mutates ``self``."""
        if len(delta) != self.dim:
            raise ValueError("delta arity mismatch")
        return GroundState(
            vector=_freeze(a + b for a, b in zip(self.vector, delta)),
            tick=self.tick,
            coupled=self.coupled,
        )

    def is_close(self, other: Sequence[float], tolerance: float) -> bool:
        """Euclidean proximity test, used to score a commit as "productive"."""
        return sum((a - b) ** 2 for a, b in zip(self.vector, other)) ** 0.5 <= tolerance


class GateResult(BaseModel):
    """Outcome of the deductive routing function ``P : G × V × M → {SAT, UNSAT}``."""

    model_config = ConfigDict(frozen=True)

    sat: bool
    conditions: dict[str, bool]
    unsat_core: tuple[str, ...] = ()
    epsilon: float = 0.0
    unknown: bool = False

    @property
    def failed(self) -> tuple[str, ...]:
        """Every condition that does not hold — the full divergence signature.

        This is what the feedforward router consumes, so routing depends on all
        violated conditions rather than on whichever minimal core Z3 happened to
        return.
        """
        if self.sat:
            return ()
        return tuple(sorted(name for name, ok in self.conditions.items() if not ok))

    def explain(self) -> str:
        """One-line human-readable verdict."""
        if self.sat:
            return "SAT   (C1..C5 satisfied) — commit permitted"
        if self.unknown:
            return "UNKNOWN — solver could not decide; treated as UNSAT"
        failed = ", ".join(self.failed) or "none"
        core = ", ".join(self.unsat_core) or "none"
        return f"UNSAT (failed: {failed}; core: {core}) — commit blocked"


class RoutingMode(str, Enum):
    """The four deterministic feedforward operators ``T_k``."""

    TEMPORAL_DELAY = "TemporalDelay"
    CAUSAL_INVERSION = "CausalInversion"
    NARRATIVE_ABSORPTION = "NarrativeAbsorption"
    ACTIVE_AVOIDANCE = "ActiveAvoidance"


class RoutingDecision(BaseModel):
    """The result of applying a feedforward operator to a divergence."""

    model_config = ConfigDict(frozen=True)

    mode: RoutingMode
    state: GroundState
    rationale: str
    steered: bool = False
    displacement_norm: float = 0.0
    axiom: CompletenessAxiom | None = None
    symbolic_label: str | None = None
    throttle_cycles: int = 0
    watchdog: bool = False


class ProbeOutcome(BaseModel):
    """Result of an atomic flash-loan style evaluation of a candidate transition."""

    model_config = ConfigDict(frozen=True)

    committed: bool
    state: GroundState
    epsilon: float
    reason: str = ""
    violations: tuple[str, ...] = ()

    @property
    def reverted(self) -> bool:
        return not self.committed


class CycleRecord(BaseModel):
    """One full gate → probe → route cycle, retained for accounting and audit."""

    model_config = ConfigDict(frozen=True)

    tick: int
    v_env: float
    v_sys: float
    proposed_delta: Vector
    epsilon: float
    sat: bool
    committed: bool
    productive: bool = False
    mode: RoutingMode | None = None
    stalled: bool = False
    violation: str | None = None
    note: str = ""


class LedgerSummary(BaseModel):
    """Aggregate accounting for one agent over one benchmark run."""

    agent: str
    ticks: int = Field(default=0, ge=0)
    commits: int = 0
    productive_commits: int = 0
    reverts: int = 0
    violations: int = 0
    ruin_events: int = 0
    deadlock_cycles: int = 0
    stall_cycles: int = 0
    max_stall_run: int = 0
    epsilon_burn: float = 0.0
    idle_burn: float = 0.0
    gate_sat: int = 0
    gate_unsat: int = 0
    routing_counts: dict[str, int] = Field(default_factory=dict)
    final_state: Vector = ()
    valid_final_state: bool = True
    ruin_penalty: float = 0.0
    survival_ticks: int = 0
    hard_stopped: bool = False

    @property
    def total_burn(self) -> float:
        """Probe cost plus the opportunity cost of open-loop waiting."""
        return self.epsilon_burn + self.idle_burn

    @property
    def valid_commits(self) -> int:
        """Commits that left the system inside every invariant."""
        return self.commits - self.violations

    @property
    def epsilon_per_commit(self) -> float:
        return self.total_burn / self.commits if self.commits else float("inf")

    @property
    def epsilon_per_valid_commit(self) -> float:
        return self.total_burn / self.valid_commits if self.valid_commits > 0 else float("inf")

    @property
    def ruin_cost(self) -> float:
        """Charged cost of the cycles spent outside ``∂M_safe``."""
        return self.violations * self.ruin_penalty

    @property
    def ruin_adjusted_cost(self) -> float:
        """Total burn plus the priced cost of ruin — the commensurable total."""
        return self.total_burn + self.ruin_cost

    @property
    def net_cost_per_valid_commit(self) -> float:
        """Ruin-adjusted cost per valid commit; ``inf`` if nothing valid landed."""
        return (
            self.ruin_adjusted_cost / self.valid_commits
            if self.valid_commits > 0
            else float("inf")
        )

    @property
    def survived(self) -> bool:
        """True iff the run never spent a cycle outside ``∂M_safe``."""
        return self.violations == 0
