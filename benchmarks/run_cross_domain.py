#!/usr/bin/env python3
"""Cross-domain run: one gate, one ladder, three unrelated state spaces.

Prints the per-domain outcome of the shared loop and, at the end, the single
number that matters for the schema claim: invariant violations across all
domains. Deterministic — same seed, same table.

    python benchmarks/run_cross_domain.py
    python benchmarks/run_cross_domain.py --ticks 240 --seed 7 --json out.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gps.adapters import ADAPTERS, SchemaLoop  # noqa: E402
from gps.models import RoutingMode  # noqa: E402

MODES = [mode.value for mode in RoutingMode]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ticks", type=int, default=120)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()

    rows = []
    for cls in ADAPTERS:
        adapter = cls(seed=args.seed)
        report = SchemaLoop(adapter).run(ticks=args.ticks)
        rows.append(
            {
                "domain": report.domain,
                "sorts": dict(adapter.schema),
                "ticks": report.ticks,
                "commits": report.commits,
                "refusals": report.refusals,
                "epsilon_spent": report.epsilon_spent,
                "epsilon_per_commit": round(report.epsilon_per_commit, 4),
                "violations": list(report.violations),
                "modes": report.modes,
            }
        )

    width = max(len(r["domain"]) for r in rows) + 2
    print(f"\nCross-domain run — {args.ticks} ticks, seed {args.seed}, shared gate and ladder")
    print("=" * 96)
    header = f"{'domain':<{width}}{'commits':>8}{'refusals':>9}{'eps/commit':>12}{'violations':>11}"
    print(header + "  " + " ".join(f"{m[:9]:>10}" for m in MODES))
    print("-" * 96)
    for r in rows:
        cells = "  " + " ".join(f"{r['modes'][m]:>10}" for m in MODES)
        print(
            f"{r['domain']:<{width}}{r['commits']:>8}{r['refusals']:>9}"
            f"{r['epsilon_per_commit']:>12.2f}{len(r['violations']):>11}" + cells
        )
    print("-" * 96)

    total_violations = sum(len(r["violations"]) for r in rows)
    used = {m for r in rows for m, n in r["modes"].items() if n > 0}
    print(f"invariant violations across all domains: {total_violations}")
    print(f"operators exercised: {len(used)}/4 ({', '.join(sorted(used))})")
    print(
        "adapters override the gate or the loop: "
        f"{sum(1 for cls in ADAPTERS if 'evaluate' in cls.__dict__ or 'run' in cls.__dict__)}"
    )

    if args.json:
        args.json.write_text(
            json.dumps(
                {
                    "ticks": args.ticks,
                    "seed": args.seed,
                    "domains": rows,
                    "total_violations": total_violations,
                    "operators_exercised": sorted(used),
                },
                indent=2,
            )
            + "\n"
        , encoding="utf-8")
        print(f"\nwrote {args.json}")

    return 0 if total_violations == 0 and len(used) == 4 else 1


if __name__ == "__main__":
    raise SystemExit(main())
