#!/usr/bin/env python3
"""Assert the paper's numbers against the code that produces them.

Table 4 of ``docs/Gated_Predicate_Spaces.pdf`` and the prose around it make
a couple of dozen quantitative claims. A claim in a paper is only worth what its
reproduction costs, so this script re-runs every experiment at the configuration
the paper states, compares the measured value with the printed one, and exits
non-zero if any of them drift.

The comparisons are deterministic — fixed seeds, no wall clock, no network — so
the tolerances here are for rounding, not for noise.

Run::

    python benchmarks/verify_paper.py          # everything, ~9 min
    python benchmarks/verify_paper.py --quick  # skip the 640-run ablation
"""

from __future__ import annotations

import argparse
import pathlib
import re
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

BENCH = Path(__file__).resolve().parent


@dataclass
class Claim:
    """One figure as printed in the paper, next to what the code says."""

    where: str
    what: str
    printed: float
    measured: float
    tol: float = 0.06
    unit: str = ""
    lo: float | None = None
    hi: float | None = None

    @property
    def ok(self) -> bool:
        if self.lo is not None and self.hi is not None:
            # The paper states the bounds to one decimal place.
            return self.lo <= round(self.measured, 1) <= self.hi
        return abs(self.measured - self.printed) <= self.tol


def run(script: str, *args: str) -> dict:
    out = subprocess.run(
        [sys.executable, str(BENCH / script), "--json", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(out.stdout)


def comparison_claims() -> list[Claim]:
    d = run("run_comparison.py", "--ticks", "240", "--seed", "7")
    naive, clamped, gps = d["naive"], d["clamped"], d["gps"]

    def net(a: dict) -> float:
        # Ruin is priced per ruined cycle, not per entry into ruin.
        valid = a["commits"] - a["violations"]
        return (a["epsilon_burn"] + a["idle_burn"] + a["ruin_penalty"] * a["violations"]) / valid

    c = [
        Claim("Table 4", "gated ruin cycles", 0.0, gps["ruin_events"], 0.0),
        Claim("Table 4", "gated net ε per valid commit", 1.08, net(gps), 0.005),
        Claim("Table 4", "naive net ε per valid commit", 7.46, net(naive), 0.005),
        Claim("Table 4", "clamped net ε per valid commit", 6.53, net(clamped), 0.005),
        Claim("measured", "naive invariant-violation cycles", 17.0, naive["violations"], 0.0),
        Claim("measured", "naive ruin events", 4.0, naive["ruin_events"], 0.0),
        Claim("measured", "clamped invariant-violation cycles", 17.0, clamped["violations"], 0.0),
        Claim("measured", "clamped ruin events", 4.0, clamped["ruin_events"], 0.0),
        Claim("measured", "cost reduction vs clamped", 6.0, net(clamped) / net(gps),
              lo=6.0, hi=6.9, unit="×"),
        Claim("measured", "cost reduction vs naive", 6.9, net(naive) / net(gps),
              lo=6.0, hi=6.9, unit="×"),
    ]
    return c


def ablation_claims() -> list[Claim]:
    d = run("run_ablation.py", "--seeds", "20", "--ticks", "240")
    rows = d["rows"]
    by = {tuple(sorted(r["conditions"])): r for r in rows}
    full = by[("C1", "C2", "C3", "C4", "C5")]
    no_gate = by[()]
    no_c3 = by[("C1", "C2", "C4", "C5")]
    c345 = by[("C3", "C4", "C5")]
    c3_only = by[("C3",)]

    penalty = no_c3["ruin_adjusted_cost"] - full["ruin_adjusted_cost"]
    cut = 100 * penalty / no_c3["ruin_adjusted_cost"]
    gap = 100 * (full["ruin_adjusted_cost"] - c345["ruin_adjusted_cost"]) / c345["ruin_adjusted_cost"]

    return [
        Claim("measured", "cheapest single condition (C3)", 198.1, c3_only["ruin_adjusted_cost"], 0.06, "ε"),
        Claim("measured", "no gate", 236.1, no_gate["ruin_adjusted_cost"], 0.06, "ε"),
        Claim("measured", "full conjunction", 157.6, full["ruin_adjusted_cost"], 0.06, "ε"),
        Claim("measured", "C3∧C4∧C5", 155.8, c345["ruin_adjusted_cost"], 0.06, "ε"),
        Claim("measured", "full vs best subset", 1.2, gap, 0.06, "%"),
        Claim("measured", "reverts with C3 removed", 17.9, no_c3["reverts"], 0.06),
        Claim("Table 4", "reverts with C3 active", 0.0, full["reverts"], 0.0),
        Claim("measured", "burn cost of removing C3", 27.2, penalty, 0.06, "ε"),
        Claim("measured", "burn penalty of removing C3", 17.3, 100 * penalty / full["ruin_adjusted_cost"], 0.06, "%"),
        Claim("Table 4", "burn cut by activating C3", 14.7, cut, 0.06, "%"),
    ]


def sweep_claims() -> list[Claim]:
    d = run("run_epsilon_sweep.py", "--seeds", "20", "--ticks", "240")
    at = {b["eps_cap"]: b["routing"] for b in d["buckets"]}
    return [
        Claim("Table 4", "CausalInversion above the cliff", 6.1, at[3.0]["CausalInversion"], 0.06),
        Claim("Table 4", "CausalInversion at ε_max=1.5", 71.2, at[1.5]["CausalInversion"], 0.06),
        Claim("Table 4", "ActiveAvoidance above the cliff", 20.2, at[3.0]["ActiveAvoidance"], 0.06),
        Claim("Table 4", "ActiveAvoidance at ε_max=1.5", 2.1, at[1.5]["ActiveAvoidance"], 0.06),
    ]


def stuck_claims() -> list[Claim]:
    d = run("run_stuck_false.py", "--seeds", "20", "--ticks", "240")
    rows = {r["stuck_condition"]: r for r in d["rows"]}
    return [
        Claim("measured", "ruin with a condition pinned false", 0.0,
              max(r["ruin_cycles"] for r in rows.values()), 0.0),
        Claim("measured", "C1 deadlock cycles", 211.9, rows["C1"]["deadlock_cycles"], 0.1),
        Claim("measured", "C2 deadlock cycles", 211.9, rows["C2"]["deadlock_cycles"], 0.1),
        Claim("measured", "C5 deadlock cycles", 232.0, rows["C5"]["deadlock_cycles"], 0.1),
    ]


def routing_check() -> int:
    """The paper's routing table must be the router's table, row for row."""
    from gps.unsat_router import ROUTING_TABLE

    tex = (BENCH.parent / "docs" / "src" / "Gated_Predicate_Spaces.tex").read_text(encoding="utf-8")
    printed = {f"C{n}": op for n, op in re.findall(r"\$C_(\d)\$ & \\texttt\{(\w+)\}", tex)}

    print("\nRouting table — paper vs gps/unsat_router.py")
    print(f"  {'cond':<7}{'router':<22}{'paper':<22}verdict")
    print("  " + "-" * 62)
    failures = 0
    for cond, mode in ROUTING_TABLE:
        shown = printed.get(cond, "absent")
        ok = shown == mode.value
        failures += 0 if ok else 1
        print(f"  {cond:<7}{mode.value:<22}{shown:<22}{'ok' if ok else 'MISMATCH'}")
    return failures


def report(claims: list[Claim], title: str) -> int:
    print(f"\n{title}")
    print(f"  {'':<12}{'what':<38}{'paper':>9}{'measured':>11}   verdict")
    print("  " + "-" * 78)
    failures = 0
    for c in claims:
        verdict = "ok" if c.ok else "MISMATCH"
        failures += 0 if c.ok else 1
        shown = f"{c.lo:.1f}-{c.hi:.1f}" if c.lo is not None else f"{c.printed:.2f}"
        print(f"  {c.where:<12}{c.what:<38}{shown:>9}{c.measured:>11.2f}   {verdict}{c.unit}")
    return failures


def prose_invariants() -> int:
    """Wording the paper has already had to correct once, asserted as absence.

    Every defect caught between 3.20 and 3.23 was prose: a definition that contradicted the
    sentence beneath it, or a term renamed in one place and not another. No figure check can
    see those, and two of them survived a hand audit. They are cheap to assert, so a release
    that reintroduces one fails here instead of waiting for a reader.
    """
    tex = BENCH.parent / "docs" / "src" / "Gated_Predicate_Spaces.tex"
    if not tex.exists():
        print("\n  (paper source absent; prose invariants skipped)")
        return 0
    source = tex.read_text(encoding="utf-8")

    print("\nProse invariants — retired wording and cross-references")
    print("  " + "-" * 74)
    failures = 0
    retired = [
        ("deliberation", "eps_max is the per-tick price budget since 3.20"),
        ("operating system", "the conclusion names what each predicate governs"),
        ("probe cost", "epsilon is the declared price of the act"),
        (r"cost of deciding $p$", "Definition 2 says the declared price"),
        (r"\pi^{-1}(S)", "the residue is Omega minus im(pi), not a preimage"),
    ]
    for term, why in retired:
        ok = term not in source
        failures += 0 if ok else 1
        name, verdict = "absent: " + term, "ok" if ok else "PRESENT"
        print(f"  {name:<42}{verdict:>9}   {why}")

    refs = set(re.findall(r"\\(?:ref|eqref)\{([^}]+)\}", source))
    labels = set(re.findall(r"\\label\{([^}]+)\}", source))
    missing = sorted(refs - labels)
    failures += len(missing)
    name = "every ref resolves to a label"
    verdict = "ok" if not missing else "BROKEN"
    print(f"  {name:<42}{verdict:>9}   {len(refs)} refs, {len(labels)} labels")
    for target in missing:
        print(f"      no such label: {target}")

    # A ref prints Number, never the environment's name: promoting a proposition to a theorem
    # leaves the word in front of it behind. Catch the nouns that no longer match their labels.
    env = {label: kind for kind, label in
           re.findall(r"\\begin\{(proposition|theorem)\}.*?\\label\{([^}]+)\}", source,
                      flags=re.S)}
    # A generated number is only generated if the paper cites it: a fact defined and never used is a
    # number the paper dropped, and a macro used without a definition stops the build rather than
    # printing the wrong figure, which is the failure mode worth having.
    facts_file = tex.parent / "facts.tex"
    defined = set(re.findall(r"\\newcommand\{\\fact(\w+)\}", facts_file.read_text(encoding="utf-8")))
    cited = set(re.findall(r"\\fact(\w+)", source))
    # The README's claims table is public and nobody was checking it: it stated "104 of the 133
    # constants", a number the paper never prints, and that was true only because the analysis
    # happened to agree. Every count it states must be printed in the paper or produced by a pin.
    blocks = []
    readme = BENCH.parent / "README.md"
    if readme.exists():
        body = readme.read_text(encoding="utf-8")
        start = body.find("## 2.")
        blocks.append(("readme claims", body[start:body.find("\n## ", start + 5)] if start >= 0 else ""))
    walk = BENCH.parent / "WALKTHROUGH.md"
    if walk.exists():
        body = walk.read_text(encoding="utf-8")
        start = body.find("## The numbers you will see quoted")
        blocks.append(("walkthrough numbers", body[start:] if start >= 0 else ""))
    if blocks:
        known = {re.sub(r"(?<=\d),(?=\d)", "", n)
                 for n in re.findall(r"\d[\d,]*", source.replace("{,}", ","))}
        pins_file = BENCH.parent.parent / "gps-experiments" / "verify.sh"
        has_pins = pins_file.exists()
        if has_pins:
            known |= {re.sub(r"(?<=\d),(?=\d)", "", value)
                      for _, value in re.findall(r'(?m)^check "([^"]+)" (\S+) ', pins_file.read_text(encoding="utf-8"))}
        for name, block in blocks:
            stated = {n for n in re.findall(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d{3,})(?![\w.])", block)
                      if re.sub(r"(?<=\d),(?=\d)", "", n) not in known}
            if not has_pins:
                # With only this repository checked out the pins are not here, and a number the
                # paper does not print cannot be cleared. Say so rather than call it unbacked.
                print(f"  {name + ': numbers backed':<42}{'skipped':>9}   "
                      f"pins absent; {len(stated)} not stated in the paper")
                continue
            unbacked = sorted(n for n in stated if re.sub(r"(?<=\d),(?=\d)", "", n) not in known)
            failures += 0 if not unbacked else 1
            print(f"  {name + ': numbers backed':<42}{'ok' if not unbacked else 'UNBACKED':>9}   {unbacked or ''}")

    for kind, names in (("undefined", cited - defined), ("uncited", defined - cited)):
        ok = not names
        failures += 0 if ok else 1
        print(f"  {f'facts {kind}':<42}{'ok' if ok else 'BROKEN':>9}   {sorted(names)}")
    # A label names the kind of environment it sits on. `prop:asymmetry` sat on a theorem for
    # months, and prose written against the label said "Proposition" until this caught it.
    stack: list[str] = []
    label_kinds: dict[str, str] = {}
    for token in re.finditer(r"\\(begin|end)\{([^}]+)\}|\\(label)\{([^}]+)\}", source):
        if token.group(1) == "begin":
            stack.append(token.group(2))
        elif token.group(1) == "end":
            if stack:
                stack.pop()
        elif stack:
            label_kinds[token.group(4)] = stack[-1]
    wants = {"thm": "theorem", "prop": "proposition", "rem": "remark", "def": "definition"}
    wrong = sorted(
        f"{label} on a {kind}"
        for label, kind in label_kinds.items()
        if (want := wants.get(label.split(":")[0])) is not None and kind != want
    )
    failures += 0 if not wrong else 1
    print(f"  {'label kinds':<42}{'ok' if not wrong else 'MISMATCH':>9}   {wrong or ''}")

    for word, target in re.findall(r"(Proposition|Theorem)~\\ref\{([^}]+)\}", source):
        actual = env.get(target)
        if actual is None:
            continue
        ok = actual.lower() == word.lower()
        failures += 0 if ok else 1
        shown = f"{word} -> {target} ({actual})"
        print(f"  {shown:<42}{'ok' if ok else 'MISMATCH':>9}")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--quick", action="store_true", help="skip the 640-run ablation")
    args = parser.parse_args(argv)

    groups = [
        ("Priced-ruin benchmark — 240 ticks, seed 7 (Table 2)", comparison_claims),
        ("ε_max calibration sweep — 20 seeds × 240 ticks (Table 2)", sweep_claims),
        ("Forced-false sensitivity — 20 seeds × 240 ticks", stuck_claims),
    ]
    if not args.quick:
        groups.insert(1, ("2⁵ condition ablation — 32 subsets × 20 seeds", ablation_claims))

    failures = routing_check() + prose_invariants()
    for title, fn in groups:
        failures += report(fn(), title)

    total = sum(1 for _ in groups)
    print()
    if failures:
        print(f"{failures} figure(s) no longer match the paper.")
        return 1
    print(f"All figures reproduce across {total} experiment group(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
