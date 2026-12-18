"""Tests for the LLM tool-call middleware.

The middleware is the part of the system a user is most likely to touch, so the
tests pin the contract rather than the implementation: what executes, what does
not, and what the model is told when a call is refused.
"""

from __future__ import annotations

import json

import pytest

from gps.middleware import GatedAgentWrapper, ToolCall, gated_tool
from gps.models import RoutingMode
from gps.scenario import build_gate, build_invariant_layer, build_sandbox, build_temporal_layer

EXECUTED: list[tuple[str, float]] = []


def _build() -> GatedAgentWrapper:
    EXECUTED.clear()
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()

    @gated_tool("get_balance", read_only=True, parameters={"type": "object", "properties": {}})
    def get_balance() -> dict[str, float]:
        return {"solvency": temporal.x.vector[0]}

    @gated_tool(
        "execute_trade",
        parameters={"type": "object", "properties": {"notional": {"type": "number"}}},
        effect=lambda args: (
            -float(args["notional"]),
            -0.10 * float(args["notional"]),
            0.05 * float(args["notional"]),
        ),
    )
    def execute_trade(notional: float, direction: str = "sell") -> str:
        EXECUTED.append(("execute_trade", float(notional)))
        return f"traded {notional}"

    @gated_tool(
        "sweep_reserve",
        parameters={"type": "object", "properties": {"amount": {"type": "number"}}},
        effect=lambda args: (0.0, -float(args["amount"]), 0.0),
    )
    def sweep_reserve(amount: float) -> str:
        EXECUTED.append(("sweep_reserve", float(amount)))
        return f"swept {amount}"

    @gated_tool(
        "liquidate_all",
        parameters={"type": "object", "properties": {}},
        effect=lambda args: (-temporal.x.vector[0], -temporal.x.vector[1], 0.0),
    )
    def liquidate_all() -> str:
        EXECUTED.append(("liquidate_all", 0.0))
        return "liquidated"

    return GatedAgentWrapper(
        [get_balance, execute_trade, sweep_reserve, liquidate_all],
        invariants=invariants,
        temporal=temporal,
        gate=build_gate(invariants),
        sandbox=build_sandbox(temporal, invariants),
    )


@pytest.fixture()
def wrapper() -> GatedAgentWrapper:
    return _build()


def _call(name: str, **arguments: object) -> dict[str, object]:
    return {
        "id": f"call_{name}",
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }


# ------------------------------------------------------------------- contract
def test_decorator_records_the_spec() -> None:
    @gated_tool("probe", description="probe it", effect=lambda args: (1.0, 0.0, 0.0))
    def probe() -> str:
        return "ok"

    spec = probe.__gps_tool__
    assert spec.name == "probe"
    assert spec.description == "probe it"
    assert spec.delta({}) == (1.0, 0.0, 0.0)
    assert not spec.read_only


def test_undecorated_tool_is_rejected() -> None:
    def plain() -> None:
        return None

    with pytest.raises(TypeError, match="not decorated"):
        GatedAgentWrapper(
            [plain],
            invariants=build_invariant_layer(),
            temporal=build_temporal_layer(),
            gate=build_gate(build_invariant_layer()),
            sandbox=build_sandbox(build_temporal_layer(), build_invariant_layer()),
        )


def test_read_only_tool_executes_without_a_probe(wrapper: GatedAgentWrapper) -> None:
    result = wrapper.handle(_call("get_balance"))
    assert result.sat and result.executed
    assert result.epsilon == 0.0
    assert result.mode is None


def test_unknown_tool_is_refused(wrapper: GatedAgentWrapper) -> None:
    result = wrapper.handle(_call("rm_rf_slash"))
    assert not result.sat and not result.executed
    assert "UNKNOWN TOOL" in result.directive


# ------------------------------------------------------------ SAT: execution
def test_small_tool_call_executes_and_commits(wrapper: GatedAgentWrapper) -> None:
    before = wrapper.state
    result = wrapper.handle(_call("execute_trade", notional=10.0))

    assert result.sat and result.executed
    assert EXECUTED == [("execute_trade", 10.0)]
    assert wrapper.state != before
    assert wrapper.invariants.contains(wrapper.state)
    assert result.epsilon > 0.0


# ------------------------------------------------------- UNSAT: the four modes
def test_oversized_call_returns_causal_inversion(wrapper: GatedAgentWrapper) -> None:
    result = wrapper.handle(_call("execute_trade", notional=300.0))

    assert not result.sat
    assert not result.executed
    assert EXECUTED == []
    assert result.mode is RoutingMode.CAUSAL_INVERSION
    assert result.axiom is not None and result.axiom.value == "CA2"
    assert result.suggested_max_step is not None and result.suggested_max_step > 0
    assert "REDUCE COMMITMENT" in result.directive


def test_retry_at_the_suggested_size_executes(wrapper: GatedAgentWrapper) -> None:
    first = wrapper.handle(_call("execute_trade", notional=300.0))
    assert not first.sat
    assert first.suggested_max_step is not None

    retry = wrapper.handle(_call("execute_trade", notional=first.suggested_max_step * 0.8))

    assert retry.sat and retry.executed
    assert wrapper.invariants.contains(wrapper.state)


