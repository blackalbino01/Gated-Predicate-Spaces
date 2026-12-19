# Pre-registration: GNU make as a staleness oracle

Registered before `gps/oracles/make_staleness.py` was written.

## What make decides

make rebuilds a target when the target is missing or older than a prerequisite. That is
`C1` with `τ = 0`: the artifact is stale when its mtime is older than its input's. make is
a good oracle because staleness is not a feature of make, it is make's entire semantics.

## Predictions

1. `make -q` exits 0 (up to date) exactly when the gate's freshness predicate is
   satisfiable, over the three mtime orderings {target newer, target equal, target older}.
2. `make -n` names exactly the targets the gate marks stale.
3. On a dependency cycle make does not fail: it drops the edge and prints
   `Circular ... dependency dropped.` The gate refuses, because the post-state is not
   acyclic. The gate is therefore *stricter* than make here. This divergence is predicted,
   not discovered — a system that trades correctness for progress on cycles is exactly the
   kind of trade the gate refuses to make silently.
4. A phony target is always out of date and has no artifact to be stale. The gate must not
   treat it as a `C3` violation.

## Falsifiers

- P1 fails if any mtime ordering disagrees.
- P3 fails if make aborts on a cycle rather than warning and continuing.
- P4 fails if the gate cannot express "no artifact, nothing to be stale".

## Result

All four predictions confirmed. `tests/test_make_conformance.py`.

- P1: agreement on all three mtime orderings. Equal mtimes count as current on both
  sides, which fixes `τ = 0` as the boundary rather than leaving it ambiguous.
- P2: `make -n` prints a recipe exactly when the gate marks the artifact stale. The
  first implementation of this check was wrong — `make -n` prints
  `make: 'out.txt' is up to date.` on stdout, so a non-empty-output test passes in both
  cases. The check now looks for that string. Worth recording: the bug produced a test
  that passed for the wrong reason, which is the failure mode this project is about.
- P3: confirmed, and it is a real divergence rather than a defect. make drops the
  circular edge, prints `Circular b <- a dependency dropped.`, and exits 0. The gate
  refuses, because a cyclic dependency graph has no rank assignment (UNSAT). make trades
  correctness for progress; the gate does not trade.
- P4: a phony target leaves no artifact, so `C1` has nothing to judge and the gate does
  not manufacture a verdict. make reports it as always out of date, which is correct for
  phony targets and outside the artifact domain.
