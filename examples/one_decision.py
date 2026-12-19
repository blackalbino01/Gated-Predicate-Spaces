"""One decision, end to end: two proposals through the same gate.

This is the smallest complete use of the framework. A proposal is supplied by hand
rather than generated, so that the two cases differ only in the post-state.

    python examples/one_decision.py
"""

from __future__ import annotations

import sys
from pathlib import Path

try:
    from gps.adapters import FlashLoanAdapter
    from gps.adapters.base import Proposal, SchemaGate
    from gps.unsat_router import FeedforwardRouter
except ModuleNotFoundError:  # running from a checkout without `pip install -e .`
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from gps.adapters import FlashLoanAdapter
    from gps.adapters.base import Proposal, SchemaGate
    from gps.unsat_router import FeedforwardRouter

FEE = 100.9


def show(label: str, adapter, gate, ev, proposal) -> None:
    result = gate.evaluate(ev, proposal)
    verdict = "ADMIT" if result.sat else "REFUSE"
    failed = ",".join(result.failed) if result.failed else "-"
    print(f"{label:<26} {verdict:<7} failed={failed:<12} cost={result.epsilon:.2f}")

    if not result.sat:
        mode = FeedforwardRouter.select(result.failed)
        print(f"{'':<26} routed to {mode.value}")


def main() -> int:
    adapter = FlashLoanAdapter(seed=7)
    gate = SchemaGate(adapter)
    ev = adapter.observe(0)

    print(f"evidence  age={ev.age}  v_env={ev.v_env}  v_sys={ev.v_sys}")
    print(f"budget    eps_cap={adapter.eps_cap}")
    print()

    # The post-state keeps the invariant: capital never goes negative.
    show("keeps the invariant", adapter, gate, ev,
         Proposal(post={"capital": 5.0, "fee_due": FEE, "blocks_left": 3},
                  price=1.0, atomic=True))

    # The same shape, but the round trip would end underwater.
    show("ends underwater", adapter, gate, ev,
         Proposal(post={"capital": -3.0, "fee_due": FEE, "blocks_left": 0},
                  price=1.0, atomic=True))

    # Affordable, but the probe is priced above the budget.
    show("probe over budget", adapter, gate, ev,
         Proposal(post={"capital": 5.0, "fee_due": FEE, "blocks_left": 3},
                  price=adapter.eps_cap * 2, atomic=True))

    print()
    print("Nothing was discarded: each refusal carries the conditions that failed,")
    print("and the router maps that set to one operator deterministically.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
