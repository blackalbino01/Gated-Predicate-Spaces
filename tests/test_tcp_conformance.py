"""TCP congestion control: the one domain where C2 can be wrong.

The predictions below were recorded before this file existed. Three
held and one did not, and the one that did not is the result worth keeping.

The lead time is the point. A rate deficit is visible before the buffer overflows, by
exactly ``buffer / deficit`` ticks — twelve here. That window is the difference
between feedforward and feedback: feedback only learns about the loss after the loss.

    PREREGISTRATION (written before the oracle existed; unchanged since)

    This is a model, not the kernel. There is no TCP stack in the standard library, and
    driving a real one needs a network, which this project excludes. So the weaker claim is
    made explicitly: the dynamics below are RFC 5681's slow-start and congestion-avoidance
    rules, implemented deterministically.

    (An earlier version of this paragraph also blamed the wall clock. That was wrong. The
    library must not read a clock, but a harness may measure elapsed time and pass it in;
    `benchmarks/real_rate.py` does exactly that against a real OS pipe. The network is the
    real blocker here.)

    Why it is worth running anyway: it is the only domain that exercises `C2`. A
    bottleneck queue has a genuine rate, so `v_sys ≥ v_env` is not vacuous here.

    Setup: bottleneck capacity 5 segments/tick, buffer 12, `cwnd` 30, arrivals stepping
    2 → 4 → 6 at ticks 20 and 40.

    PREDICTIONS

    1. C2 precedes C3 by a computable margin. When arrivals exceed service, `C2` fails
       first, and the queue would overflow `buffer / (arrival − service)` ticks later. With
       a deficit of 1 and a buffer of 12, that is 12 ticks.
    2. The gate alone freezes. A refused transition is not applied, so the queue stops
       growing — and so does throughput. Safety without an operator is a stall.
    3. The operator restores progress. Responding to `C2` with `TemporalDelay` (admit
       at most the service rate) keeps `C3` satisfied *and* throughput non-zero.
    4. Ungated, the buffer overflows at the predicted tick, and the number of dropped
       segments equals the overshoot.

    WHAT WOULD FALSIFY THE FRAMEWORK'S USE HERE

    `C2` firing after `C3`, a lead time different from `buffer / deficit`, or drops while
    the gate is in front.

    ---

    RESULTS (APPENDED AFTER THE RUN — PREDICTIONS ABOVE ARE UNCHANGED)

    | prediction | outcome |
    |---|---|
    | 1. C2 precedes overflow by `buffer / deficit` | confirmed — C2 at tick 40, overflow at 52, gap 12 |
    | 2. the gate alone freezes | confirmed — no commits from tick 40 to 54 |
    | 3. the operator restores progress | falsified — throttled run is *identical* to unthrottled |
    | 4. ungated overflow at the predicted tick, drops = overshoot | confirmed — tick 52, 3 segments dropped |

    Prediction 3 failed, and it is the useful failure. `C2` compares the system's own
    rate against the world's. No proposal can change `v_sys`, so there is nothing for a
    proposal-level operator to repair: `TemporalDelay` waits, the deficit persists, and the
    gate keeps refusing. `C2` is the only condition with no proposal-level repair.

    Consequence, stated plainly: a *sustained* `C2` failure is a frame-level problem. The
    system halts (`A_t → ∅`, permanently), and that halt is correct — it cannot pretend to
    keep up. The only repairs are at the frame: raise capacity, shed load upstream, or wait
    for the world to relent. Under transient overload the operator does work, because
    waiting is enough; under permanent overload it cannot, because waiting is not a repair.
    """

from __future__ import annotations

import pytest

from gps.adapters import TcpCongestionAdapter
from gps.adapters.base import SchemaGate
from gps.adapters.tcp_congestion import BUFFER, CAPACITY
from gps.unsat_router import FeedforwardRouter

OVERLOAD_START = 40
DEFICIT = 1  # arrivals 6 against service 5


