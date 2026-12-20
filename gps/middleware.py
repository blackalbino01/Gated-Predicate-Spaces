"""Plug-and-play gating for LLM tool calls.

The gate does not care whether the state transition was proposed by a control
loop or by a language model. This module wraps an ordinary function-calling
agent — OpenAI, Anthropic, or any local schema that carries ``{name, arguments}``
— and interposes the full GPS stack between the proposal and the side effect:

::

    LLM proposes tool call
            │
            ▼
    DeductiveRoutingGate (C1..C5, Z3)
            │ SAT                        │ UNSAT
            ▼                            ▼
    AtomicFlashLoanEvaluator        FeedforwardRouter
    (shadow probe, post-conditions)  Delay | Inversion | Absorption | Avoidance
            │ commit                     │
            ▼                            ▼
    tool executes                   structured steering feedback
                                    returned to the context window

Nothing here calls a model, a network, or a paid API. The wrapper is
transport-agnostic: :meth:`GatedAgentWrapper.handle` takes a normalized
:class:`ToolCall` and returns a :class:`GatedToolResult` that renders itself as
an OpenAI ``tool`` message or an Anthropic ``tool_result`` block.

The safety property is the same one the benchmark measures: a tool call whose
effect would leave the safe envelope is *never executed*, and the model is told
why in terms it can act on — a smaller step, a deferral, or a re-plan.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .decision_log import DecisionLog
from .gate import CONDITION_NAMES, DeductiveRoutingGate, GateSnapshot
from .layers import AtemporalInvariantLayer, TemporalLayer
from .models import (
    DELTA_MAX,
    CompletenessAxiom,
    RoutingMode,
    Vector,
    _freeze,
)
from .sandbox import AtomicFlashLoanEvaluator
from .unsat_router import FeedforwardRouter

Effect = Callable[[Mapping[str, Any]], Sequence[float]]


class ToolSpec(BaseModel):
    """Static description of a gated tool."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    name: str
    description: str = ""
    parameters: dict[str, Any] = Field(default_factory=dict)
    effect: Effect | None = None
    read_only: bool = False

    def delta(self, arguments: Mapping[str, Any]) -> Vector | None:
        """Ground-state displacement this call would commit (``None`` if read-only)."""
        if self.read_only or self.effect is None:
            return None
        return _freeze(self.effect(arguments))


