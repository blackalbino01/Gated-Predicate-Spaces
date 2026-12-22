"""One decision at a time per process: z3's default context is process-global and not thread-safe.

Two decisions at once abort the interpreter or corrupt the solver, so the gate refuses concurrency
instead of corrupting. Sequential decisions are safe from any thread, which is what the second test
establishes: the same twelve ticks give the same twelve verdicts on the importing thread and on a
worker thread.
"""

from __future__ import annotations

import threading

from gps.adapters import ADAPTERS, SchemaGate
from gps.unsat_router import FeedforwardRouter


def _verdicts(cls, ticks: int = 12) -> list[bool]:
    adapter = cls(seed=7)
    gate = SchemaGate(adapter)
    out: list[bool] = []
    for t in range(ticks):
        ev = adapter.observe(t)
        proposal = adapter.propose(ev)
        result = gate.evaluate(ev, proposal)
        out.append(result.sat)
        if result.sat:
            adapter.commit(proposal)
        else:
            adapter.operate(FeedforwardRouter.select(result.failed), ev)
    return out


def test_concurrent_decisions_are_refused():
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def work(cls) -> None:
        try:
            barrier.wait()
            _verdicts(cls, 1)
        except BaseException as exc:  # noqa: BLE001 - the point is what comes back
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(cls,)) for cls in ADAPTERS[:2]]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors, "two threads decided at once instead of one refusing"
    assert all(isinstance(e, RuntimeError) for e in errors)
    assert "concurrently" in str(errors[0])


def test_serialised_decisions_agree_across_threads():
    for cls in ADAPTERS:
        on_main = _verdicts(cls)
        on_worker: list[bool] = []
        thread = threading.Thread(target=lambda c=cls: on_worker.extend(_verdicts(c)))
        thread.start()
        thread.join()
        assert on_worker == on_main
