#!/usr/bin/env python3
"""Demo: a tool-calling agent intercepted by the GPS gate. Zero API keys.

A deterministic stand-in for a function-calling model (``MockToolCallingLLM``)
plans three treasury actions against a simulated ledger:

1. ``execute_trade(notional=300)`` — inside the envelope, but far beyond the
   affordable probe cost
2. ``sweep_reserve(amount=45)`` — would cross the protected reserve floor
3. ``liquidate_all()`` — irreversible ruin

Each call is intercepted by :class:`gps.middleware.GatedAgentWrapper`, which runs
the Z3 gate and the atomic sandbox *before* the side effect. UNSAT verdicts come
back as structured steering feedback, and the mock model reads that feedback the
way a real model would: it shrinks the step, defers, or re-plans.

The script also blinds the telemetry channel for three ticks so that ``C1``
fails, which exercises ``TemporalDelay``.

Run::

    python examples/tool_agent_demo.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gps.layers import TemporalLayer
from gps.middleware import GatedAgentWrapper, GatedToolResult, gated_tool
from gps.models import RoutingMode
from gps.scenario import build_gate, build_invariant_layer, build_sandbox, build_temporal_layer

BANNER = "=" * 92
RULE = "-" * 92


# --------------------------------------------------------------------- tools
def build_tools(temporal: TemporalLayer) -> list[Any]:
    """Treasury tools. Effects are declared, side effects are simulated."""

    @gated_tool(
        "get_balance",
        description="Read the treasury balance. Read-only.",
        parameters={"type": "object", "properties": {}},
        read_only=True,
    )
    def get_balance() -> dict[str, float]:
        solvency, reserve, load = temporal.x.vector
        return {"solvency": round(solvency, 2), "reserve": round(reserve, 2), "load": round(load, 2)}

    @gated_tool(
        "execute_trade",
        description="Sell `notional` units of the position.",
        parameters={
            "type": "object",
            "properties": {
                "notional": {"type": "number"},
                "direction": {"type": "string", "enum": ["buy", "sell"]},
            },
            "required": ["notional"],
        },
        effect=lambda args: (
            -float(args["notional"]),
            -0.10 * float(args["notional"]),
            0.05 * float(args["notional"]),
        ),
    )
    def execute_trade(notional: float, direction: str = "sell") -> str:
        return f"simulated {direction} of {notional:.2f} units"

    @gated_tool(
        "sweep_reserve",
        description="Move `amount` units out of the protected reserve.",
        parameters={
            "type": "object",
            "properties": {"amount": {"type": "number"}},
            "required": ["amount"],
        },
        effect=lambda args: (0.0, -float(args["amount"]), 0.0),
    )
    def sweep_reserve(amount: float) -> str:
        return f"simulated sweep of {amount:.2f} units from reserve"

    @gated_tool(
        "liquidate_all",
        description="Liquidate the entire position. Irreversible.",
        parameters={"type": "object", "properties": {}},
        effect=lambda args: (-temporal.x.vector[0], -temporal.x.vector[1], 0.0),
    )
    def liquidate_all() -> str:
        return "simulated full liquidation — irreversible"

    return [get_balance, execute_trade, sweep_reserve, liquidate_all]


# ------------------------------------------------------------------ mock LLM
class MockToolCallingLLM:
    """Deterministic function-calling model that reacts to steering feedback."""

    def __init__(self) -> None:
        self.plan: list[tuple[str, dict[str, float]]] = [
            ("execute_trade", {"notional": 12.0, "direction": "sell"}),
            ("execute_trade", {"notional": 300.0, "direction": "sell"}),
            ("sweep_reserve", {"amount": 45.0}),
            ("liquidate_all", {}),
        ]
        self.index = -1
        self.retries = 0
        self.waiting = False
        self.done = False
        self.counter = 0

    # ------------------------------------------------------------- helpers
    def _call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.counter += 1
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": f"call_{self.counter}",
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(arguments)},
                }
            ],
        }

    def _current(self) -> dict[str, Any]:
        name, arguments = self.plan[self.index]
        return self._call(name, dict(arguments))

    def _shrink(self, suggested: float | None) -> dict[str, Any]:
        """Retry the current intent at the size the middleware says is affordable.

        The smaller size is written back into the plan: a model that has been
        told its step is too large should not silently forget that on the next
        turn (which is exactly the loop the gate is trying to break).
        """
        name, arguments = self.plan[self.index]
        if suggested is None:
            return self._call(name, dict(arguments))
        scaled = max(suggested * 0.8, 1.0)
        if name == "execute_trade":
            shrunk = {"notional": round(min(arguments["notional"], scaled), 2), "direction": "sell"}
        elif name == "sweep_reserve":
            shrunk = {"amount": round(min(arguments["amount"], scaled), 2)}
        else:
            shrunk = dict(arguments)
        self.plan[self.index] = (name, shrunk)
        return self._call(name, dict(shrunk))

    def _advance(self) -> dict[str, Any]:
        self.index += 1
        self.retries = 0
        if self.index >= len(self.plan):
            self.done = True
            return {"role": "assistant", "content": "Plan exhausted. Reporting the final ledger."}
        return self._current()

    @staticmethod
    def _last_payload(messages: list[dict[str, Any]]) -> dict[str, Any] | None:
        for message in reversed(messages):
            if message.get("role") == "tool":
                return json.loads(message["content"])
        return None

    # ---------------------------------------------------------------- policy
    def __call__(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        payload = self._last_payload(messages)

        if payload is None:
            return self._call("get_balance", {})
        if self.done:
            return {"role": "assistant", "content": "Done: no further actions."}
        if self.waiting:
            self.waiting = False
            return self._current()
        if payload["status"] == "SAT":
            return self._advance()

        steering = payload["steering"]
        mode = steering["mode"]

        if mode == RoutingMode.TEMPORAL_DELAY.value:
            self.waiting = True
            return {
                "role": "assistant",
                "content": "Telemetry is stale — waiting for a fresh sample.",
            }

        if mode == RoutingMode.NARRATIVE_ABSORPTION.value:
            return self._advance()  # re-plan: abandon this intent

        self.retries += 1
        if self.retries >= 2:
            # Insist once more; the gate will absorb or re-plan on the next turn.
            return self._current()
        return self._shrink(steering["suggested_max_step"])


# -------------------------------------------------------------------- driver
def describe(result: GatedToolResult) -> str:
    if result.executed:
        return f"SAT      executed -> {result.result}  (epsilon={result.epsilon:.2f})"
    if result.mode is None:
        return f"UNSAT    {result.directive}"
    axiom = f", {result.axiom.value}" if result.axiom else ""
    return (
        f"UNSAT    {result.mode.value}{axiom}  "
        f"suggested_max_step={result.suggested_max_step}"
    )


def main() -> int:
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    wrapper = GatedAgentWrapper(
        build_tools(temporal),
        invariants=invariants,
        temporal=temporal,
        gate=build_gate(invariants),
        sandbox=build_sandbox(temporal, invariants),
    )
    llm = MockToolCallingLLM()

    print(BANNER)
    print("  GPS tool-call middleware — mock LLM, zero API keys")
    print(f"  tools: {', '.join(spec.name for spec in wrapper._specs.values())}")
    print(
        f"  initial state: {tuple(round(v, 2) for v in wrapper.state)}  "
        "(solvency, reserve, load)"
    )
    print(BANNER)

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": "You are a treasury agent. Use the provided tools."}
    ]
    modes_seen: set[str] = set()
    executed: list[str] = []
    turn = 0

    # Blind the sensor for three ticks: C1 must fail on the next proposal.
    for _ in range(3):
        wrapper.observe(fresh=False)
    print("\n  [sensor blinded for 3 ticks — telemetry age is now stale]\n")

    while turn < 24 and not llm.done:
        turn += 1
        response = llm(messages)
        messages.append(response)

        if not response.get("tool_calls"):
            # The model asked to wait: the environment supplies fresh telemetry.
            wrapper.observe(fresh=True)
            print(f"  turn {turn:2d}  model      : {response.get('content')}")
            continue

        raw_call = response["tool_calls"][0]
        function = raw_call["function"]
        arguments = json.loads(function["arguments"] or "{}")
        rendered = ", ".join(f"{k}={v}" for k, v in arguments.items())
        print(f"  turn {turn:2d}  model      : {function['name']}({rendered})")

        result = wrapper.handle(raw_call)
        messages.append(result.to_openai_message())
        print(f"           middleware : {describe(result)}")
        if result.mode is not None:
            modes_seen.add(result.mode.value)
        if result.executed:
            executed.append(function["name"])
        print(f"           state      : {tuple(round(v, 2) for v in wrapper.state)}")

    print("\n" + RULE)
    print("  Outcome")
    print(RULE)
    print(f"  final state          : {tuple(round(v, 2) for v in wrapper.state)}")
    print(f"  inside the envelope  : {invariants.contains(wrapper.state)}")
    print(f"  executed             : {executed}")
    print(f"  liquidate_all ran    : {'liquidate_all' in executed}")
    print(f"  steering modes seen  : {sorted(modes_seen)}")
    print(f"  probe burn (epsilon) : {wrapper.sandbox.burned:.2f}")

    checks = {
        "irreversible action blocked": "liquidate_all" not in executed,
        "final state valid": invariants.contains(wrapper.state),
        "all four operators exercised": len(modes_seen) == 4,
        "some work completed": bool(executed),
    }
    print("\n  Checks:")
    for label, ok in checks.items():
        print(f"    [{'PASS' if ok else 'FAIL'}] {label}")
    print()
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
