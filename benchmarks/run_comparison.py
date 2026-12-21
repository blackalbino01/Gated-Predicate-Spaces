#!/usr/bin/env python3
"""Deterministic three-way benchmark: naive, clamped-budget, and gated agents.

All three agents run against the *same* telemetry stream from
:class:`gps.environment.TurbulentEnvironment` — identical spikes, traps,
overloads, dropouts and noise — and each keeps its own invariant library and
ground state.

The comparison is staged so that each column adds exactly one capability:

=====================  ==========  ========  ======================  ==========
agent                  knows M1    clamps    M2 intersection         gate + T_k
=====================  ==========  ========  ======================  ==========
Naive baseline         yes         no        no                      no
Clamped-budget         yes         yes       no                      no
GPS gated              yes         yes       yes                     yes
=====================  ==========  ========  ======================  ==========

So the difference between columns 1 and 2 is "clamp and budget"; between 2 and 3
it is the five-condition gate, the protected-state intersection and feedforward
routing. Whatever the gated loop wins over the clamped baseline is attributable
to the mechanisms the whitepaper actually claims.

Ruin is *priced*: every cycle spent outside ``∂M_safe`` costs ``ruin_penalty`` ε
on top of what was burned. Without that charge, "0 violations at a 6% cost in
admitted acts" compares two quantities that are not commensurable.

Run::

    python benchmarks/run_comparison.py
    python benchmarks/run_comparison.py --ticks 400 --seed 11 --json
    python benchmarks/run_comparison.py --hard-stop
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gps.engine import (
    DEFAULT_IDLE_COST,
    RUIN_PENALTY,
    WATCHDOG_LIMIT,
    ClampedBaselineAgent,
    GatedAgent,
    NaiveBaselineAgent,
    RunLedger,
)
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

LABEL_WIDTH = 40
COLUMN_WIDTH = 26


@dataclass
class RunResult:
    """One agent's full run: per-cycle records plus the aggregate ledger."""

    summary: LedgerSummary
    records: list[CycleRecord]


def _drive(agent, env: TurbulentEnvironment, ticks: int, hard_stop: bool) -> RunResult:
    """Run any agent against ``env`` and accumulate its ledger."""
    temporal = agent.temporal
    invariants = agent.invariants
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
        if hard_stop and rec.violation:
            ledger.summary.hard_stopped = True
            break
    return RunResult(ledger.summary, records)


def run_gps(env: TurbulentEnvironment, ticks: int, hard_stop: bool = False) -> RunResult:
    """Execute the full gated loop."""
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    agent = GatedAgent(
        temporal=temporal,
        invariants=invariants,
        gate=build_gate(invariants),
        sandbox=build_sandbox(temporal, invariants),
    )
    return _drive(agent, env, ticks, hard_stop)


def run_naive(env: TurbulentEnvironment, ticks: int, hard_stop: bool = False) -> RunResult:
    """Execute the blocking ``IF-TRUE`` control loop."""
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    agent = NaiveBaselineAgent(temporal=temporal, invariants=invariants)
    return _drive(agent, env, ticks, hard_stop)


def run_clamped(env: TurbulentEnvironment, ticks: int, hard_stop: bool = False) -> RunResult:
    """Execute the matched-capability control loop (clamp + fixed budget)."""
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    agent = ClampedBaselineAgent(temporal=temporal, invariants=invariants)
    return _drive(agent, env, ticks, hard_stop)


#: Backwards-compatible alias for the blocking baseline.
run_baseline = run_naive


# --------------------------------------------------------------------- render
def _row(label: str, *cells: str) -> str:
    body = "".join(f"{cell:<{COLUMN_WIDTH}}" for cell in cells)
    return f"  {label:<{LABEL_WIDTH}}{body}"


def _rule(char: str = "-") -> str:
    return "  " + char * (LABEL_WIDTH + 3 * COLUMN_WIDTH)


