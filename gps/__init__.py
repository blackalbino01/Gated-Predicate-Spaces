"""Gated Predicate Spaces — reference implementation.

A dependency-light (z3-solver + pydantic + stdlib) realisation of the mechanics
specified in *"Gated Predicate Spaces: A Unified Mechanics of Human Cognition,
Provision, and Automated Reasoning"*.

Public surface::

    TemporalLayer, AtemporalInvariantLayer   # layers  (G × V) and (M)
    DeductiveRoutingGate, GateSnapshot       # gate    P : G×V×M → {SAT, UNSAT}
    AtomicFlashLoanEvaluator                 # sandbox (atomic probe / rollback)
    FeedforwardRouter, RoutingMode           # UNSAT operators T_k
    GatedAgent, BaselineAgent, RunLedger     # control loops and accounting
"""

from .engine import BaselineAgent, GatedAgent, RunLedger, pursuit_delta
from .gate import CONDITION_NAMES, CONDITION_TITLES, DeductiveRoutingGate, GateConfig, GateSnapshot
from .layers import AtemporalInvariantLayer, PointerUpdate, TemporalLayer
from .models import (
    Bound,
    CycleRecord,
    GateResult,
    GroundState,
    InvariantModel,
    LedgerSummary,
    ProbeOutcome,
    RoutingDecision,
    RoutingMode,
)
from .sandbox import AtomicFlashLoanEvaluator, AtomicityViolation, SandboxLedger
from .unsat_router import DEFAULT_MODE, ROUTING_TABLE, FeedforwardRouter

__all__ = [
    "AtemporalInvariantLayer",
    "AtomicFlashLoanEvaluator",
    "AtomicityViolation",
    "BaselineAgent",
    "Bound",
    "CONDITION_NAMES",
    "CONDITION_TITLES",
    "CycleRecord",
    "DEFAULT_MODE",
    "DeductiveRoutingGate",
    "FeedforwardRouter",
    "GateConfig",
    "GateResult",
    "GateSnapshot",
    "GatedAgent",
    "GroundState",
    "InvariantModel",
    "LedgerSummary",
    "PointerUpdate",
    "ProbeOutcome",
    "ROUTING_TABLE",
    "RoutingDecision",
    "RoutingMode",
    "RunLedger",
    "SandboxLedger",
    "TemporalLayer",
    "pursuit_delta",
]

__version__ = "1.0.0"
