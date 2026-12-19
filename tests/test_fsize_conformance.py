"""The kernel's capacity limit against the gate's `obligation ≤ capacity`.

`RLIMIT_FSIZE` is enforced by the kernel, not modelled. The gate predicts
`bytes ≤ limit`; the kernel decides; the two are compared around the boundary, where
an off-by-one would show up.
"""

from __future__ import annotations

import pytest

from gps.adapters.base import SchemaGate
from gps.oracles.fsize_limit import FsizeAdapter, kernel_accepts

LIMIT = 100
SIZES = (0, 1, 50, 99, 100, 101, 200)


@pytest.mark.parametrize("n", SIZES)
def test_gate_matches_the_kernel(n):
    adapter = FsizeAdapter(n, LIMIT)
    verdict = SchemaGate(adapter).evaluate(adapter.observe(0), adapter.propose(None)).sat
    assert verdict == kernel_accepts(n, LIMIT), n


def test_the_boundary_is_exactly_the_limit():
    """Not approximately: the kernel admits `limit` bytes and refuses `limit + 1`."""
    assert kernel_accepts(LIMIT, LIMIT)
    assert not kernel_accepts(LIMIT + 1, LIMIT)


def test_the_gate_refuses_before_the_kernel_is_asked():
    """A refused transition never reaches the syscall — that is what feedforward buys."""
    adapter = FsizeAdapter(LIMIT + 1, LIMIT)
    assert not SchemaGate(adapter).evaluate(adapter.observe(0), adapter.propose(None)).sat