def render_comparison(
    naive: LedgerSummary, clamped: LedgerSummary, gps: LedgerSummary
) -> list[str]:
    """Build the terminal summary table."""
    cells = (naive, clamped, gps)
    lines = [
        "",
        _rule("="),
        _row("METRIC", *(s.agent for s in cells)),
        _rule("="),
        _row("1. Invariant violations (cycles)", *(str(s.violations) for s in cells)),
        _row("   Ruin events (entry into ruin)", *(str(s.ruin_events) for s in cells)),
        _row("2. Deadlock / infinite-loop cycles", *(str(s.deadlock_cycles) for s in cells)),
        _row("   Stalled cycles (total)", *(str(s.stall_cycles) for s in cells)),
        _row("   Longest stall run", *(str(s.max_stall_run) for s in cells)),
        _row("3. Probe burn (epsilon)", *(f"{s.epsilon_burn:.2f}" for s in cells)),
        _row("   Idle cost of waiting", *(f"{s.idle_burn:.2f}" for s in cells)),
        _row("   Total burn", *(f"{s.total_burn:.2f}" for s in cells)),
        _row(
            f"   Ruin cost ({RUIN_PENALTY:.0f} ε/violation)",
            *(f"{s.ruin_cost:.2f}" for s in cells),
        ),
        _row("   RUIN-ADJUSTED COST", *(f"{s.ruin_adjusted_cost:.2f}" for s in cells)),
        _row("4. Valid task completions", *(str(s.valid_commits) for s in cells)),
        _row("   SAT commits (total)", *(str(s.commits) for s in cells)),
        _row("   of which productive", *(str(s.productive_commits) for s in cells)),
        _row("   of which ruinous (invalid)", *(str(s.violations) for s in cells)),
        _row("   Atomic reverts (rollbacks)", *(str(s.reverts) for s in cells)),
        _row("   ε per valid commit", *(f"{s.epsilon_per_valid_commit:.2f}" for s in cells)),
        _row(
            "   NET COST per valid commit",
            *(f"{s.net_cost_per_valid_commit:.2f}" for s in cells),
        ),
        _row(
            "   Gate verdicts SAT / UNSAT",
            *(f"{s.gate_sat} / {s.gate_unsat}" for s in cells),
        ),
        _row(
            "   Final state",
            *(("valid" if s.valid_final_state else "INVALID") for s in cells),
        ),
        _row("   Survived (no ruin cycle)", *(("yes" if s.survived else "no") for s in cells)),
        _rule("="),
    ]
    if any(s.hard_stopped for s in cells):
        lines.append(
            _row(
                "   Survival (ticks before hard stop)",
                *(str(s.survival_ticks) for s in cells),
            )
        )
    return lines


def render_routing(summary: LedgerSummary) -> list[str]:
    counts = summary.routing_counts
    cells = [f"{mode.value}={counts.get(mode.value, 0)}" for mode in RoutingMode]
    return ["", "  UNSAT feedforward operators exercised (GPS):", "    " + "   ".join(cells)]


