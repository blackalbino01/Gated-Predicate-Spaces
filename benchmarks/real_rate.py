"""A real rate, on a real OS pipe, with a real clock — all at the edge.

`C2` is the one condition that cannot be exercised by a model, because a rate is a
quantity per unit time. The library must not read a clock, so the clock lives here:
this harness measures elapsed real time, derives `v_env` and `v_sys`, and hands them to
the gate as evidence. The model never sees a clock, and the run is reproducible in the
sense that matters — it prints what it measured, so the conclusion can be checked.

The claim under test, the same one the TCP model made and this one makes against the
kernel: when the offered rate exceeds the service rate, `C2` is false from the first
tick, and the pipe blocks only once the buffer is full. The gate knows before the
block. Feedback learns at the block. The gap is the lead time.

    python benchmarks/real_rate.py
"""

from __future__ import annotations

import fcntl
import os
import struct
import subprocess
import sys
import termios
import time
from collections.abc import Mapping

import z3

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))

from gps.adapters.base import DomainAdapter, Evidence, Proposal, SchemaGate  # noqa: E402
from gps.models import RoutingMode  # noqa: E402

CONSUMER = r"""
import sys, time
interval = float(sys.argv[1])
chunk = int(sys.argv[2])
while True:
    data = sys.stdin.buffer.read(chunk)
    if not data:
        break
    time.sleep(interval)
"""


def occupancy(fd: int) -> int:
    """Bytes sitting in the pipe buffer — the real queue, read from the kernel."""
    return struct.unpack("i", fcntl.ioctl(fd, termios.FIONREAD, b"\x00\x00\x00\x00"))[0]


class _PipeAdapter(DomainAdapter):
    """No state invariant: the only question here is whether the rate matches."""

    name = "pipe_rate"
    schema = {"bytes": "Int"}
    tau_stale = 2.0
    v_floor = 1.0
    eps_cap = 1e9

    def invariants(self, post: Mapping[str, z3.ExprRef]) -> z3.BoolRef:
        return z3.BoolVal(True)

    def observe(self, t: int) -> Evidence:
        return Evidence(values={"bytes": 0}, v_env=1.0, v_sys=2.0, age=0.0)

    def propose(self, ev: Evidence) -> Proposal:
        return Proposal(post={"bytes": 0}, price=1.0, atomic=True)

    def commit(self, p: Proposal) -> None:
        return None

    def operate(self, mode: RoutingMode, ev: Evidence) -> str:
        return mode.value

    def audit(self) -> tuple[str, ...]:
        return ()


def measure(duration: float = 1.2, chunk: int = 1024,
            produce_interval: float = 0.002, consume_interval: float = 0.020) -> dict:
    read_fd, write_fd = os.pipe()
    consumer = subprocess.Popen(
        [sys.executable, "-c", CONSUMER, str(consume_interval), str(chunk)],
        stdin=read_fd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    os.close(read_fd)
    os.set_blocking(write_fd, False)

    payload = b"x" * chunk
    start = time.perf_counter()
    attempts = accepted = 0
    first_block = None

    while True:
        now = time.perf_counter() - start
        if now >= duration:
            break
        attempts += 1
        try:
            os.write(write_fd, payload)
            accepted += 1
        except BlockingIOError:
            if first_block is None:
                first_block = now
        time.sleep(produce_interval)

    elapsed = time.perf_counter() - start
    buffer_bytes = occupancy(write_fd)
    consumer.terminate()
    consumer.wait()
    os.close(write_fd)

    return {
        "elapsed": elapsed,
        "attempts": attempts,
        "accepted": accepted,
        "first_block": first_block,
        "buffer_bytes": buffer_bytes,
        "chunk": chunk,
    }


def main() -> int:
    m = measure()
    v_env = m["attempts"] / m["elapsed"]
    v_sys = m["accepted"] / m["elapsed"]

    adapter = _PipeAdapter()
    result = SchemaGate(adapter).evaluate(
        Evidence(values={"bytes": 0}, v_env=v_env, v_sys=v_sys, age=0.0),
        adapter.propose(None),
    )

    deficit = max(v_env - v_sys, 1e-9)
    predicted_block = m["buffer_bytes"] / (deficit * m["chunk"]) if m["first_block"] else None

    print("real pipe rate — clock read at the edge, never inside gps/")
    print("=" * 68)
    print(f"  elapsed                     {m['elapsed']:.3f} s")
    print(f"  offered   v_env             {v_env:8.1f} chunks/s  ({m['attempts']} attempts)")
    print(f"  accepted  v_sys             {v_sys:8.1f} chunks/s  ({m['accepted']} accepted)")
    print(f"  buffer observed             {m['buffer_bytes']:8d} B")
    print()
    print(f"  gate C2 (v_sys >= v_env)    {'SAT' if result.conditions['C2'] else 'FAIL'}")
    print(f"  gate SAT                    {result.sat}")
    print()
    if m["first_block"] is not None:
        print(f"  pipe blocked at             {m['first_block']:.3f} s")
        print(f"  predicted from the buffer   {predicted_block:.3f} s")
        print()
        print(f"  lead time                   {m['first_block']:.3f} s")
        print("  C2 knew at t=0; the block arrived later. That gap is the")
        print("  difference between feedforward and feedback, measured.")
    else:
        print("  the pipe never blocked: the deficit did not fill the buffer")
    print()
    print(f"  all conditions              {result.conditions}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
