"""Command line for the three things the framework is for.

    gps domains                      what can be run
    gps decide scheduler -n 20       run a domain and print each decision
    gps frame --all                  is every adapter's stability check able to fire
    gps vocabulary rows.json         is a failure vocabulary totally classified

Exit status is 0 when the answer is yes and 1 when it is no, so each command can gate a build.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .adapters import ADAPTERS
from .adapters.base import DomainAdapter, SchemaLoop
from .decision_log import DecisionLog
from .diagnose import audit_frame, format_audit
from .vocabulary import CATEGORIES, RESIDUE, Entry, audit


def _domains() -> dict[str, type[DomainAdapter]]:
    return {cls(seed=1).name: cls for cls in ADAPTERS}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gps", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("domains", help="list the adapters and their schemas")

    decide = sub.add_parser("decide", help="run a domain and print each decision")
    decide.add_argument("domain")
    decide.add_argument("-n", "--ticks", type=int, default=20)
    decide.add_argument("--seed", type=int, default=1)
    decide.add_argument("--log", type=Path, default=None,
                        help="append the decisions to this JSON Lines file")

    frame = sub.add_parser("frame", help="audit the declared frame inputs")
    frame.add_argument("domain", nargs="?", default=None)
    frame.add_argument("--all", action="store_true")
    frame.add_argument("--seed", type=int, default=1)
    frame.add_argument("--ticks", type=int, default=120)

    vocab = sub.add_parser("vocabulary", help="audit a failure vocabulary")
    vocab.add_argument("file", type=Path,
                       help='JSON list of {"code", "bucket", "reason", "also"}')
    return parser


def _cmd_domains(_: argparse.Namespace) -> int:
    for name, cls in _domains().items():
        adapter = cls(seed=1)
        print(f"{name:16} {', '.join(sorted(adapter.schema))}")
    return 0


def _cmd_decide(args: argparse.Namespace) -> int:
    domains = _domains()
    if args.domain not in domains:
        print(f"unknown domain {args.domain!r}; try: {', '.join(domains)}", file=sys.stderr)
        return 2

    log = DecisionLog(args.log) if args.log else DecisionLog()
    report = SchemaLoop(domains[args.domain](seed=args.seed), log=log).run(ticks=args.ticks)

    print(f"{'t':>4} {'verdict':8} {'conditions':12} {'mode':20} {'cost':>6} {'epoch':>5}")
    for rec in log:
        verdict = "ADMIT" if rec.admitted else "REFUSE"
        conditions = ",".join(rec.conditions) or "-"
        print(f"{rec.tick:>4} {verdict:8} {conditions:12} {rec.mode or '-':20} "
              f"{rec.cost:6.2f} {rec.frame_epoch:>5}")

    admitted, refused = log.counts()
    print(f"\n{report.ticks} ticks, {admitted} admitted, {refused} refused, "
          f"epsilon {report.epsilon_spent:.2f}, {report.frame_moves} frame moves, "
          f"{len(report.violations)} violations")
    return 1 if report.violations else 0


def _cmd_frame(args: argparse.Namespace) -> int:
    domains = _domains()
    names = list(domains) if args.all or args.domain is None else [args.domain]
    for name in names:
        if name not in domains:
            print(f"unknown domain {name!r}; try: {', '.join(domains)}", file=sys.stderr)
            return 2

    failures = 0
    for name in names:
        result = audit_frame(domains[name](seed=args.seed), ticks=args.ticks)
        print(format_audit(result))
        print()
        failures += not result.ok
    return 1 if failures else 0


def _cmd_vocabulary(args: argparse.Namespace) -> int:
    rows = [Entry(**row) for row in json.loads(args.file.read_text(encoding="utf-8"))]
    report = audit(rows)

    print(f"{report.total} entries")
    for category in (*CATEGORIES, RESIDUE):
        print(f"  {category:14} {report.counts.get(category, 0):>4}  {report.share(category):6.1%}")
    print(f"  {'unclassified':14} {len(report.unclassified):>4}")
    print(f"  {'unexplained':14} {len(report.unexplained):>4}")
    print(f"  {'adjudicated':14} {len(report.adjudicated):>4}")
    if report.residue:
        print(f"\nresidue: {', '.join(report.residue)}")
    if report.unclassified:
        print(f"unclassified: {', '.join(report.unclassified)}")
    if report.unexplained:
        print(f"no reason given: {', '.join(report.unexplained)}")
    print("\npartition holds" if report.ok else "\npartition does not hold")
    return 0 if report.ok else 1


COMMANDS = {
    "domains": _cmd_domains,
    "decide": _cmd_decide,
    "frame": _cmd_frame,
    "vocabulary": _cmd_vocabulary,
}


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    return COMMANDS[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
