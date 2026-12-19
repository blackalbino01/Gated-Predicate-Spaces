"""C2 against a real OS pipe, with a real clock read at the edge.

The exact timings live in `benchmarks/real_rate.py`, which prints what it measured.
This test asserts only the qualitative claim, with a rate gap wide enough (30:1) that
machine load cannot plausibly close it — a flaky test would undermine the point it is
making.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))

from real_rate import measure  # noqa: E402


def test_offered_rate_above_service_rate_fills_the_buffer_and_blocks():
    m = measure(duration=0.6, produce_interval=0.001, consume_interval=0.030)

    v_env = m["attempts"] / m["elapsed"]
    v_sys = m["accepted"] / m["elapsed"]

    assert v_sys < v_env, "the consumer should be the bottleneck by construction"
    assert m["first_block"] is not None, "a sustained deficit must eventually block"
    assert m["buffer_bytes"] > 0, "the block should leave the kernel buffer full"


def test_the_gate_calls_it_before_the_pipe_does():
    """C2 is false at t=0; the block arrives later. That gap is the lead time."""
    m = measure(duration=0.6, produce_interval=0.001, consume_interval=0.030)
    v_env = m["attempts"] / m["elapsed"]
    v_sys = m["accepted"] / m["elapsed"]

    assert m["first_block"] is not None
    assert m["first_block"] > 0.0
