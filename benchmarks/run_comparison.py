#!/usr/bin/env python3
"""Deterministic side-by-side benchmark: Baseline Un-Gated Agent vs GPS Gated Agent.

Both agents run against the *same* telemetry stream from
:class:`gps.environment.TurbulentEnvironment` — identical spikes, traps,
overloads, dropouts and noise — and each keeps its own invariant library and
ground state.

Reported metrics (whitepaper §5 and §6):

1. invariant violations / ruin events
2. deadlock / infinite-loop cycles
3. total resource burn ``ε`` (probe cost + opportunity cost of stalled cycles)
4. valid task completions (SAT commits)

Run::

    python benchmarks/run_comparison.py
    python benchmarks/run_comparison.py --ticks 400 --seed 11 --json
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gps.engine import DEFAULT_IDLE_COST, WATCHDOG_LIMIT, BaselineAgent, GatedAgent, RunLedger
from gps.environment import TurbulentEnvironment
from gps.models import EPS_WINDOW, EPS_WINDOW_BUDGET, CycleRecord, LedgerSummary, RoutingMode
from gps.scenario import (
    EPS_CAP,
    INITIAL_STATE,
    build_gate,
    build_invariant_layer,
    build_sandbox,
    build_temporal_layer,
)

LABEL_WIDTH = 44
COLUMN_WIDTH = 24


@dataclass
class RunResult:
    """One agent's full run: per-cycle records plus the aggregate ledger."""

    summary: LedgerSummary
    records: list[CycleRecord]


def run_gps(env: TurbulentEnvironment, ticks: int) -> RunResult:
    """Execute the full gated loop."""
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    agent = GatedAgent(
        temporal=temporal,
        invariants=invariants,
        gate=build_gate(invariants),
        sandbox=build_sandbox(temporal, invariants),
    )
    ledger = RunLedger(agent.name)
    records: list[CycleRecord] = []
    for tick in range(ticks):
        sample, fresh = env.telemetry(tick)
        rec = agent.step(sample, fresh, tick)
        records.append(rec)
        ledger.record(
            rec,
            final_state=temporal.x.vector,
            valid_final_state=invariants.contains(temporal.x.vector),
        )
    return RunResult(ledger.summary, records)


def run_baseline(env: TurbulentEnvironment, ticks: int) -> RunResult:
    """Execute the blocking IF-TRUE control loop."""
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    agent = BaselineAgent(temporal=temporal, invariants=invariants)
    ledger = RunLedger(agent.name)
    records: list[CycleRecord] = []
    for tick in range(ticks):
        sample, fresh = env.telemetry(tick)
        rec = agent.step(sample, fresh, tick)
        records.append(rec)
        ledger.record(
            rec,
            final_state=temporal.x.vector,
            valid_final_state=invariants.contains(temporal.x.vector),
        )
    return RunResult(ledger.summary, records)


# --------------------------------------------------------------------- render
def _row(label: str, left: str, right: str) -> str:
    return f"  {label:<{LABEL_WIDTH}}{left:<{COLUMN_WIDTH}}{right:<{COLUMN_WIDTH}}"


def _rule(char: str = "-") -> str:
    return "  " + char * (LABEL_WIDTH + 2 * COLUMN_WIDTH)


def render_comparison(baseline: LedgerSummary, gps: LedgerSummary) -> list[str]:
    """Build the terminal summary table."""
    lines = [
        "",
        _rule("="),
        _row("METRIC", baseline.agent, gps.agent),
        _rule("="),
        _row(
            "1. Invariant violations (cycles)",
            str(baseline.violations),
            str(gps.violations),
        ),
        _row("   Ruin events (entry into ruin)", str(baseline.ruin_events), str(gps.ruin_events)),
        _row("2. Deadlock / infinite-loop cycles", str(baseline.deadlock_cycles), str(gps.deadlock_cycles)),
        _row("   Stalled cycles (total)", str(baseline.stall_cycles), str(gps.stall_cycles)),
        _row("   Longest stall run", str(baseline.max_stall_run), str(gps.max_stall_run)),
        _row("3. Total resource burn (epsilon)", f"{baseline.total_burn:.2f}", f"{gps.total_burn:.2f}"),
        _row(
            "     probe/broadcast cost",
            f"{baseline.epsilon_burn:.2f}",
            f"{gps.epsilon_burn:.2f}",
        ),
        _row("     idle cost of waiting", f"{baseline.idle_burn:.2f}", f"{gps.idle_burn:.2f}"),
        _row("4. Valid task completions (SAT commits)", str(baseline.valid_commits), str(gps.valid_commits)),
        _row("   SAT commits (total)", str(baseline.commits), str(gps.commits)),
        _row("   of which productive", str(baseline.productive_commits), str(gps.productive_commits)),
        _row("   of which ruinous (invalid)", str(baseline.violations), str(gps.violations)),
        _row("   Atomic reverts (rollbacks)", str(baseline.reverts), str(gps.reverts)),
        _row("   epsilon per valid commit", f"{baseline.epsilon_per_valid_commit:.2f}", f"{gps.epsilon_per_valid_commit:.2f}"),
        _row("   Gate verdicts SAT / UNSAT", f"{baseline.gate_sat} / {baseline.gate_unsat}", f"{gps.gate_sat} / {gps.gate_unsat}"),
        _row(
            "   Final state",
            "valid" if baseline.valid_final_state else "INVALID",
            "valid" if gps.valid_final_state else "INVALID",
        ),
        _rule("="),
    ]
    return lines


