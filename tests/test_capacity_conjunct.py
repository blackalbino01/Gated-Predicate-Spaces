"""The capacity conjunct of each region, refused in every domain.

Proposition 1 says each region contains an inequality between a quantity the act obliges and a
quantity the state supplies. Two of the four regions write it directly and two write it as a
non-negativity bound on the remainder, so the claim is about the conjunct and not about the
orientation it happens to be written in. The paper prints it as a claim about the gate refusing a
breach, so it is asserted here rather than described: for each domain, a post-state that breaches
that conjunct is refused with C3 in the failure set, while the adapter's own proposal at the same
tick is not.

The control inside each case matters. A test that only asserts the breach is refused would pass
against an adapter whose region refuses everything, so each case first finds a tick where the
adapter's own proposal is inside M and then varies only the breaching quantity.
"""

from __future__ import annotations

import pytest

from gps.adapters import ADAPTERS, SchemaGate
from gps.adapters.base import Proposal

SEED = 7

# The quantity each region bounds, breached by one step past the bound it is given. In
# tool_agent `tokens >= 0` is committed spend <= balance; in flash_loan `capital >= 0` is the loss
# the act may take against the capital held. Both are the capacity relation, rearranged.
BREACHES = {
    "flash_loan": lambda ev: {
        "capital": -1.0,
        "fee_due": ev.values["fee_due"],
        "blocks_left": 1,
    },
    "scheduler": lambda ev: {
        "queue": ev.values["capacity"] + 1,
        "slack": 0,
        "capacity": ev.values["capacity"],
    },
    "tool_agent": lambda ev: {
        "tokens": -1,
        "retries": 0,
        "conforms": True,
    },
    "tcp_congestion": lambda ev: {
        "queue": 0,
        "inflight": ev.values["cwnd"] + 1,
        "cwnd": ev.values["cwnd"],
    },
}


@pytest.mark.parametrize("cls", ADAPTERS, ids=lambda c: c.name)
def test_capacity_breach_is_refused(cls):
    adapter = cls(seed=SEED)
    gate = SchemaGate(adapter)
    breach = BREACHES[cls.name]

    for t in range(8):
        ev = adapter.observe(t)
        own = adapter.propose(ev)
        if "C3" in gate.evaluate(ev, own).failed:
            continue
        bad = Proposal(post=breach(ev), price=own.price, atomic=own.atomic, note="breach")
        result = gate.evaluate(ev, bad)
        assert "C3" in result.failed, f"{cls.name}: breach admitted at t={t}"
        assert not result.sat
        return

    pytest.fail(f"{cls.name}: no tick where the adapter's own proposal is inside M")