def run(mode: str, overload_until: int | None = 55, ticks: int = 80):
    """mode: 'ungated' | 'freeze' (gate, no response) | 'respond' (gate + operator)."""
    adapter = TcpCongestionAdapter(
        seed=1, respond=(mode == "respond"), overload_until=overload_until
    )
    gate = SchemaGate(adapter)
    first_c2 = first_c3 = first_drop = None
    committed: list[bool] = []

    for t in range(ticks):
        ev = adapter.observe(t)
        proposal = adapter.propose(ev)

        if mode == "ungated":
            before = adapter.dropped
            adapter.force_commit(proposal)
            if adapter.dropped > before and first_drop is None:
                first_drop = t
            committed.append(True)
            continue

        result = gate.evaluate(ev, proposal)
        if result.sat:
            adapter.commit(proposal)
            committed.append(True)
        else:
            committed.append(False)
            if "C2" in result.failed and first_c2 is None:
                first_c2 = t
            if "C3" in result.failed and first_c3 is None:
                first_c3 = t
            adapter.operate(FeedforwardRouter.select(result.failed), ev)

    return adapter, first_c2, first_c3, first_drop, committed


# ---------------------------------------------------------------- prediction 1
def test_lead_time_equals_buffer_over_deficit():
    """C2 fails 12 ticks before the buffer would overflow: buffer / deficit."""
    _, first_c2, _, _, _ = run("freeze")
    _, _, _, first_drop, _ = run("ungated")

    assert first_c2 == OVERLOAD_START
    assert first_drop == OVERLOAD_START + BUFFER // DEFICIT
    assert first_drop - first_c2 == BUFFER // DEFICIT == 12


def test_c3_never_fires_when_the_gate_is_in_front():
    """The overflow C3 would report is prevented, not merely detected."""
    _, _, first_c3, _, _ = run("freeze")
    assert first_c3 is None


# ---------------------------------------------------------------- prediction 2
def test_the_gate_alone_freezes():
    """A refused transition is not applied, so the queue stops growing — and so does
    throughput. Safety without a repair path is a stall."""
    _, _, _, _, committed = run("freeze")
    during = committed[OVERLOAD_START:55]
    assert not any(during), "no commits should occur while C2 fails"
    assert all(committed[:OVERLOAD_START]), "commits should occur before the overload"


# ------------------------------------------------- prediction 3 — FALSIFIED
def test_the_operator_cannot_repair_c2():
    """The falsified prediction, kept as a test so the finding cannot be lost.

    C2 compares the *system's* rate against the world's. No proposal can change
    v_sys, so the operator has nothing to repair: the throttled run is identical to
    the unthrottled one. C2 is the only condition with no proposal-level repair,
    which makes a sustained C2 failure a frame-level problem, not a transition-level
    one.
    """
    _, freeze_c2, _, _, freeze_committed = run("freeze")
    _, respond_c2, _, _, respond_committed = run("respond")

    assert freeze_c2 == respond_c2 == OVERLOAD_START
    assert freeze_committed == respond_committed


# ---------------------------------------------------------------- prediction 4
def test_ungated_overflow_happens_and_the_gate_prevents_it():
    adapter, _, _, first_drop, _ = run("ungated")
    assert first_drop is not None
    assert adapter.dropped > 0

    gated, _, _, gated_drop, _ = run("freeze")
    assert gated_drop is None
    assert gated.dropped == 0


# --------------------------------------------------------------- consequences
def test_permanent_overload_halts_forever():
    """A_t → ∅ and stays there. The correct response is at the frame level."""
    adapter, first_c2, _, _, committed = run("respond", overload_until=None, ticks=120)

    assert first_c2 == OVERLOAD_START
    assert sum(committed[OVERLOAD_START:]) == 0
    assert adapter.dropped == 0
    assert adapter.audit() == ()


def test_transient_overload_recovers_when_it_ends():
    """The operator's real scope: it buys time, and time is enough only if the world
    relents. This is why the halt above is not a bug."""
    _, _, _, _, committed = run("respond", overload_until=55, ticks=80)
    assert not any(committed[OVERLOAD_START:55])
    assert any(committed[55:]), "commits should resume once the deficit closes"


@pytest.mark.parametrize("mode", ["freeze", "respond"])
def test_capacity_obligation_law_holds_literally(mode):
    """inflight ≤ cwnd is obligation ≤ capacity, one level down from ε ≤ ε_max."""
    adapter, _, _, _, _ = run(mode)
    assert 0 <= adapter._inflight <= adapter._cwnd


def test_service_rate_is_the_bottleneck():
    """v_sys is min(cwnd, capacity) — the gate is reading the real rate."""
    adapter = TcpCongestionAdapter(seed=1)
    ev = adapter.observe(0)
    assert ev.v_sys == min(adapter._cwnd, CAPACITY)
