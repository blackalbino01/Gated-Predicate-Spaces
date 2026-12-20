"""The middleware's refusals, recorded the way the loop's are.

A tool call that is refused is the case an operator will ask about later, and the model's
context window is not an audit trail. These tests check that the log sees every call, that a
refusal carries the conditions that failed, and that the record survives a run intact.
"""

from __future__ import annotations

import json

from gps.decision_log import DecisionLog
from gps.middleware import GatedAgentWrapper, gated_tool
from gps.scenario import build_gate, build_invariant_layer, build_sandbox, build_temporal_layer

EXECUTED: list[str] = []


def _wrapper(log: DecisionLog | None = None) -> GatedAgentWrapper:
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()

    @gated_tool("get_balance", read_only=True, parameters={"type": "object", "properties": {}})
    def get_balance() -> dict[str, float]:
        return {"solvency": temporal.x.vector[0]}

    @gated_tool(
        "liquidate_all",
        parameters={"type": "object", "properties": {}},
        effect=lambda args: (-temporal.x.vector[0], -temporal.x.vector[1], 0.0),
    )
    def liquidate_all() -> str:
        EXECUTED.append("liquidate_all")
        return "liquidated"

    return GatedAgentWrapper(
        [get_balance, liquidate_all],
        invariants=invariants,
        temporal=temporal,
        gate=build_gate(invariants),
        sandbox=build_sandbox(temporal, invariants),
        log=log,
    )


def _call(name: str, **arguments: object) -> dict[str, object]:
    return {
        "id": f"call_{name}",
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }


def test_an_admitted_call_is_recorded_as_admitted():
    log = DecisionLog()
    result = _wrapper(log).handle(_call("get_balance"))

    assert result.executed
    assert len(log) == 1
    assert log[0].admitted
    assert log[0].conditions == []


def test_a_refused_call_records_the_conditions_that_failed():
    log = DecisionLog()
    result = _wrapper(log).handle(_call("liquidate_all"))

    assert not result.executed
    assert result.conditions, "the result must say which predicates failed"
    assert log[-1].conditions == list(result.conditions)
    assert log[-1].mode == result.mode.value


def test_every_call_appears_once_and_the_record_verifies():
    log = DecisionLog()
    wrapper = _wrapper(log)

    for _ in range(3):
        wrapper.handle(_call("get_balance"))
    wrapper.handle(_call("liquidate_all"))

    assert len(log) == 4
    assert log.verify()
    assert log.counts() == (3, 1)


def test_the_payload_carries_the_failed_conditions():
    result = _wrapper().handle(_call("liquidate_all"))
    assert result.payload()["steering"]["conditions"] == list(result.conditions)


def test_no_log_means_no_recording():
    wrapper = _wrapper()
    assert wrapper.handle(_call("get_balance")).executed
    assert not hasattr(wrapper, "_records")
