#!/usr/bin/env python3
"""Psychological calibration sweep: what happens as ``ε_max`` is pushed down.

The whitepaper's behavioural claim is not that the gate blocks things — it is
that *defence mechanisms, ideology and procrastination are what a miscalibrated
``ε`` estimator looks like from the outside*. A system that prices every
prospective move as existential stops probing and starts routing. That is a
testable claim about this simulator: lower ``ε_max`` and watch where the cycles go.

If the hypothesis holds, declining ``ε_max`` should shift the routing
distribution away from SAT commits and toward the UNSAT operators — and, per the
selection ladder (``C3 > C5 > C4 > C1 > C2``), the shift should land first on
``CausalInversion``, the operator that answers a ``C4`` failure by retrying
smaller.

``ε_max`` is lowered in both places it lives — the gate's ``C4`` threshold and the
sandbox's refusal ceiling — so the agent's *estimate* of what a probe costs and
its *ability* to pay agree. Sweeping only one of them would model a system that
believes it can afford what it cannot, which is a different (and interesting)
experiment, but not this one.

Run::

    python benchmarks/run_epsilon_sweep.py
    python benchmarks/run_epsilon_sweep.py --seeds 5 --ticks 120
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gps.engine import GatedAgent, RunLedger
from gps.environment import TurbulentEnvironment
from gps.models import LedgerSummary, RoutingMode
from gps.scenario import (
    build_gate,
    build_invariant_layer,
    build_sandbox,
    build_temporal_layer,
)

DEFAULT_SWEEP: tuple[float, ...] = (20.0, 12.0, 8.0, 5.0, 3.0, 1.5)


def run_once(eps_cap: float, seed: int, ticks: int) -> LedgerSummary:
    """One gated run with ``ε_max = eps_cap`` in both the gate and the sandbox."""
    temporal = build_temporal_layer()
    invariants = build_invariant_layer()
    agent = GatedAgent(
        temporal=temporal,
        invariants=invariants,
        gate=build_gate(invariants, eps_cap=eps_cap),
        sandbox=build_sandbox(temporal, invariants, eps_cap=eps_cap),
    )
    ledger = RunLedger(agent.name)
    env = TurbulentEnvironment(seed=seed, horizon=ticks)
    for tick in range(ticks):
        sample, fresh = env.telemetry(tick)
        rec = agent.step(sample, fresh, tick)
        ledger.record(
            rec,
            final_state=temporal.x.vector,
            valid_final_state=invariants.contains(temporal.x.vector),
        )
    return ledger.summary


@dataclass
class Bucket:
    """Mean behaviour at one ``ε_max``."""

    eps_cap: float
    sat_commits: float = 0.0
    valid_commits: float = 0.0
    ruin: float = 0.0
    deadlock: float = 0.0
    eps_burn: float = 0.0
    ruin_adjusted_cost: float = 0.0
    net_cost_per_valid: float = 0.0
    reverts: float = 0.0
    routing: dict[str, float] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.routing is None:
            self.routing = {}

    @property
    def unsat_cycles(self) -> float:
        return sum(self.routing.values())

    @property
    def unsat_share(self) -> float:
        total = self.sat_commits + self.unsat_cycles
        return self.unsat_cycles / total if total else 0.0


def sweep(eps_values: tuple[float, ...], seeds: int, ticks: int) -> list[Bucket]:
    buckets: list[Bucket] = []
    for eps_cap in eps_values:
        summaries = [run_once(eps_cap, seed, ticks) for seed in range(1, seeds + 1)]
        mean = statistics.fmean
        bucket = Bucket(
            eps_cap=eps_cap,
            sat_commits=mean(s.commits for s in summaries),
            valid_commits=mean(s.valid_commits for s in summaries),
            ruin=mean(s.violations for s in summaries),
            deadlock=mean(s.deadlock_cycles for s in summaries),
            eps_burn=mean(s.total_burn for s in summaries),
            ruin_adjusted_cost=mean(s.ruin_adjusted_cost for s in summaries),
            net_cost_per_valid=mean(s.net_cost_per_valid_commit for s in summaries),
            reverts=mean(s.reverts for s in summaries),
            routing={
                mode.value: mean(s.routing_counts.get(mode.value, 0) for s in summaries)
                for mode in RoutingMode
            },
        )
        buckets.append(bucket)
    return buckets


# --------------------------------------------------------------------- render
def render(buckets: list[Bucket], seeds: int, ticks: int) -> list[str]:
    modes = [m.value for m in RoutingMode]
    header = (
        f"  {'ε_max':>6}{'SAT':>7}{'valid':>7}{'ruin':>6}{'dead':>6}{'reverts':>9}"
        f"{'ε burn':>10}{'ruin-adj':>10}{'net/commit':>11}"
        + "".join(f"{m:>20}" for m in modes)
    )
    rule = "  " + "-" * (len(header) - 2)

    lines = [
        "",
        "  Gated Predicate Spaces — ε_max calibration sweep",
        (
            f"  {len(buckets)} ε_max levels x {seeds} seeds x {ticks} ticks"
            "   (mean per run; ε_max lowered in gate C4 and sandbox ceiling together)"
        ),
        "",
        rule,
        header,
        rule,
    ]
    for b in buckets:
        lines.append(
            f"  {b.eps_cap:>6.1f}{b.sat_commits:>7.1f}{b.valid_commits:>7.1f}"
            f"{b.ruin:>6.2f}{b.deadlock:>6.2f}{b.reverts:>9.1f}{b.eps_burn:>10.1f}"
            f"{b.ruin_adjusted_cost:>10.1f}{b.net_cost_per_valid:>11.2f}"
            + "".join(f"{b.routing[m]:>20.1f}" for m in modes)
        )
    lines.append(rule)

    # Share of UNSAT cycles per operator: the shape of the shift.
    lines += ["", "  UNSAT share of routed cycles (%)", rule,
              f"  {'ε_max':>6}{'UNSAT%':>9}" + "".join(f"{m:>20}" for m in modes), rule]
    for b in buckets:
        total = b.unsat_cycles
        shares = [(b.routing[m] / total * 100.0) if total else 0.0 for m in modes]
        lines.append(
            f"  {b.eps_cap:>6.1f}{b.unsat_share * 100:>9.1f}"
            + "".join(f"{s:>20.1f}" for s in shares)
        )
    lines.append(rule)
    return lines


def verdict(buckets: list[Bucket]) -> list[str]:
    """State what the sweep shows, including if it contradicts the hypothesis."""
    high, low = buckets[0], buckets[-1]
    lines = ["", "  What the sweep shows:"]
    lines.append(
        f"    - As ε_max falls from {high.eps_cap:.1f} to {low.eps_cap:.1f}: SAT commits "
        f"{high.sat_commits:.1f} -> {low.sat_commits:.1f}, UNSAT-routed cycles "
        f"{high.unsat_cycles:.1f} -> {low.unsat_cycles:.1f} "
        f"(UNSAT share {high.unsat_share * 100:.0f}% -> {low.unsat_share * 100:.0f}%)."
    )
    lines.append(
        f"    - Integrity: ruin {high.ruin:.2f} -> {low.ruin:.2f} per run; the sandbox "
        "enforces the post-condition at every ε_max, so tightening the budget costs "
        "throughput, not safety."
    )
    inversion = [b.routing[RoutingMode.CAUSAL_INVERSION.value] for b in buckets]
    if inversion[-1] > inversion[0]:
        lines.append(
            f"    - CausalInversion rises from {inversion[0]:.1f} to {inversion[-1]:.1f} "
            "per run — the predicted signature: a system that cannot afford the probe "
            "inverts instead of acting."
        )
    else:
        lines.append(
            f"    - CausalInversion does *not* rise ({inversion[0]:.1f} -> {inversion[-1]:.1f}). "
            "The predicted signature is absent; the ladder answers C4 with inversion, so "
            "this is a result against the hypothesis as stated, not a null one."
        )
    lines.append(
        f"    - Cost: ruin-adjusted cost {high.ruin_adjusted_cost:.1f} -> "
        f"{low.ruin_adjusted_cost:.1f} ε, net {high.net_cost_per_valid:.2f} -> "
        f"{low.net_cost_per_valid:.2f} ε per valid commit."
    )
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--seeds", type=int, default=20, help="seeds per level (default: 20)")
    parser.add_argument("--ticks", type=int, default=240, help="horizon (default: 240)")
    parser.add_argument(
        "--eps", type=float, nargs="+", default=list(DEFAULT_SWEEP), help="ε_max levels"
    )
    parser.add_argument("--json", action="store_true", help="emit the sweep as JSON")
    args = parser.parse_args(argv)

    if args.seeds < 1 or args.ticks < 1:
        parser.error("--seeds and --ticks must be positive")
    if any(v <= 0 for v in args.eps):
        parser.error("ε_max levels must be positive")

    buckets = sweep(tuple(args.eps), args.seeds, args.ticks)

    if args.json:
        print(
            json.dumps(
                {
                    "config": {"seeds": args.seeds, "ticks": args.ticks},
                    "buckets": [
                        {
                            "eps_cap": b.eps_cap,
                            "sat_commits": round(b.sat_commits, 4),
                            "valid_commits": round(b.valid_commits, 4),
                            "ruin": round(b.ruin, 4),
                            "deadlock": round(b.deadlock, 4),
                            "reverts": round(b.reverts, 4),
                            "eps_burn": round(b.eps_burn, 4),
                            "ruin_adjusted_cost": round(b.ruin_adjusted_cost, 4),
                            "net_cost_per_valid_commit": round(b.net_cost_per_valid, 4),
                            "unsat_share": round(b.unsat_share, 4),
                            "routing": {k: round(v, 4) for k, v in b.routing.items()},
                        }
                        for b in buckets
                    ],
                },
                indent=2,
            )
        )
        return 0

    print("\n".join(render(buckets, args.seeds, args.ticks) + verdict(buckets)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
