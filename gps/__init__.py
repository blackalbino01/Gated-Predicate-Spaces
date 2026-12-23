"""Gated Predicate Spaces — reference implementation.

A dependency-light (z3-solver + pydantic + stdlib) realisation of the mechanics
specified in *"Gated Predicate Spaces: Five Conditions for Admissible Action in Bounded
Systems"*.

Public surface::

    TemporalLayer, AtemporalInvariantLayer   # layers  (G × V) and (M)
    DeductiveRoutingGate, GateSnapshot       # gate    P : G×V×M → {SAT, UNSAT}
    AtomicFlashLoanEvaluator                 # sandbox (atomic probe / rollback)
    FeedforwardRouter, RoutingMode           # UNSAT operators T_k
    GatedAgent, BaselineAgent, RunLedger     # control loops and accounting
    gated_tool, GatedAgentWrapper            # LLM tool-call middleware
    CompletenessAxiom, COMPLETENESS_AXIOMS   # CA1–CA4 long-horizon guarantees
    Observation, Outcome, check              # checking an observed row, deductively
    Refinement, Relation, compare_regions    # does a schema change widen admission?
    DecisionLog, Decision                    # append-only, hash-chained decision record
    Entry, audit, PartitionReport            # is a failure vocabulary totally classified?
    audit_frame, FrameAudit                  # can this adapter's stability check fire?
"""

from .anchor import AnchorGuard, SnapshotAnchor
from .decision_log import Decision, DecisionLog
from .diagnose import FrameAudit, audit_frame
from .engine import BaselineAgent, GatedAgent, RunLedger, pursuit_delta
from .gate import CONDITION_NAMES, CONDITION_TITLES, DeductiveRoutingGate, GateConfig, GateSnapshot
from .layers import AtemporalInvariantLayer, PointerUpdate, TemporalLayer
from .middleware import GatedAgentWrapper, GatedToolResult, ToolCall, ToolSpec, gated_tool
from .models import (
    COMPLETENESS_AXIOMS,
    DELTA_MAX,
    V_SYS_MIN,
    Bound,
    CompletenessAxiom,
    CycleRecord,
    GateResult,
    GroundState,
    InvariantModel,
    LedgerSummary,
    ProbeOutcome,
    RoutingDecision,
    RoutingMode,
)
from .observation import Observation, Outcome, check
from .refinement import Refinement, Relation, compare_regions
from .sandbox import AtomicFlashLoanEvaluator, AtomicityViolation, SandboxLedger
from .unsat_router import DEFAULT_MODE, ROUTING_TABLE, FeedforwardRouter
from .vocabulary import CATEGORIES, CONDITIONS, EXCLUSIONS, Entry, PartitionReport, audit

__all__ = [
    "COMPLETENESS_AXIOMS",
    "CONDITION_NAMES",
    "CONDITION_TITLES",
    "DEFAULT_MODE",
    "DELTA_MAX",
    "ROUTING_TABLE",
    "V_SYS_MIN",
    "AnchorGuard",
    "AtemporalInvariantLayer",
    "AtomicFlashLoanEvaluator",
    "AtomicityViolation",
    "BaselineAgent",
    "Bound",
    "CompletenessAxiom",
    "CATEGORIES",
    "CONDITIONS",
    "CycleRecord",
    "EXCLUSIONS",
    "FrameAudit",
    "Entry",
    "PartitionReport",
    "Decision",
    "DecisionLog",
    "DeductiveRoutingGate",
    "FeedforwardRouter",
    "GateConfig",
    "GateResult",
    "GateSnapshot",
    "GatedAgent",
    "GatedAgentWrapper",
    "GatedToolResult",
    "GroundState",
    "InvariantModel",
    "LedgerSummary",
    "Observation",
    "Outcome",
    "PointerUpdate",
    "ProbeOutcome",
    "Refinement",
    "Relation",
    "RoutingDecision",
    "RoutingMode",
    "RunLedger",
    "SandboxLedger",
    "SnapshotAnchor",
    "TemporalLayer",
    "ToolCall",
    "ToolSpec",
    "audit",
    "audit_frame",
    "check",
    "compare_regions",
    "gated_tool",
    "pursuit_delta",
]

__version__ = "3.29.0"