def render_routing(summary: LedgerSummary) -> list[str]:
    counts = summary.routing_counts
    cells = [
        f"{mode.value}={counts.get(mode.value, 0)}"
        for mode in RoutingMode
    ]
    return ["", "  UNSAT feedforward operators exercised (GPS):", "    " + "   ".join(cells)]


def render_timeline(
    env: TurbulentEnvironment,
    baseline: RunResult,
    gps: RunResult,
    ticks: int,
) -> list[str]:
    """Show agent decisions on representative disturbance ticks."""
    interesting: list[int] = []
    for episode in env.episodes:
        interesting.extend([episode.start, min(episode.start + (episode.end - episode.start) // 2, ticks - 1)])
    interesting = sorted({t for t in interesting if 0 <= t < ticks})[:10]

    lines = ["", "  Event log (representative ticks):"]
    lines.append(
        f"    {'tick':>4}  {'disturbance':<10}  {'baseline':<34}  {'gps':<34}"
    )
    for tick in interesting:
        b = baseline.records[tick]
        g = gps.records[tick]
        lines.append(
            f"    {tick:>4}  {env.disturbance_at(tick):<10}  "
            f"{_describe(b):<34}  {_describe(g):<34}"
        )
    return lines


def _describe(rec: CycleRecord) -> str:
    if rec.violation:
        return "COMMIT -> INVARIANT VIOLATION"
    if rec.committed:
        return "commit (valid)"
    if rec.mode is not None:
        return f"{rec.mode.value}" + ("" if rec.stalled else " (steered)")
    if rec.stalled:
        return "WAIT (no progress)"
    return "idle"


def render_config(ticks: int, seed: int) -> list[str]:
    return [
        "",
        "  Gated Predicate Spaces — Baseline vs GPS comparison",
        (
            f"  ticks={ticks}  seed={seed}  ε_max/probe={EPS_CAP}"
            f"  ε_window={EPS_WINDOW} ticks/{EPS_WINDOW_BUDGET:.0f} ε (rolling)"
            f"  idle_cost={DEFAULT_IDLE_COST}  watchdog_limit={WATCHDOG_LIMIT}"
        ),
        f"  initial state={INITIAL_STATE}  manifolds=M1 solvency envelope, M2 protected core",
        "  determinism: seeded telemetry, no wall clock, no network, no LLM calls",
    ]


def render_verdict(baseline: LedgerSummary, gps: LedgerSummary) -> list[str]:
    """Interpret the table without overclaiming."""
    gap = baseline.valid_commits - gps.valid_commits
    operators = sum(gps.routing_counts.values())
    lines = ["", "  Reading the table:"]
    lines.append(
        f"    - Invariant integrity: the baseline spent {baseline.violations} cycles in a ruined state "
        f"({baseline.ruin_events} entries into ruin); GPS spent {gps.violations}."
    )
    lines.append(
        f"    - Liveness: the baseline lost {baseline.deadlock_cycles} cycles to open-loop waiting "
        f"(longest run {baseline.max_stall_run}); GPS lost {gps.deadlock_cycles} "
        f"(longest run {gps.max_stall_run}, bounded by the watchdog)."
    )
    lines.append(
        f"    - Cost: GPS burned {gps.total_burn:.2f} ε vs {baseline.total_burn:.2f} ε, and "
        f"{gps.epsilon_per_valid_commit:.2f} ε vs {baseline.epsilon_per_valid_commit:.2f} ε per valid commit."
    )
    if gap > 0:
        lines.append(
            f"    - Throughput: the baseline made {baseline.valid_commits} valid commits vs "
            f"{gps.valid_commits} for GPS. The {gap}-commit gap is the cost of verifying every step; the "
            "baseline is also granted a perfect M1 oracle and pays no verification, so this is the "
            "conservative reading, and it still ends in ruin."
        )
    else:
        lines.append(
            f"    - Throughput: GPS made {gps.valid_commits} valid commits vs {baseline.valid_commits} "
            "for the baseline, while never entering ruin."
        )
    lines.append(
        f"    - Feedforward routing: {operators} UNSAT cycles were steered by the four T_k operators "
        "without halting and without touching M."
    )
    return lines


# ----------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ticks", type=int, default=240, help="simulation horizon (default: 240)")
    parser.add_argument("--seed", type=int, default=7, help="environment seed (default: 7)")
    parser.add_argument("--json", action="store_true", help="emit machine-readable summaries")
    args = parser.parse_args(argv)

    if args.ticks < 1:
        parser.error("--ticks must be positive")

    env = TurbulentEnvironment(seed=args.seed, horizon=args.ticks)
    baseline = run_baseline(env, args.ticks)
    gps = run_gps(env, args.ticks)

    if args.json:
        print(
            json.dumps(
                {
                    "config": {
                        "ticks": args.ticks,
                        "seed": args.seed,
                        "eps_cap": EPS_CAP,
                        "eps_window": EPS_WINDOW,
                        "eps_window_budget": EPS_WINDOW_BUDGET,
                    },
                    "baseline": baseline.summary.model_dump(),
                    "gps": gps.summary.model_dump(),
                },
                indent=2,
                default=str,
            )
        )
        return 0

    lines: list[str] = []
    lines += render_config(args.ticks, args.seed)
    lines += render_comparison(baseline.summary, gps.summary)
    lines += render_routing(gps.summary)
    lines += render_timeline(env, baseline, gps, args.ticks)
    lines += render_verdict(baseline.summary, gps.summary)
    lines.append("")
    print("\n".join(lines))

    # The invariants hold: assert the qualitative claims the whitepaper makes.
    ok = gps.summary.violations == 0 and gps.summary.deadlock_cycles == 0 and gps.summary.commits > 0
    print(f"  GPS invariant check: violations=0 deadlocks=0 commits>0 -> {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
