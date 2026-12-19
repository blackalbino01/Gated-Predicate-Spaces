# Pre-registration: z3's resource limit as a `C4` oracle

`C4` is the condition the errno enumeration found almost nowhere: 1 of 133 constants. z3
exposes a resource limit, after which it stops and returns `unknown`. That is the closest
thing available to a real `C4` witness, and it is *installed by the caller*, which is the
paper's claim — no system supplies `C4`, so it has to be chosen.

## Predictions

1. Below a threshold, z3 returns `unknown` on a fixed hard instance; above it, `sat` or
   `unsat`. For a fixed instance and a fixed `rlimit`, the result is reproducible.
2. The gate must treat `unknown` as a refusal. Admissibility has not been established, and
   `unknown` is not `sat`. A gate that maps `unknown` to "allow" has no `C4` at all.
3. Probe cost is not a function of input size. A 200-variable easy instance is decided
   under a budget that a much smaller hard instance exhausts. So a cost estimate computed
   from input size will mispredict, and `C4` cannot be checked before the probe — it has to
   be a limit imposed during it.

## Falsifier

P3 fails if a size-based estimate orders every instance correctly. P2 fails if the
implementation treats `unknown` as admissible.

## Result

All three predictions confirmed. `tests/test_z3_budget.py`.

- P1: `pigeonhole(7)` costs 6,005 units under a 5,000 budget (unknown), 21,005 under
  20,000 (unknown), and 45,133 under 100,000 (unsat). Verdicts and costs are identical
  across runs and across histories.
- P2: the gate refuses `unknown` on `C3` — admissibility was not established — and
  separately refuses a *decided* probe on `C4` when its cost exceeds the budget.
- P3: confirmed, and it is the important one. `easy(200)` and `easy(1000)` are decided
  under budgets that `pigeonhole(7)` — 49 variables — exhausts. Cost is not a function of
  input size, so `C4` cannot be checked before the probe. It has to be a limit imposed
  during it.

## A measurement trap, recorded

z3's `rlimit count` statistic is **cumulative across every solve in the process**, not per
solve. Reading it directly overstates a probe by the sum of everything that ran before it,
including the gate's own solvers. The first version of the oracle did exactly that and
reported 72,143 as the cost of one solve; that number is 6,005 + 21,005 + 45,133, the sum
of three.

The oracle now measures a delta, and the baseline is taken from the live counter rather
than from zero, because the gate itself may already have run a solver. This is not a
falsification of P1 — the cost is reproducible once measured correctly — but it is the
kind of error that would have put a wrong number in the paper with a straight face.