def gated_tool(
    name: str | None = None,
    *,
    description: str | None = None,
    parameters: Mapping[str, Any] | None = None,
    effect: Effect | None = None,
    read_only: bool = False,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Mark a function as a gated tool and declare its effect on ``x(t)``.

    ``effect`` maps the call's arguments to a ground-state displacement, which is
    what the gate and the sandbox evaluate. A tool with no effect (or
    ``read_only=True``) cannot move the state and therefore executes directly.
    """

    def decorate(function: Callable[..., Any]) -> Callable[..., Any]:
        doc = (function.__doc__ or "").strip()
        spec = ToolSpec(
            name=name or function.__name__,
            description=description or (doc.splitlines()[0] if doc else ""),
            parameters=dict(parameters or {}),
            effect=effect,
            read_only=read_only,
        )
        function.__gps_tool__ = spec  # type: ignore[attr-defined]
        return function

    return decorate


class ToolCall(BaseModel):
    """A normalized tool call, decoupled from any vendor's wire format."""

    model_config = ConfigDict(frozen=True)

    id: str = "call_0"
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def normalize(cls, raw: Mapping[str, Any], index: int = 0) -> ToolCall:
        """Accept OpenAI, Anthropic, or plain ``{name, arguments}`` shapes."""
        if "function" in raw:  # OpenAI: {"id", "type": "function", "function": {...}}
            function = raw["function"]
            arguments = function.get("arguments", {})
            if isinstance(arguments, str):
                arguments = json.loads(arguments or "{}")
            return cls(id=str(raw.get("id", f"call_{index}")), name=function["name"], arguments=arguments)
        if raw.get("type") == "tool_use":  # Anthropic: {"type", "id", "name", "input"}
            return cls(id=str(raw.get("id", f"call_{index}")), name=raw["name"], arguments=dict(raw.get("input", {})))
        arguments = raw.get("arguments", {})
        if isinstance(arguments, str):
            arguments = json.loads(arguments or "{}")
        return cls(id=str(raw.get("id", f"call_{index}")), name=raw["name"], arguments=dict(arguments))


class GatedToolResult(BaseModel):
    """Outcome of one intercepted tool call."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    call: ToolCall
    sat: bool
    executed: bool
    result: Any = None
    epsilon: float = 0.0
    mode: RoutingMode | None = None
    axiom: CompletenessAxiom | None = None
    directive: str = ""
    violations: tuple[str, ...] = ()
    conditions: tuple[str, ...] = ()
    suggested_max_step: float | None = None
    state: Vector = ()

    def payload(self) -> dict[str, Any]:
        """Machine-readable content for the model's context window."""
        return {
            "status": "SAT" if self.sat else "UNSAT",
            "tool": self.call.name,
            "executed": self.executed,
            "result": self.result,
            "epsilon": round(self.epsilon, 4),
            "steering": (
                None
                if self.sat
                else {
                    "mode": self.mode.value if self.mode else None,
                    "axiom": self.axiom.value if self.axiom else None,
                    "directive": self.directive,
                    "suggested_max_step": self.suggested_max_step,
                    "conditions": list(self.conditions),
                    "violations": list(self.violations),
                    "state": [round(v, 3) for v in self.state],
                }
            ),
        }

    def to_openai_message(self) -> dict[str, Any]:
        """Render as an OpenAI ``role: tool`` message."""
        return {
            "role": "tool",
            "tool_call_id": self.call.id,
            "name": self.call.name,
            "content": json.dumps(self.payload(), sort_keys=True),
        }

    def to_anthropic_result(self) -> dict[str, Any]:
        """Render as an Anthropic ``tool_result`` content block."""
        return {
            "type": "tool_result",
            "tool_use_id": self.call.id,
            "content": json.dumps(self.payload(), sort_keys=True),
            "is_error": not self.executed,
        }


_DIRECTIVES: dict[RoutingMode, str] = {
    RoutingMode.TEMPORAL_DELAY: (
        "DEFER: telemetry is stale (C1). Do not act on a stale snapshot. Re-observe, "
        "then retry this call; the ground state is unchanged."
    ),
    RoutingMode.CAUSAL_INVERSION: (
        "REDUCE COMMITMENT (C4): the proposed step is larger than the affordable or "
        "capped commitment. Retry with a smaller step, or split the action into "
        "bounded probes."
    ),
    RoutingMode.NARRATIVE_ABSORPTION: (
        "RE-PLAN (C5): this divergence has recurred and is now compressed to a symbol. "
        "Restate the goal in smaller steps; repeating the same call will not commit."
    ),
    RoutingMode.ACTIVE_AVOIDANCE: (
        "REROUTE (C3): the action would cross a protected boundary. Move away from "
        "that region and retry with a step that stays inside ∂M_safe."
    ),
}


class GatedAgentWrapper:
    """Interposes the GPS gate between an LLM's tool calls and their effects."""

    def __init__(
        self,
        tools: Iterable[Callable[..., Any]] | Mapping[str, Callable[..., Any]],
        *,
        invariants: AtemporalInvariantLayer,
        temporal: TemporalLayer,
        gate: DeductiveRoutingGate,
        sandbox: AtomicFlashLoanEvaluator,
        router: FeedforwardRouter | None = None,
        certainty_lock_after: int = 2,
        log: DecisionLog | None = None,
    ) -> None:
        if isinstance(tools, Mapping):
            mapping: dict[str, Callable[..., Any]] = dict(tools)
        else:
            mapping = {}
            for function in tools:
                spec = getattr(function, "__gps_tool__", None)
                if spec is None:
                    raise TypeError(f"tool {getattr(function, '__name__', function)!r} is not decorated with @gated_tool")
                mapping[spec.name] = function
        self._functions: dict[str, Callable[..., Any]] = {}
        self._specs: dict[str, ToolSpec] = {}
        for name, function in mapping.items():
            spec = getattr(function, "__gps_tool__", None)
            if spec is None:
                raise TypeError(f"tool {name!r} is not decorated with @gated_tool")
            self._functions[name] = function
            self._specs[name] = spec

        self.invariants = invariants
        self.temporal = temporal
        self.gate = gate
        self.sandbox = sandbox
        self.router = router or FeedforwardRouter(invariants)
        self._certainty_lock_after = certainty_lock_after
        self._log = log
        self._tick = 0
        self._coupled = True
        self._last_vector = temporal.x.vector
        self._consecutive_unsat = 0
        self._lock_until = -1

    # ------------------------------------------------------------- inspection
    @property
    def tick(self) -> int:
        return self._tick

    @property
    def state(self) -> Vector:
        return self.temporal.x.vector

    def tools_schema(self) -> list[dict[str, Any]]:
        """OpenAI-compatible ``tools`` array for the chat completions API."""
        return [
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": spec.parameters or {"type": "object", "properties": {}},
                },
            }
            for spec in self._specs.values()
        ]

    # ---------------------------------------------------------------- telemetry
    def observe(self, telemetry: Sequence[float] | None = None, fresh: bool = True) -> int:
        """Advance one tick and record a telemetry sample (``fresh=False`` = blind)."""
        return self._advance(telemetry, fresh)

    def _advance(self, telemetry: Sequence[float] | None = None, fresh: bool = True) -> int:
        """Advance the clock. A tool call is a cycle, so it samples too.

        Without this, ``sample_age`` would grow with every call and ``C1`` would
        fail spuriously — the freshness clock has to advance with the loop, not
        with the harness's explicit observations.
        """
        self._tick += 1
        vector = _freeze(telemetry) if telemetry is not None else self._last_vector
        self.temporal.observe(vector, self._tick, coupled=fresh)
        self._coupled = fresh
        self._last_vector = vector
        return self._tick

    # -------------------------------------------------------------- interception
    def handle(self, raw: Mapping[str, Any] | ToolCall) -> GatedToolResult:
        """Gate one tool call, then record the decision if a log was supplied.

        The middleware's invariant layer is fixed at construction, so its frame cannot move
        and the recorded epoch is zero. A frame that moves is a property of the schema loop,
        where the adapter reports its parameters.
        """
        result = self._handle(raw)
        if self._log is not None:
            self._log.record(
                tick=self._tick,
                admitted=result.executed,
                conditions=result.conditions,
                mode=None if result.mode is None else result.mode.value,
                frame_epoch=0,
                cost=result.epsilon,
            )
        return result

    def _handle(self, raw: Mapping[str, Any] | ToolCall) -> GatedToolResult:
        """Gate one tool call and either execute it or return steering feedback."""
        call = raw if isinstance(raw, ToolCall) else ToolCall.normalize(raw)
        if call.name not in self._specs:
            return GatedToolResult(
                call=call,
                sat=False,
                executed=False,
                directive=f"UNKNOWN TOOL: {call.name!r} is not registered.",
                state=self.state,
            )

        spec = self._specs[call.name]
        delta = spec.delta(call.arguments)
        self._advance(fresh=self._coupled)

        if delta is None:  # read-only: cannot move x(t), nothing to gate
            return self._execute(call, epsilon=0.0, sat=True)

        # C5 as a prior gate. If probe permission is withheld, no operator that
        # acts on the state is available either, so the divergence is absorbed.
        if self._certainty_lock_engaged():
            self._consecutive_unsat += 1
            return self._steer(call, delta, ("C5",), (), 0.0)

        # A tool's effect is exact, so the post-condition can be previewed without
        # spending a probe. The sandbox still verifies atomically before commit.
        post = [c + d for c, d in zip(self.temporal.x.vector, delta)]
        if not self.invariants.contains(post):
            self._consecutive_unsat += 1
            return self._steer(call, delta, ("C3",), tuple(self.invariants.violations(post)), 0.0)

        epsilon = self.sandbox.fee(delta)
        snapshot = GateSnapshot(
            vector=self.temporal.x.vector,
            v_env=self.temporal.v_env,
            v_sys=self.temporal.v_sys,
            epsilon=epsilon,
            age=self.temporal.sample_age(self._tick),
            coupled=self._coupled,
            probe_permitted=True,
            burned=self.sandbox.burned,
            rolling_burn=self.sandbox.rolling_burn(self._tick, self.gate.config.eps_window),
        )
        verdict = self.gate.evaluate(snapshot)

        if verdict.sat:
            outcome = self.sandbox.probe(delta, self._tick)
            if outcome.committed:
                self._consecutive_unsat = 0
                return self._execute(call, epsilon=outcome.epsilon, sat=True)
            self._consecutive_unsat += 1
            return self._steer(call, delta, ("C3",), outcome.violations, outcome.epsilon)

        self._consecutive_unsat += 1
        return self._steer(call, delta, verdict.failed, (), 0.0)

    def _certainty_lock_engaged(self) -> bool:
        """CA-adjacent bound: after repeated failures, permit exactly one absorption."""
        if self._tick < self._lock_until:
            return True
        if self._consecutive_unsat >= self._certainty_lock_after:
            self._lock_until = self._tick + 1
            self._consecutive_unsat = 0
            return True
        return False

    def handle_openai_response(self, response: Mapping[str, Any]) -> list[dict[str, Any]]:
        """Intercept every ``tool_calls`` entry of an assistant message."""
        messages: list[dict[str, Any]] = []
        for index, raw in enumerate(response.get("tool_calls") or []):
            call = ToolCall.normalize(raw, index)
            messages.append(self.handle(call).to_openai_message())
        return messages

    def run(
        self,
        llm: Callable[[list[dict[str, Any]]], dict[str, Any]],
        messages: list[dict[str, Any]],
        max_turns: int = 12,
    ) -> list[dict[str, Any]]:
        """Drive a standard tool-calling loop, gating every call."""
        for _ in range(max_turns):
            response = llm(messages)
            messages.append(response)
            if not response.get("tool_calls"):
                return messages
            messages.extend(self.handle_openai_response(response))
        return messages

    # ---------------------------------------------------------------- internals
    def _execute(self, call: ToolCall, *, epsilon: float, sat: bool) -> GatedToolResult:
        try:
            result = self._functions[call.name](**call.arguments)
        except Exception as error:  # noqa: BLE001 - a tool's own failure is data, not a crash
            return GatedToolResult(
                call=call,
                sat=sat,
                executed=False,
                result=None,
                epsilon=epsilon,
                directive=f"TOOL ERROR: {type(error).__name__}: {error}",
                state=self.state,
            )
        return GatedToolResult(
            call=call,
            sat=sat,
            executed=True,
            result=result,
            epsilon=epsilon,
            directive="SAT: committed and executed.",
            state=self.state,
        )

    def _steer(
        self,
        call: ToolCall,
        delta: Sequence[float],
        failed: Sequence[str],
        violations: Sequence[str],
        epsilon: float,
    ) -> GatedToolResult:
        # The suggestion is measured from the *pre-steering* state: it answers
        # "how much of this proposal would have been legal?", which must not be
        # contaminated by the repositioning the operator is about to apply.
        suggested: float | None = None
        if self.router.select(failed) is RoutingMode.CAUSAL_INVERSION:
            suggested = min(self.router.delta_max, self.sandbox.max_affordable_norm())
        elif self.router.select(failed) is RoutingMode.ACTIVE_AVOIDANCE:
            suggested = min(
                self.router.delta_max,
                self.sandbox.max_affordable_norm(),
                self.max_feasible_step(delta),
            )

        decision = self.router.route(failed, self.temporal.x, delta, violations)
        # A tool that did not run must not move the ledger. Only ActiveAvoidance
        # repositions the state, because that operator's whole job is to steer the
        # trajectory off a boundary; the other three answer in feedback alone.
        if decision.mode is RoutingMode.ACTIVE_AVOIDANCE and decision.steered:
            self.temporal.commit(decision.state)

        return GatedToolResult(
            call=call,
            sat=False,
            executed=False,
            epsilon=epsilon,
            mode=decision.mode,
            axiom=decision.axiom,
            directive=_DIRECTIVES[decision.mode],
            violations=tuple(violations),
            conditions=tuple(failed),
            suggested_max_step=None if suggested is None else round(suggested, 2),
            state=self.state,
        )

    def max_feasible_step(self, delta: Sequence[float]) -> float:
        """Largest fraction of ``delta`` whose landing point stays inside ``∂M_safe``."""
        norm = sum(d * d for d in delta) ** 0.5
        if norm == 0.0:
            return 0.0
        current = self.temporal.x.vector
        for step in range(100, 0, -1):
            fraction = step / 100.0
            candidate = [c + fraction * d for c, d in zip(current, delta)]
            if self.invariants.contains(candidate):
                return fraction * norm
        return 0.0

__all__ = [
    "CONDITION_NAMES",
    "DELTA_MAX",
    "Effect",
    "GatedAgentWrapper",
    "GatedToolResult",
    "ToolCall",
    "ToolSpec",
    "gated_tool",
]
