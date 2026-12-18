#!/usr/bin/env python3
"""Full ``2^5 = 32`` condition ablation of the five-condition gate.

The whitepaper claims that an update fires iff ``C1 ∧ C2 ∧ C3 ∧ C4 ∧ C5``. That
is a claim about a conjunction, so it is testable by dropping terms: run the same
loop, on the same telemetry, with every subset of the five conditions enabled and
see what each one actually buys.

A disabled condition is treated as *satisfied*, not as permanently false — the
question is what the gate loses without it, not what happens when it is stuck
off. Everything else is held fixed: same manifolds, same sandbox, same router,
same seeds, same horizon.

Ranking is by ``ruin_adjusted_cost`` (total ε burn plus the priced cost of every
ruined cycle), because that is the only column in which safety and throughput are
commensurable.

Run::

    python benchmarks/run_ablation.py
    python benchmarks/run_ablation.py --seeds 5 --ticks 120      # quick pass
"""

from __future__ import annotations

import argparse
import itertools
import json
import statistics
import sys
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
ALL = frozenset(CONDITIONS)
EMPTY = frozenset()


def label(subset: frozenset[str]) -> str:
    """Human-readable subset name: ``all``, ``none``, ``C1+C2``, ``all−C3``."""
    if subset == ALL:
        return "all (C1..C5)"
    if not subset:
        return "none (no gate)"
    if len(subset) == len(ALL) - 1:
        missing = next(iter(ALL - subset))
        return f"all-C{missing[1]}"
    return "+".join(sorted(subset))


def subsets() -> list[frozenset[str]]:
    """All 32 subsets, ordered by size then lexicographically."""
    out: list[frozenset[str]] = []
    for size in range(len(CONDITIONS) + 1):
        for combo in itertools.combinations(CONDITIONS, size):
            out.append(frozenset(combo))
    return out


