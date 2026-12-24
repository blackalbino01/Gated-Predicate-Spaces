"""The deductive routing gate ``P : G × V × M → {SAT, UNSAT}``.

The whitepaper defines an update to fire iff the conjunction of
five enabling conditions is satisfiable:

``C1 ∧ C2 ∧ C3 ∧ C4 ∧ C5 = SAT``

Each condition is encoded as a named Boolean in Z3 and the conjunction is
checked *as assumptions*, so an UNSAT verdict comes back with an unsat core
identifying precisely which conditions blocked the commit. The core is what the
feedforward router consumes in :mod:`gps.unsat_router`.
"""

from __future__ import annotations

from collections.abc import Sequence

import z3
from pydantic import BaseModel, ConfigDict, Field

from .layers import AtemporalInvariantLayer
from .models import EPS_WINDOW, EPS_WINDOW_BUDGET, V_SYS_MIN, GateResult

CONDITION_NAMES: tuple[str, ...] = ("C1", "C2", "C3", "C4", "C5")

CONDITION_TITLES: dict[str, str] = {
    "C1": "Sensory Coupling",
    "C2": "Velocity Matching",
    "C3": "Boundary Validity",
    "C4": "Bounded Simulation Cost",
    "C5": "Non-Causal Inversion",
}


class GateSnapshot(BaseModel):
    """The concrete evidence presented to the gate at one instant."""

    model_config = ConfigDict(frozen=True)

    vector: tuple[float, ...]
    v_env: float
    v_sys: float
    epsilon: float
    age: float = 0.0
    coupled: bool = True
    probe_permitted: bool = True
    burned: float = 0.0
    rolling_burn: float = 0.0
    predicted: tuple[float, ...] | None = Field(
        default=None,
        description="post-state x(t)+Δ_pred that C3 evaluates; None means x(t) itself",
    )

    @property
    def post_state(self) -> tuple[float, ...]:
        """The state ``C3`` is asked about: the transition, not the present."""
        return self.predicted if self.predicted is not None else self.vector


class GateConfig(BaseModel):
    """Tunable thresholds of the gate."""

    model_config = ConfigDict(frozen=True)

    tau_stale: float = Field(default=2.0, gt=0.0, description="max age of x(t) in ticks (C1)")
    eps_cap: float = Field(default=12.0, gt=0.0, description="per-probe cost ceiling ε_max (C4)")
    eps_window: int = Field(default=EPS_WINDOW, gt=0, description="CA1 rolling window length in ticks")
    eps_window_budget: float = Field(
        default=EPS_WINDOW_BUDGET, gt=0.0, description="CA1 spend allowed inside one window"
    )
    eps_lifetime_budget: float | None = Field(
        default=None,
        description="optional hard lifetime ceiling; None means the rolling window governs",
    )
    v_sys_floor: float = Field(default=V_SYS_MIN, gt=0.0, description="CA4 minimum routing velocity")
    require_positive_cost: bool = Field(default=True, description="ε > 0 strictly (C4)")
    enabled_conditions: frozenset[str] | None = Field(
        default=None,
        description="subset of C1..C5 to enforce; None enforces all five (ablation hook)",
    )
    forced_false: frozenset[str] = Field(
        default_factory=frozenset,
        description="conditions pinned permanently false (sensitivity hook)",
    )

    def enabled(self, name: str) -> bool:
        """True iff ``name`` participates in the conjunction.

        A disabled condition is treated as satisfied rather than as failed: the
        ablation asks what the gate loses without a condition, not what happens
        when that condition is permanently false.
        """
        return self.enabled_conditions is None or name in self.enabled_conditions


