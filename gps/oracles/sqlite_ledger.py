"""sqlite3 as an independent decision procedure.

The adapters in :mod:`gps.adapters` are models of domains. This is not a model: it is
the engine itself. The gate decides, and then sqlite is asked to execute the same
decision. Every case where the two disagree is counted, because that count is the
only thing here that can be wrong in an interesting way.

The invariant is written twice, deliberately and separately: once as SQL DDL that
sqlite enforces, once as a Z3 predicate over the post-state. Agreement is evidence
that the Z3 encoding captures the engine's semantics; disagreement is a defect in
one of the two readings, and it is reported rather than smoothed over.
"""

from __future__ import annotations

import random
import sqlite3
from collections.abc import Callable, Mapping
from pathlib import Path

import z3

from ..adapters.base import DomainAdapter, Evidence, Proposal
from ..models import RoutingMode

DDL = """
CREATE TABLE IF NOT EXISTS orders (
    sku TEXT PRIMARY KEY,
    qty INTEGER NOT NULL CHECK (qty >= 1 AND qty <= 10)
)
"""

QTY_CHOICES = (-1, 0, 1, 5, 10, 11)
SKUS = ("A", "B", "C", "D", "E")

WorldHook = Callable[[int, "SqliteLedgerAdapter"], bool]


class SqliteLedgerAdapter(DomainAdapter):
    """Gate in front of a real table. `commit` is the actual INSERT."""

    name = "sqlite_ledger"
    SKUS = SKUS
    schema = {"qty": "Int", "present": "Bool"}
    tau_stale = 2.0
    v_floor = 0.5
    eps_cap = 100.0  # C4 is vacuous here: one statement has constant cost

    def __init__(
        self,
        path: str | Path,
        seed: int = 7,
        track_freshness: bool = True,
        world_hook: WorldHook | None = None,
        turnover: bool = True,
    ) -> None:
        self._conn = sqlite3.connect(str(path), isolation_level=None)
        self._conn.execute(DDL)
        self._rng = random.Random(seed)
        self._track_freshness = track_freshness
        self._world_hook = world_hook
        self._turnover = turnover
        self._t = 0
        self._snapshot: frozenset[str] = frozenset()
        self._age = 0.0
        self._pending: tuple[str, int] | None = None

        self.false_positives = 0  # gate said SAT, sqlite refused
        self.false_negatives = 0  # gate refused, sqlite would have accepted
        self.commits = 0
        self.refusals = 0

    # ------------------------------------------------------------------ C3
    def invariants(self, post: Mapping[str, z3.ExprRef]) -> z3.BoolRef:
        return z3.And(
            post["qty"] >= z3.IntVal(1),
            post["qty"] <= z3.IntVal(10),
            z3.Not(post["present"]),
        )

    # -------------------------------------------------------------- runtime
    def observe(self, t: int) -> Evidence:
        self._t = t
        # Orders are fulfilled and leave the table, so keys become available again.
        if self._turnover and self._rng.random() < 0.35:
            self._conn.execute(
                "DELETE FROM orders WHERE sku = (SELECT sku FROM orders ORDER BY sku LIMIT 1)"
            )
        self._snapshot = frozenset(row[0] for row in self._conn.execute("SELECT sku FROM orders"))
        self._age = 0.0
        if self._world_hook is not None and self._world_hook(t, self):
            # The world moved after the read. A system that tracks freshness says so.
            self._age = 3.0 if self._track_freshness else 0.0
        return Evidence(values={"qty": 0, "present": False}, v_env=1.0, v_sys=2.0, age=self._age)

    def propose(self, ev: Evidence) -> Proposal:
        # Deterministic key choice so that a test can make the world take exactly the
        # key the agent is about to use.
        sku = SKUS[self._t % len(SKUS)]
        qty = self._rng.choice(QTY_CHOICES)
        self._pending = (sku, qty)
        return Proposal(
            post={"qty": qty, "present": sku in self._snapshot},
            price=1.0,
            atomic=True,
            note=f"{sku}:{qty}",
        )

    def commit(self, p: Proposal) -> None:
        assert self._pending is not None
        sku, qty = self._pending
        try:
            self._conn.execute("INSERT INTO orders(sku, qty) VALUES (?, ?)", (sku, qty))
        except sqlite3.IntegrityError:
            self.false_positives += 1
            return
        self.commits += 1

    def operate(self, mode: RoutingMode, ev: Evidence) -> str:
        self.refusals += 1
        return f"{mode.value}: {self._pending}"

    def audit(self) -> tuple[str, ...]:
        return tuple(
            f"bad_row:{sku}"
            for sku, qty in self._conn.execute("SELECT sku, qty FROM orders")
            if not 1 <= qty <= 10
        )

    # ------------------------------------------------------------ the world
    def world_insert(self, sku: str, qty: int = 5) -> bool:
        """Another writer takes a key. Returns True if the world actually changed."""
        try:
            self._conn.execute("INSERT INTO orders(sku, qty) VALUES (?, ?)", (sku, qty))
            return True
        except sqlite3.IntegrityError:
            return False

    def would_accept(self, sku: str, qty: int) -> bool:
        """Ask sqlite directly, without going through the gate."""
        try:
            self._conn.execute("INSERT INTO orders(sku, qty) VALUES (?, ?)", (sku, qty))
        except sqlite3.IntegrityError:
            return False
        self._conn.execute("DELETE FROM orders WHERE sku = ?", (sku,))
        return True