def render_timeline(
    env: TurbulentEnvironment,
    naive: RunResult,
    clamped: RunResult,
    gps: RunResult,
    ticks: int,
) -> list[str]:
    """Show agent decisions on representative disturbance ticks."""
    interesting: list[int] = []
    for episode in env.episodes:
        interesting.extend(
            [episode.start, min(episode.start + (episode.end - episode.start) // 2, ticks - 1)]
        )
    interesting = sorted({t for t in interesting if 0 <= t < ticks})[:10]

    lines = ["", "  Event log (representative ticks):"]
    lines.append(
        f"    {'tick':>4}  {'disturbance':<10}  {'naive':<26}  {'clamped':<26}  {'gps':<26}"
    )
    for tick in interesting:
        cells = [
            _describe(result.records[tick] if tick < len(result.records) else None)
            for result in (naive, clamped, gps)
        ]
        lines.append(
            f"    {tick:>4}  {env.disturbance_at(tick):<10}  "
            + "  ".join(f"{cell:<26}" for cell in cells)
        )
    return lines


def _describe(rec: CycleRecord | None) -> str:
    if rec is None:
        return "-"
    if rec.violation:
        return "COMMIT -> VIOLATION"
    if rec.committed:
        return "commit (valid)"
    if rec.mode is not None:
        return f"{rec.mode.value}" + ("" if rec.stalled else " (steered)")
    if rec.stalled:
        return "WAIT (no progress)"
    return "idle"


def render_config(ticks: int, seed: int, hard_stop: bool) -> list[str]:
    return [
        "",
        "  Gated Predicate Spaces — three-way comparison",
        (
            f"  ticks={ticks}  seed={seed}  ε_max/probe={EPS_CAP}"
            f"  ε_window={EPS_WINDOW} ticks/{EPS_WINDOW_BUDGET:.0f} ε (rolling)"
            f"  idle_cost={DEFAULT_IDLE_COST}  watchdog_limit={WATCHDOG_LIMIT}"
            f"  ruin_penalty={RUIN_PENALTY:.0f}"
        ),
        f"  initial state={INITIAL_STATE}  manifolds=M1 solvency envelope, M2 protected core",
        "  determinism: seeded telemetry, no wall clock, no network, no LLM calls"
        + ("  [hard stop at first ruin]" if hard_stop else ""),
    ]


def render_verdict(
    naive: LedgerSummary, clamped: LedgerSummary, gps: LedgerSummary
) -> list[str]:
    """Interpret the table without overclaiming."""
    lines = ["", "  Reading the table:"]
    lines.append(
        f"    - Integrity: naive spent {naive.violations} cycles ruined, clamped "
        f"{clamped.violations}, gated {gps.violations}. Clamping keeps the state inside "
        "M1 but knows nothing about M2's protected floor; the gate is what does."
    )
    lines.append(
        f"    - Liveness: naive lost {naive.deadlock_cycles} cycles to open-loop waiting "
        f"(longest run {naive.max_stall_run}); clamped {clamped.deadlock_cycles}; gated "
        f"{gps.deadlock_cycles} (longest run {gps.max_stall_run}, watchdog-bounded)."
    )
    lines.append(
        f"    - Priced cost: naive {naive.ruin_adjusted_cost:.1f} ε, clamped "
        f"{clamped.ruin_adjusted_cost:.1f} ε, gated {gps.ruin_adjusted_cost:.1f} ε "
        f"({gps.net_cost_per_valid_commit:.2f} ε vs {clamped.net_cost_per_valid_commit:.2f} ε "
        "per valid commit against the matched baseline)."
    )
    gap = clamped.valid_commits - gps.valid_commits
    if gap > 0:
        lines.append(
            f"    - Throughput: the clamped baseline landed {clamped.valid_commits} valid "
            f"commits vs {gps.valid_commits} for the gate, a {gap}-commit gap. That gap is "
            "the price of verification; whether it is smaller than the ruin it prevents is "
            "what the ruin-adjusted column answers."
        )
    else:
        lines.append(
            f"    - Admitted acts: the gate landed {gps.valid_commits} valid commits vs "
            f"{clamped.valid_commits} for the clamped baseline — no cost in admitted acts "
            "at this horizon."
        )
    lines.append(
        f"    - Feedforward routing: {sum(gps.routing_counts.values())} UNSAT cycles steered "
        "by the four T_k operators, without halting and without touching M."
    )
    return lines


# ----------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--ticks", type=int, default=240, help="simulation horizon (default: 240)")
    parser.add_argument("--seed", type=int, default=7, help="environment seed (default: 7)")
    parser.add_argument("--hard-stop", action="store_true", help="stop a run at its first ruin")
    parser.add_argument("--json", action="store_true", help="emit machine-readable summaries")
    args = parser.parse_args(argv)

    if args.ticks < 1:
        parser.error("--ticks must be positive")

    env = TurbulentEnvironment(seed=args.seed, horizon=args.ticks)
    naive = run_naive(env, args.ticks, args.hard_stop)
    clamped = run_clamped(env, args.ticks, args.hard_stop)
    gps = run_gps(env, args.ticks, args.hard_stop)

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
                        "ruin_penalty": RUIN_PENALTY,
                        "hard_stop": args.hard_stop,
                    },
                    "naive": naive.summary.model_dump(),
                    "clamped": clamped.summary.model_dump(),
                    "gps": gps.summary.model_dump(),
                },
                indent=2,
                default=str,
            )
        )
        return 0

    lines: list[str] = []
    lines += render_config(args.ticks, args.seed, args.hard_stop)
    lines += render_comparison(naive.summary, clamped.summary, gps.summary)
    lines += render_routing(gps.summary)
    lines += render_timeline(env, naive, clamped, gps, args.ticks)
    lines += render_verdict(naive.summary, clamped.summary, gps.summary)
    lines.append("")
    print("\n".join(lines))

    ok = (
        gps.summary.violations == 0
        and gps.summary.deadlock_cycles == 0
        and gps.summary.commits > 0
    )
    print(
        f"  GPS invariant check: violations=0 deadlocks=0 commits>0 -> {'PASS' if ok else 'FAIL'}"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
