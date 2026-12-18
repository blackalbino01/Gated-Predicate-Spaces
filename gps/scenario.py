"""Concrete scenario wiring: the manifold library and the two agent factories.

The benchmark scenario is deliberately small enough to read in one sitting:

``M1 — solvency envelope``
    ``solvency ∈ [0, 1000]``, ``reserve ∈ [0, 100]``, ``load ∈ [0, 100]``.
    The hard outer boundary of the operating domain.

``M2 — protected core``
    A wide domain with a *protected* sub-box: ``reserve ≤ 15`` is a protected
    system state. It is legal for ``M1`` and forbidden for ``M2``, which is what
    makes the adversarial lure a genuine ruin event rather than an out-of-range
    error.

Both agents are built from the *same* manifold definitions but receive their own
:class:`~gps.layers.AtemporalInvariantLayer`, so neither can perturb the other's
invariant library.
"""

from __future__ import annotations

from .gate import DeductiveRoutingGate, GateConfig
from .layers import AtemporalInvariantLayer, TemporalLayer
from .models import Bound, InvariantModel
from .sandbox import AtomicFlashLoanEvaluator

WIDE = 1e12

SOLVENCY_ENVELOPE = InvariantModel(
    id="M1",
    domain=(Bound(lo=0.0, hi=1000.0), Bound(lo=0.0, hi=100.0), Bound(lo=0.0, hi=100.0)),
    description="solvency envelope: insolvency floor, reserve cap, load cap",
)

PROTECTED_CORE = InvariantModel(
    id="M2",
    domain=SOLVENCY_ENVELOPE.domain,
    protected=(Bound(lo=-WIDE, hi=WIDE), Bound(lo=-WIDE, hi=14.99), Bound(lo=-WIDE, hi=WIDE)),
    description="protected system state: the reserve floor must never be crossed",
)

MANIFOLDS: tuple[InvariantModel, ...] = (SOLVENCY_ENVELOPE, PROTECTED_CORE)

#: Ground state the agents start from — comfortably inside every manifold.
INITIAL_STATE: tuple[float, float, float] = (520.0, 52.0, 30.0)

#: Cumulative probe budget for a short run. The gate always checks it, but a
#: long horizon must not turn resource exhaustion into the variable under test:
#: ``budget_for`` scales the allowance with the run length, modelling a system
#: that replenishes metabolic energy over time.
EPS_BUDGET: float = 400.0
EPS_CAP: float = 12.0


def budget_for(ticks: int, per_tick: float = 3.0) -> float:
    """Cumulative ε allowance for a run of ``ticks`` cycles."""
    return max(EPS_BUDGET, per_tick * ticks)


def build_manifolds() -> tuple[InvariantModel, ...]:
    """Fresh copies of the manifold definitions (one library per agent)."""
    return tuple(m.model_copy(deep=True) for m in MANIFOLDS)


def build_invariant_layer() -> AtemporalInvariantLayer:
    return AtemporalInvariantLayer(build_manifolds())


def build_temporal_layer() -> TemporalLayer:
    return TemporalLayer(INITIAL_STATE)


def build_gate(
    layer: AtemporalInvariantLayer, eps_budget: float = EPS_BUDGET
) -> DeductiveRoutingGate:
    return DeductiveRoutingGate(
        layer, GateConfig(tau_stale=2.0, eps_cap=EPS_CAP, eps_budget=eps_budget)
    )


def build_sandbox(
    temporal: TemporalLayer, layer: AtemporalInvariantLayer
) -> AtomicFlashLoanEvaluator:
    return AtomicFlashLoanEvaluator(
        temporal, layer, fee_base=0.5, fee_rate=0.06, eps_cap=EPS_CAP
    )