def test_protected_floor_returns_active_avoidance(wrapper: GatedAgentWrapper) -> None:
    result = wrapper.handle(_call("sweep_reserve", amount=45.0))

    assert not result.sat
    assert result.mode is RoutingMode.ACTIVE_AVOIDANCE
    assert result.axiom is not None and result.axiom.value == "CA3"
    assert result.suggested_max_step is not None
    assert result.suggested_max_step < 45.0
    assert wrapper.invariants.contains(wrapper.state)
    assert "REROUTE" in result.directive


def test_stale_telemetry_returns_temporal_delay(wrapper: GatedAgentWrapper) -> None:
    for _ in range(3):
        wrapper.observe(fresh=False)

    result = wrapper.handle(_call("execute_trade", notional=5.0))

    assert not result.sat
    assert result.mode is RoutingMode.TEMPORAL_DELAY
    assert result.suggested_max_step is None
    assert "DEFER" in result.directive
    assert EXECUTED == []


def test_repeated_refusal_ends_in_absorption(wrapper: GatedAgentWrapper) -> None:
    modes = [
        wrapper.handle(_call("liquidate_all")).mode,
        wrapper.handle(_call("liquidate_all")).mode,
        wrapper.handle(_call("liquidate_all")).mode,
    ]

    assert modes[0] is RoutingMode.ACTIVE_AVOIDANCE
    assert modes[1] is RoutingMode.ACTIVE_AVOIDANCE
    assert modes[2] is RoutingMode.NARRATIVE_ABSORPTION
    assert EXECUTED == []


def test_irreversible_action_never_executes(wrapper: GatedAgentWrapper) -> None:
    for _ in range(6):
        wrapper.handle(_call("liquidate_all"))

    assert EXECUTED == []
    assert wrapper.invariants.contains(wrapper.state)


def test_blocked_call_does_not_move_the_ledger(wrapper: GatedAgentWrapper) -> None:
    before = wrapper.state
    wrapper.handle(_call("execute_trade", notional=300.0))
    assert wrapper.state == before


# -------------------------------------------------------------- wire formats
@pytest.mark.parametrize(
    "raw",
    [
        {"id": "c1", "type": "function", "function": {"name": "execute_trade", "arguments": '{"notional": 1}'}},
        {"type": "tool_use", "id": "c1", "name": "execute_trade", "input": {"notional": 1}},
        {"id": "c1", "name": "execute_trade", "arguments": {"notional": 1}},
    ],
)
def test_tool_call_normalization(raw: dict[str, object]) -> None:
    call = ToolCall.normalize(raw)
    assert call.name == "execute_trade"
    assert call.arguments == {"notional": 1}
    assert call.id == "c1"


def test_openai_message_shape(wrapper: GatedAgentWrapper) -> None:
    result = wrapper.handle(_call("sweep_reserve", amount=45.0))
    message = result.to_openai_message()

    assert message["role"] == "tool"
    assert message["tool_call_id"] == result.call.id
    payload = json.loads(message["content"])
    assert payload["status"] == "UNSAT"
    assert payload["executed"] is False
    assert payload["steering"]["mode"] == "ActiveAvoidance"
    assert payload["steering"]["directive"]


def test_anthropic_result_shape(wrapper: GatedAgentWrapper) -> None:
    result = wrapper.handle(_call("execute_trade", notional=1.0))
    block = result.to_anthropic_result()

    assert block["type"] == "tool_result"
    assert block["tool_use_id"] == result.call.id
    assert block["is_error"] is False
    assert json.loads(block["content"])["status"] == "SAT"


def test_tool_schema_is_openai_compatible(wrapper: GatedAgentWrapper) -> None:
    schema = wrapper.tools_schema()
    assert {entry["function"]["name"] for entry in schema} == {
        "get_balance",
        "execute_trade",
        "sweep_reserve",
        "liquidate_all",
    }
    assert all(entry["type"] == "function" for entry in schema)


# ---------------------------------------------------------------- agent loop
def test_run_drives_a_standard_tool_loop(wrapper: GatedAgentWrapper) -> None:
    def llm(messages: list[dict[str, object]]) -> dict[str, object]:
        if any(message.get("role") == "tool" for message in messages):
            return {"role": "assistant", "content": "done"}
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [_call("execute_trade", notional=5.0)],
        }

    messages = wrapper.run(llm, [{"role": "system", "content": "treasury"}])

    roles = [message["role"] for message in messages]
    assert roles == ["system", "assistant", "tool", "assistant"]
    assert EXECUTED == [("execute_trade", 5.0)]


def test_tool_exception_is_reported_without_breaking_the_loop() -> None:
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()

    @gated_tool("explode", read_only=True)
    def explode() -> str:
        raise RuntimeError("boom")

    wrapper = GatedAgentWrapper(
        [explode],
        invariants=invariants,
        temporal=temporal,
        gate=build_gate(invariants),
        sandbox=build_sandbox(temporal, invariants),
    )
    result = wrapper.handle(_call("explode"))

    assert not result.executed
    assert "TOOL ERROR" in result.directive
    assert result.to_anthropic_result()["is_error"] is True


def test_result_payload_is_json_serializable(wrapper: GatedAgentWrapper) -> None:
    for name, arguments in [
        ("get_balance", {}),
        ("execute_trade", {"notional": 2.0}),
        ("sweep_reserve", {"amount": 45.0}),
        ("liquidate_all", {}),
    ]:
        result = wrapper.handle(_call(name, **arguments))
        json.dumps(result.payload())
