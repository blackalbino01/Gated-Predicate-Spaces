#!/usr/bin/env python3
"""Forced-false sensitivity: what breaks when a condition can never hold.

``run_ablation.py`` disables a condition by treating it as *satisfied*. That
answers "what does the gate lose without this term?" but not the question the
whitepaper actually asks, which is what happens when a condition is *stuck off*
— permanently false, never satisfiable, no way around it.

The two questions have different answers, and the difference matters:

* Disabled-as-satisfied removes the term from the conjunction. Ruin and deadlock
  both stay at zero across all 32 subsets, so the ablation cannot show a safety
  contribution from any single condition.
* Forced-false keeps the term in the conjunction and pins it to ⊥. The gate can
  then never return SAT, so the router runs every tick. This is the regime in
  which a condition's absence shows up as paralysis, and it is the honest test of
  a "necessary condition" claim.

What the sweep shows is a clean division of labour. Ruin stays at **0.00 in every
row**: the atomic post-condition sandbox, not the gate, is what keeps the state
inside ``∂M_safe``. What a pinned condition costs is admitted acts — ``C1``, ``C2``
and ``C5`` pinned false collapse the loop into open-loop stasis, while ``C3`` and
``C4`` pinned false stall it at zero burn or idle burn respectively.

Run::

    python benchmarks/run_stuck_false.py
    python benchmarks/run_stuck_false.py --seeds 5 --ticks 120     # quick pass
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gps.engine import RUIN_PENALTY, GatedAgent, RunLedger
from gps.environment import TurbulentEnvironment
from gps.models import CycleRecord, LedgerSummary
from gps.scenario import (
    build_gate,
    build_invariant_layer,
    build_sandbox,
    build_temporal_layer,
)

CONDITIONS: tuple[str, ...] = ("C1", "C2", "C3", "C4", "C5")

def run_once(stuck: str | None, seed: int, ticks: int) -> LedgerSummary:
    """One gated run with ``stuck`` pinned permanently false (``None`` = control)."""
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    agent = GatedAgent(
        temporal=temporal,
        invariants=invariants,
        gate=build_gate(invariants, forced_false=() if stuck is None else (stuck,)),
        sandbox=build_sandbox(temporal, invariants),
    )
    ledger = RunLedger(agent.name)
    env = TurbulentEnvironment(seed=seed, horizon=ticks)
    for tick in range(ticks):
        sample, fresh = env.telemetry(tick)
        rec: CycleRecord = agent.step(sample, fresh, tick)
        ledger.record(
            rec,
            final_state=temporal.x.vector,
            valid_final_state=invariants.contains(temporal.x.vector),
        )
    return ledger.summary


@dataclass
class Row:
    """Mean metrics for one pinned condition across seeds."""

    stuck: str | None
    ruin_cycles: float = 0.0
    ruin_events: float = 0.0
    deadlock_cycles: float = 0.0
    valid_commits: float = 0.0
    epsilon_burn: float = 0.0
    total_burn: float = 0.0
    ruin_adjusted_cost: float = 0.0
    stall_cycles: float = 0.0
    reverts: float = 0.0
    route: str = "-"
    routes: dict[str, int] = field(default_factory=dict)
    extras: dict[str, float] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return "none (control)" if self.stuck is None else f"{self.stuck} pinned ⊥"


def sweep(seeds: int, ticks: int, verbose: bool = True) -> list[Row]:
    rows: list[Row] = []
    modes: tuple[str | None, ...] = (None, *CONDITIONS)
    for index, stuck in enumerate(modes, start=1):
        summaries = [run_once(stuck, seed, ticks) for seed in range(1, seeds + 1)]
        mean = statistics.fmean
        # Measured, not assumed: the dominant operator is whatever the ledger
        # actually recorded, so a change to the routing table shows up here.
        counts: Counter[str] = Counter()
        for summary in summaries:
            counts.update(summary.routing_counts)
        row = Row(
            stuck=stuck,
            ruin_cycles=mean(s.violations for s in summaries),
            ruin_events=mean(s.ruin_events for s in summaries),
            deadlock_cycles=mean(s.deadlock_cycles for s in summaries),
            valid_commits=mean(s.valid_commits for s in summaries),
            epsilon_burn=mean(s.epsilon_burn for s in summaries),
            total_burn=mean(s.total_burn for s in summaries),
            ruin_adjusted_cost=mean(s.ruin_adjusted_cost for s in summaries),
            stall_cycles=mean(s.stall_cycles for s in summaries),
            reverts=mean(s.reverts for s in summaries),
            route=counts.most_common(1)[0][0] if counts else "-",
            routes=dict(counts),
        )
        rows.append(row)
        if verbose:
            print(
                f"  [{index:>2}/{len(modes)}] {row.name:<16}"
                f" ruin={row.ruin_cycles:>6.2f} dead={row.deadlock_cycles:>7.2f}"
                f" valid={row.valid_commits:>7.2f} eps={row.epsilon_burn:>8.2f}"
                f" stall={row.stall_cycles:>7.2f}",
                file=sys.stderr,
            )
    return rows


# --------------------------------------------------------------------- render
HEADER = (
    f"  {'condition':<18}{'ruin':>7}{'deadlock':>10}{'valid':>8}"
    f"{'eps burn':>10}{'ruin-adj':>10}{'stall':>8}   {'dominant route':<16}"
)


def render(rows: list[Row], ticks: int, seeds: int) -> list[str]:
    rule = "  " + "-" * (len(HEADER) - 2)
    lines = [
        "",
        "  Gated Predicate Spaces — forced-false sensitivity",
        (
            f"  {len(rows)} configurations x {seeds} seeds x {ticks} ticks"
            f"   ruin_penalty={RUIN_PENALTY:.0f} ε/cycle"
        ),
        "  one condition pinned permanently false; sandbox, router and manifolds held fixed",
        "",
        rule,
        HEADER,
        rule,
    ]
    for row in rows:
        lines.append(
            f"  {row.name:<18}{row.ruin_cycles:>7.2f}{row.deadlock_cycles:>10.2f}"
            f"{row.valid_commits:>8.2f}{row.epsilon_burn:>10.2f}"
            f"{row.ruin_adjusted_cost:>10.2f}{row.stall_cycles:>8.2f}"
            f"   {row.route:<16}"
        )
    lines.append(rule)

    control = rows[0]
    stalled = [r for r in rows[1:] if r.deadlock_cycles > control.deadlock_cycles + 1.0]
    starved = [r for r in rows[1:] if r.deadlock_cycles <= control.deadlock_cycles + 1.0]

    lines += ["", "  What the sweep shows:"]
    lines.append(
        "    - Ruin stays "
        f"{min(r.ruin_cycles for r in rows):.2f} in every row, including the control: the "
        "atomic post-condition sandbox is what keeps the state inside ∂M_safe, not the gate."
    )
    if stalled:
        lines.append(
            "    - Pinning "
            f"{', '.join(r.stuck or '' for r in stalled)} false produces open-loop stasis: "
            f"{min(r.deadlock_cycles for r in stalled):.0f}-{max(r.deadlock_cycles for r in stalled):.0f} "
            "deadlock cycles per run and zero valid commits, because the router fires every "
            "tick and nothing is ever committed."
        )
    if starved:
        detail = "; ".join(
            f"{r.stuck} spends {r.total_burn:.1f} ε total ({r.epsilon_burn:.1f} probe, "
            f"{r.total_burn - r.epsilon_burn:.1f} idle)"
            for r in starved
        )
        lines.append(
            "    - Pinning "
            f"{' or '.join(r.stuck or '' for r in starved)} false starves the loop instead of "
            f"deadlocking it: zero valid commits, {detail}. Nothing is ever affordable or "
            "permitted, so the system is inert rather than looping."
        )
    lines.append(
        f"    - Control: {control.valid_commits:.1f} valid commits, "
        f"{control.epsilon_burn:.1f} ε, {control.stall_cycles:.1f} stalled cycles."
    )
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--seeds", type=int, default=20, help="seeds per configuration (default: 20)")
    parser.add_argument("--ticks", type=int, default=240, help="horizon (default: 240)")
    parser.add_argument("--json", action="store_true", help="emit the table as JSON")
    args = parser.parse_args(argv)

    if args.seeds < 1 or args.ticks < 1:
        parser.error("--seeds and --ticks must be positive")

    rows = sweep(args.seeds, args.ticks)

    if args.json:
        print(
            json.dumps(
                {
                    "config": {
                        "seeds": args.seeds,
                        "ticks": args.ticks,
                        "ruin_penalty": RUIN_PENALTY,
                        "mode": "forced_false",
                    },
                    "rows": [
                        {
                            "stuck_condition": r.stuck,
                            "ruin_cycles": round(r.ruin_cycles, 4),
                            "ruin_events": round(r.ruin_events, 4),
                            "deadlock_cycles": round(r.deadlock_cycles, 4),
                            "valid_commits": round(r.valid_commits, 4),
                            "epsilon_burn": round(r.epsilon_burn, 4),
                            "total_burn": round(r.total_burn, 4),
                            "ruin_adjusted_cost": round(r.ruin_adjusted_cost, 4),
                            "stall_cycles": round(r.stall_cycles, 4),
                            "reverts": round(r.reverts, 4),
                            "dominant_route": r.route,
                        }
                        for r in rows
                    ],
                },
                indent=2,
            )
        )
        return 0

    print("\n".join(render(rows, args.ticks, args.seeds)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