class DeductiveRoutingGate:
    """Z3-backed implementation of the five-condition routing gate."""

    def __init__(
        self,
        invariants: AtemporalInvariantLayer,
        config: GateConfig | None = None,
    ) -> None:
        self._invariants = invariants
        self._config = config or GateConfig()

    @property
    def config(self) -> GateConfig:
        return self._config

    # ------------------------------------------------------------------ encode
    def _encode(self, snapshot: GateSnapshot, solver: z3.Solver) -> list[z3.BoolRef]:
        """Assert the five conditions into ``solver``; return their literals."""
        config = self._config
        # ``xs`` is the *predicted* post-state x(t)+Δ_pred, not the current x(t).
        # C3 is a pre-condition on the transition: evaluating it on x(t) would be
        # vacuous, because the sandbox keeps the committed state legal at all
        # times, so the check could never fail.
        post = snapshot.post_state
        xs = [z3.Real(f"x_{i}") for i in range(len(post))]
        v_env = z3.Real("v_env")
        v_sys = z3.Real("v_sys")
        eps = z3.Real("eps")
        age = z3.Real("age")
        burned = z3.Real("burned")
        window_burn = z3.Real("window_burn")

        # Bind the symbolic state to the observed evidence.
        for x, value in zip(xs, post):
            solver.add(x == z3.RealVal(float(value)))
        solver.add(v_env == z3.RealVal(float(snapshot.v_env)))
        solver.add(v_sys == z3.RealVal(float(snapshot.v_sys)))
        solver.add(eps == z3.RealVal(float(snapshot.epsilon)))
        solver.add(age == z3.RealVal(float(snapshot.age)))
        solver.add(burned == z3.RealVal(float(snapshot.burned)))
        solver.add(window_burn == z3.RealVal(float(snapshot.rolling_burn)))

        c1, c2, c3, c4, c5 = (z3.Bool(name) for name in CONDITION_NAMES)

        # C1 — Sensory Coupling: the channel is open and telemetry is fresh.
        solver.add(
            c1 == z3.And(z3.BoolVal(snapshot.coupled), age <= z3.RealVal(config.tau_stale))
        )

        # C2 — Velocity Matching: v_sys >= v_env, i.e. zero snapshot lag. The temporal analogue
        # of Ashby's requisite variety, which is about variety and says nothing about rate.
        # CA4 additionally pins a routing floor, so a decayed v_sys cannot be
        # laundered into a vacuous "v_sys >= v_env" whenever v_env happens to be 0.
        solver.add(
            c2
            == z3.And(
                v_sys >= v_env,
                v_sys >= z3.RealVal(config.v_sys_floor),
            )
        )

        # C3 — Boundary Validity: the *predicted* post-state x(t)+Δ_pred lies inside
        # every ∂M_i and outside every protected box. Failing here costs nothing:
        # the probe is never broadcast, so ε is never spent.
        inside_terms: list[z3.BoolRef] = []
        for model in self._invariants.models:
            if len(model.domain) != len(xs):
                inside_terms.append(z3.BoolVal(False))
                continue
            bounds = [
                z3.And(x >= z3.RealVal(b.lo), x <= z3.RealVal(b.hi))
                for x, b in zip(xs, model.domain)
            ]
            inside = z3.And(bounds) if len(bounds) > 1 else bounds[0]
            if model.protected is not None:
                prot = [
                    z3.And(x >= z3.RealVal(b.lo), x <= z3.RealVal(b.hi))
                    for x, b in zip(xs, model.protected)
                ]
                inside = z3.And(inside, z3.Not(z3.And(prot) if len(prot) > 1 else prot[0]))
            inside_terms.append(inside)
        c3_expr = z3.And(inside_terms) if len(inside_terms) > 1 else inside_terms[0]
        solver.add(c3 == c3_expr)

        # C4 — Bounded Simulation Cost (CA1). Three bounds, in order of scope:
        #   per probe   ε <= ε_max                (a probe is never existential)
        #   per window  Σε_window + ε <= ε_window (expenditure is sustainable)
        #   lifetime    optional hard ceiling     (disabled by default)
        cost_terms: list[z3.BoolRef] = [
            eps <= z3.RealVal(config.eps_cap),
            window_burn + eps <= z3.RealVal(config.eps_window_budget),
        ]
        if config.eps_lifetime_budget is not None:
            cost_terms.append(burned + eps <= z3.RealVal(config.eps_lifetime_budget))
        if config.require_positive_cost:
            cost_terms.append(eps > z3.RealVal(0.0))
        solver.add(c4 == z3.And(cost_terms))

        # C5 — Non-Causal Inversion: permission to run a speculative bounded probe.
        solver.add(c5 == z3.BoolVal(snapshot.probe_permitted))

        return [c1, c2, c3, c4, c5]

    # ---------------------------------------------------------------- evaluate
    def evaluate(self, snapshot: GateSnapshot) -> GateResult:
        """Decide ``P(G, V, M)`` for the given evidence."""
        solver = z3.Solver()
        solver.set("timeout", 5_000)
        literals = self._encode(snapshot, solver)
        active = [
            (name, literal)
            for name, literal in zip(CONDITION_NAMES, literals)
            if self._config.enabled(name)
        ]
        verdict = solver.check(*[literal for _, literal in active])

        # A pinned condition makes the conjunction false whatever the other terms
        # say. The remaining conditions are still evaluated, so the router gets a
        # usable diagnosis instead of a single opaque failure.
        pinned = self._config.forced_false & set(CONDITION_NAMES)
        if pinned:
            conditions = {
                name: (not self._config.enabled(name)) or solver.check(literal) == z3.sat
                for name, literal in zip(CONDITION_NAMES, literals)
            }
            for name in pinned:
                conditions[name] = False
            return GateResult(
                sat=False,
                conditions=conditions,
                unsat_core=tuple(sorted(pinned)),
                epsilon=snapshot.epsilon,
            )

        if verdict == z3.sat:
            return GateResult(
                sat=True,
                conditions={name: True for name in CONDITION_NAMES},
                epsilon=snapshot.epsilon,
            )

        if verdict == z3.unknown:
            return GateResult(
                sat=False,
                conditions={
                    name: not self._config.enabled(name) for name in CONDITION_NAMES
                },
                epsilon=snapshot.epsilon,
                unknown=True,
            )

        # Z3 returns a *sufficient* (usually minimal) core: one reason the commit
        # is impossible, not necessarily every failed condition. The full failure
        # set is recovered by asking the solver whether each literal can still hold
        # under the pinned evidence — routing needs all of them, the core is the
        # human-readable "why".
        core = tuple(sorted(str(b) for b in solver.unsat_core()))
        conditions = {
            name: (not self._config.enabled(name)) or solver.check(literal) == z3.sat
            for name, literal in zip(CONDITION_NAMES, literals)
        }
        return GateResult(
            sat=False,
            conditions=conditions,
            unsat_core=core,
            epsilon=snapshot.epsilon,
        )

    # ------------------------------------------------------------------ helper
    def evaluate_vector(
        self,
        vector: Sequence[float],
        *,
        v_env: float,
        v_sys: float,
        epsilon: float,
        age: float = 0.0,
        coupled: bool = True,
        probe_permitted: bool = True,
        burned: float = 0.0,
        rolling_burn: float = 0.0,
        predicted: Sequence[float] | None = None,
    ) -> GateResult:
        """Convenience wrapper used by tests and the benchmark harness."""
        return self.evaluate(
            GateSnapshot(
                vector=tuple(float(v) for v in vector),
                predicted=None if predicted is None else tuple(float(v) for v in predicted),
                v_env=v_env,
                v_sys=v_sys,
                epsilon=epsilon,
                age=age,
                coupled=coupled,
                probe_permitted=probe_permitted,
                burned=burned,
                rolling_burn=rolling_burn,
            )
        )
