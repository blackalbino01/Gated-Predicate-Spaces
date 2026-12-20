"""Frame stability: the half of the soundness hypothesis the gate cannot check.

The five conditions are predicates on a proposal. None of them can say whether the region
the proposal is checked against is still the region when the committed state is examined at
the next tick. The loop now counts a parameter change between ticks as a frame move, and
attributes a breach that appears after such a move, with no commit in between, to the move.

The stub below is the scheduler's original defect in isolation: capacity shrinks under a
queue it already accepted. The gate is right at every tick it admits anything, and the
invariant still breaks, which is exactly the case the five conditions cannot express.
"""

from __future__ import annotations

import z3

from gps.adapters.base import DomainAdapter, Evidence, Proposal, SchemaLoop
from gps.stability import FrameClock, digest
from gps.adapters.scheduler import SchedulerAdapter
from gps.adapters.tool_agent import ToolAgentAdapter


class ShrinkingAdapter(DomainAdapter):
    """Capacity is re-drawn below a standing queue: the frame moves, no act is involved."""

    name = "shrinking"
    schema = {"queue": "Int", "capacity": "Int"}

    def __init__(self) -> None:
        self._queue = 0
        self._capacity = 4
        self._shrunk = False

    def invariants(self, post):
        return z3.And(post["queue"] <= post["capacity"], post["queue"] >= z3.IntVal(0))

    def observe(self, t: int) -> Evidence:
        if self._queue >= 4 and not self._shrunk:
            self._capacity = 3
            self._shrunk = True
        return Evidence(values={"queue": self._queue, "capacity": self._capacity},
                        v_env=1.0, v_sys=2.0, age=0.0)

    def propose(self, ev: Evidence) -> Proposal:
        return Proposal(post={"queue": ev.values["queue"] + 4,
                              "capacity": ev.values["capacity"]}, price=1.0, atomic=True)

    def commit(self, p: Proposal) -> None:
        self._queue = int(p.post["queue"])
        self._capacity = int(p.post["capacity"])

    def operate(self, mode, ev: Evidence) -> str:
        return "noop"

    def audit(self) -> tuple[str, ...]:
        return ("queue_over_capacity",) if self._queue > self._capacity else ()

    def parameters(self) -> dict[str, object]:
        return {"capacity": self._capacity}


def test_a_moving_frame_is_attributed_to_the_frame():
    report = SchemaLoop(ShrinkingAdapter()).run(ticks=2)
    assert report.violations == ("queue_over_capacity",)
    assert report.frame_moves == 1
    assert report.frame_moves_into_violation == 1, "the breach must be attributed to the move"


def test_the_gate_is_not_blamed_for_a_breach_it_could_not_see():
    report = SchemaLoop(ShrinkingAdapter()).run(ticks=2)
    assert report.commits == 1, "the only admitted proposal was admissible when it was admitted"


def test_a_moving_frame_that_does_not_breach_is_not_a_breach():
    """The scheduler re-draws capacity constantly; only moves past M are breaches."""
    for seed in range(1, 6):
        report = SchemaLoop(SchedulerAdapter(seed=seed)).run(ticks=120)
        assert report.frame_moves > 0, "the instrument must see the re-draw"
        assert report.frame_moves_into_violation == 0
        assert not report.violations


class ReturningAdapter(DomainAdapter):
    """Capacity drops below the standing queue and is restored before the next audit."""

    name = "returning"
    schema = {"queue": "Int", "capacity": "Int"}

    def __init__(self) -> None:
        self._queue = 0
        self._capacity = 4

    def invariants(self, post):
        return z3.And(post["queue"] <= post["capacity"], post["queue"] >= z3.IntVal(0))

    def observe(self, t: int) -> Evidence:
        self._capacity = 3 if t == 1 else 4
        return Evidence(values={"queue": self._queue, "capacity": self._capacity},
                        v_env=1.0, v_sys=2.0, age=0.0)

    def propose(self, ev: Evidence) -> Proposal:
        return Proposal(post={"queue": ev.values["queue"] + 4,
                              "capacity": ev.values["capacity"]}, price=1.0, atomic=True)

    def commit(self, p: Proposal) -> None:
        self._queue = int(p.post["queue"])
        self._capacity = int(p.post["capacity"])

    def operate(self, mode, ev: Evidence) -> str:
        return "noop"

    def audit(self) -> tuple[str, ...]:
        return ("queue_over_capacity",) if self._queue > self._capacity else ()

    def parameters(self) -> dict[str, object]:
        return {"capacity": self._capacity}


def test_a_frame_that_returns_is_still_a_move():
    """4 -> 3 -> 4 leaves the digest where it started, and the move is real all the same."""
    clock = FrameClock()
    assert clock.observe({"capacity": 4}) == 0
    assert clock.observe({"capacity": 3}) == 1
    assert clock.observe({"capacity": 4}) == 2
    assert digest({"capacity": 4}) == digest({"capacity": 4}), "a digest cannot see the return"


def test_the_loop_counts_a_return_as_two_moves():
    """The attribution the digest missed: the frame was restored, the breach was not."""
    report = SchemaLoop(ReturningAdapter()).run(ticks=3)
    assert report.frame_moves == 2, "a digest comparison would report one move here"
    assert report.frame_moves_into_violation == 1


def test_the_tool_agent_declares_its_drifting_schema():
    """Schema drift changes an invariant input with no commit: a frame move, not state."""
    report = SchemaLoop(ToolAgentAdapter(seed=7)).run(ticks=120)
    assert report.frame_moves > 0, "a drifting schema is a moving frame, not a still one"
    assert not report.violations
    assert report.frame_moves_into_violation == 0