def run_once(subset: frozenset[str], seed: int, ticks: int) -> LedgerSummary:
    """One gated run with exactly ``subset`` of the conditions enforced."""
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    agent = GatedAgent(
        temporal=temporal,
        invariants=invariants,
        gate=build_gate(invariants, enabled=subset),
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
    """Mean metrics for one subset across seeds."""

    subset: frozenset[str]
    ruin_cycles: float = 0.0
    ruin_events: float = 0.0
    deadlock_cycles: float = 0.0
    valid_commits: float = 0.0
    total_eps: float = 0.0
    ruin_adjusted_cost: float = 0.0
    net_cost_per_valid: float = 0.0
    reverts: float = 0.0
    seeds_survived: int = 0
    runs: int = 0
    extras: dict[str, float] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return label(self.subset)


def ablate(seeds: int, ticks: int, verbose: bool = True) -> list[Row]:
    rows: list[Row] = []
    combos = subsets()
    for index, subset in enumerate(combos, start=1):
        summaries = [run_once(subset, seed, ticks) for seed in range(1, seeds + 1)]
        mean = statistics.fmean
        row = Row(
            subset=subset,
            ruin_cycles=mean(s.violations for s in summaries),
            ruin_events=mean(s.ruin_events for s in summaries),
            deadlock_cycles=mean(s.deadlock_cycles for s in summaries),
            valid_commits=mean(s.valid_commits for s in summaries),
            total_eps=mean(s.total_burn for s in summaries),
            ruin_adjusted_cost=mean(s.ruin_adjusted_cost for s in summaries),
            net_cost_per_valid=mean(s.net_cost_per_valid_commit for s in summaries),
            reverts=mean(s.reverts for s in summaries),
            seeds_survived=sum(1 for s in summaries if s.survived),
            runs=len(summaries),
        )
        rows.append(row)
        if verbose:
            print(
                f"  [{index:>2}/{len(combos)}] {row.name:<14}"
                f" ruin={row.ruin_cycles:>6.2f} dead={row.deadlock_cycles:>6.2f}"
                f" valid={row.valid_commits:>7.2f} eps={row.total_eps:>8.2f}"
                f" adj={row.ruin_adjusted_cost:>9.2f}",
                file=sys.stderr,
            )
    return rows


# --------------------------------------------------------------------- render
HEADER = (
    f"  {'rank':<5}{'gate':<14}{'ruin':>7}{'dead':>7}{'valid':>8}"
    f"{'eps':>10}{'ruin-adj':>11}{'net/commit':>12}{'reverts':>9}{'survived':>10}"
)


def render(rows: list[Row], ticks: int, seeds: int) -> list[str]:
    ranked = sorted(rows, key=lambda r: (r.ruin_adjusted_cost, -r.valid_commits))
    by_name = {r.name: r for r in rows}

    lines = [
        "",
        "  Gated Predicate Spaces — 2^5 condition ablation",
        (
            f"  {len(rows)} subsets x {seeds} seeds x {ticks} ticks"
            f"   ruin_penalty={RUIN_PENALTY:.0f} ε/cycle"
        ),
        "  disabled condition = treated as satisfied; sandbox, router and manifolds held fixed",
        "",
        "  ALL SUBSETS, RANKED BY RUIN-ADJUSTED COST",
        "  " + "-" * (len(HEADER) - 2),
        HEADER,
        "  " + "-" * (len(HEADER) - 2),
    ]
    for rank, row in enumerate(ranked, start=1):
        lines.append(
            f"  {rank:<5}{row.name:<14}{row.ruin_cycles:>7.2f}{row.deadlock_cycles:>7.2f}"
            f"{row.valid_commits:>8.2f}{row.total_eps:>10.2f}{row.ruin_adjusted_cost:>11.2f}"
            f"{row.net_cost_per_valid:>12.2f}{row.reverts:>9.2f}"
            f"{row.seeds_survived:>5}/{row.runs:<4}"
        )
    lines.append("  " + "-" * (len(HEADER) - 2))

    def section(title: str, names: list[str]) -> None:
        rule = "  " + "-" * (len(HEADER) - 2)
        lines.extend(["", f"  {title}", rule, HEADER, rule])
        for name in names:
            row = by_name.get(name)
            if row is None:
                continue
            lines.append(
                f"  {'-':<5}{row.name:<14}{row.ruin_cycles:>7.2f}{row.deadlock_cycles:>7.2f}"
                f"{row.valid_commits:>8.2f}{row.total_eps:>10.2f}{row.ruin_adjusted_cost:>11.2f}"
                f"{row.net_cost_per_valid:>12.2f}{row.reverts:>9.2f}"
                f"{row.seeds_survived:>5}/{row.runs:<4}"
            )
        lines.append("  " + "-" * (len(HEADER) - 2))

    section("SINGLE-CONDITION GATES", [label(frozenset({c})) for c in CONDITIONS])
    section(
        "LEAVE-ONE-OUT (the conjunction minus one term)",
        [label(ALL - {c}) for c in CONDITIONS],
    )
    section("REFERENCE POINTS", [label(ALL), label(EMPTY)])

    full = by_name[label(ALL)]
    worst_single = max(
        (by_name[label(frozenset({c}))] for c in CONDITIONS),
        key=lambda r: r.ruin_adjusted_cost,
    )
    lines += ["", "  What the ablation shows:"]
    lines.append(
        f"    - Full conjunction: ruin {full.ruin_cycles:.2f}/run, deadlock "
        f"{full.deadlock_cycles:.2f}, {full.valid_commits:.1f} valid commits, "
        f"ruin-adjusted {full.ruin_adjusted_cost:.1f} ε."
    )
    lines.append(
        f"    - Cheapest single condition: "
        f"{min((by_name[label(frozenset({c}))] for c in CONDITIONS), key=lambda r: r.ruin_adjusted_cost).name}"
        f"; most expensive: {worst_single.name} at {worst_single.ruin_adjusted_cost:.1f} ε."
    )
    survivors = [r for r in rows if r.seeds_survived == r.runs]
    lines.append(
        f"    - Subsets that survived every seed: "
        f"{', '.join(sorted(r.name for r in survivors)) if survivors else 'none'}."
    )
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--seeds", type=int, default=20, help="seeds per subset (default: 20)")
    parser.add_argument("--ticks", type=int, default=240, help="horizon (default: 240)")
    parser.add_argument("--json", action="store_true", help="emit the ranked table as JSON")
    args = parser.parse_args(argv)

    if args.seeds < 1 or args.ticks < 1:
        parser.error("--seeds and --ticks must be positive")

    rows = ablate(args.seeds, args.ticks)

    if args.json:
        print(
            json.dumps(
                {
                    "config": {"seeds": args.seeds, "ticks": args.ticks, "ruin_penalty": RUIN_PENALTY},
                    "rows": [
                        {
                            "gate": r.name,
                            "conditions": sorted(r.subset),
                            "ruin_cycles": round(r.ruin_cycles, 4),
                            "ruin_events": round(r.ruin_events, 4),
                            "deadlock_cycles": round(r.deadlock_cycles, 4),
                            "valid_commits": round(r.valid_commits, 4),
                            "total_eps": round(r.total_eps, 4),
                            "ruin_adjusted_cost": round(r.ruin_adjusted_cost, 4),
                            "net_cost_per_valid_commit": round(r.net_cost_per_valid, 4),
                            "reverts": round(r.reverts, 4),
                            "seeds_survived": r.seeds_survived,
                            "runs": r.runs,
                        }
                        for r in sorted(rows, key=lambda r: r.ruin_adjusted_cost)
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
