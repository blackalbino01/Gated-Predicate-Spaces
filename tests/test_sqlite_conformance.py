"""sqlite3 as the oracle: the gate's verdict against the engine's.

Predictions were committed in ``docs/prereg/sqlite3.md`` before this file existed.
Two kinds of check:

* exhaustive — every (table state, key, quantity) triple in a small state space, the
  gate's verdict compared with what sqlite actually does;
* dynamic — the same comparison under a world that moves between the agent's read and
  its write, which is where a gate without freshness goes wrong.
"""

from __future__ import annotations

import pytest

from gps.adapters import SchemaLoop
from gps.adapters.base import Proposal, SchemaGate
from gps.oracles.sqlite_ledger import QTY_CHOICES, SKUS, SqliteLedgerAdapter

STATES = ((), ("A",), ("A", "B"))


def _adapter(tmp_path, name="t.db", **kw) -> SqliteLedgerAdapter:
    return SqliteLedgerAdapter(tmp_path / name, seed=1, turnover=False, **kw)


@pytest.mark.parametrize("present", STATES)
@pytest.mark.parametrize("qty", QTY_CHOICES)
def test_gate_matches_sqlite_exhaustively(tmp_path, present, qty):
    """Prediction 1: the Z3 predicate and the SQL CHECK agree on every case."""
    adapter = _adapter(tmp_path)
    for sku in present:
        adapter.world_insert(sku, 5)

    ev = adapter.observe(0)
    gate = SchemaGate(adapter)

    for sku in SKUS:
        proposal = Proposal(post={"qty": qty, "present": sku in present}, price=1.0, atomic=True)
        verdict = gate.evaluate(ev, proposal).sat
        assert verdict == adapter.would_accept(sku, qty), (sku, qty, present)


def test_no_false_positives_over_a_long_run(tmp_path):
    """Prediction 1, dynamically: the gate never admits what sqlite refuses."""
    adapter = SqliteLedgerAdapter(tmp_path / "run.db", seed=5)
    report = SchemaLoop(adapter).run(ticks=200)

    assert adapter.false_positives == 0
    assert report.violations == ()
    assert adapter.commits > 0 and adapter.refusals > 0


def test_c4_is_vacuous_here(tmp_path):
    """Prediction 2: one statement has constant cost, so nothing is ever unaffordable."""
    adapter = SqliteLedgerAdapter(tmp_path / "c4.db", seed=5)
    report = SchemaLoop(adapter).run(ticks=200)
    assert report.modes["CausalInversion"] == 0


def test_stale_snapshot_produces_false_positives(tmp_path):
    """Prediction 3: without freshness tracking, the gate admits a taken key."""
    def world(t, adapter):
        return adapter.world_insert(adapter.SKUS[t % len(adapter.SKUS)], qty=5)

    adapter = SqliteLedgerAdapter(
        tmp_path / "stale.db", seed=1, track_freshness=False, world_hook=world
    )
    SchemaLoop(adapter).run(ticks=60)
    assert adapter.false_positives > 0


def test_freshness_tracking_removes_them(tmp_path):
    """Prediction 3, other half: C1 catches exactly the cases the world moved."""
    def world(t, adapter):
        return adapter.world_insert(adapter.SKUS[t % len(adapter.SKUS)], qty=5)

    adapter = SqliteLedgerAdapter(
        tmp_path / "fresh.db", seed=1, track_freshness=True, world_hook=world
    )
    report = SchemaLoop(adapter).run(ticks=60)

    assert adapter.false_positives == 0
    assert report.modes["TemporalDelay"] > 0


def test_ablation_is_the_only_difference(tmp_path):
    """Same world, same seed: freshness tracking is the single changed variable."""
    def world(t, adapter):
        return adapter.world_insert(adapter.SKUS[t % len(adapter.SKUS)], qty=5)

    blind = SqliteLedgerAdapter(tmp_path / "blind.db", seed=1, track_freshness=False, world_hook=world)
    SchemaLoop(blind).run(ticks=60)

    aware = SqliteLedgerAdapter(tmp_path / "aware.db", seed=1, track_freshness=True, world_hook=world)
    SchemaLoop(aware).run(ticks=60)

    assert blind.false_positives > 0
    assert aware.false_positives == 0
