"""The frame audit, exercised against the defect it was written for.

The tool agent under-declared a drifting flag and the loop reported zero frame moves. That is
the case these tests pin: a domain that reads a quantity the environment moves must say so,
either as a parameter or as benign, or its stability check cannot fire.
"""

from __future__ import annotations

from gps.adapters import ADAPTERS, SchedulerAdapter, ToolAgentAdapter
from gps.diagnose import audit_frame, format_audit


def test_every_shipped_adapter_declares_its_moving_frame():
    for cls in ADAPTERS:
        audit = audit_frame(cls(seed=1))
        assert audit.ok, f"{audit.domain}: undeclared {audit.undeclared}"
        assert not audit.over_declared


def test_the_tool_agent_declares_the_flag_it_used_to_hide():
    audit = audit_frame(ToolAgentAdapter(seed=1))
    assert "conforms" in audit.read and "conforms" in audit.declared
    assert "tokens" in audit.benign, "the budget moves every tick and cannot falsify the invariant"
    assert "tokens" in audit.changed, "and the audit still reports that it moves"


def test_the_scheduler_declares_the_capacity_it_redraws():
    audit = audit_frame(SchedulerAdapter(seed=1))
    assert "capacity" in audit.changed
    assert "capacity" in audit.declared


class _SilentScheduler(SchedulerAdapter):
    """The old contract: redraw capacity every tick and report nothing."""

    def parameters(self) -> dict[str, object]:
        return {}


def test_an_undeclared_moving_parameter_is_reported():
    audit = audit_frame(_SilentScheduler(seed=1))
    assert not audit.ok
    assert "capacity" in audit.undeclared
    assert "UNDECLARED" in format_audit(audit)


class _NoisyScheduler(SchedulerAdapter):
    """Declares a quantity the invariant never reads."""

    def parameters(self) -> dict[str, object]:
        return {**super().parameters(), "noise": 0}


def test_a_declared_constant_is_reported_as_unread():
    audit = audit_frame(_NoisyScheduler(seed=1))
    assert audit.ok
    assert "noise" in audit.over_declared, "a parameter the invariant never reads costs a comparison"
