# Walkthrough

A reading guide for the paper and the code, in plain language. No formal background assumed.
`README.md` is the specification; this file is the tour.

## What the thing is

One function decides whether a proposed change to a system is allowed, and if not, what to do
instead. It never guesses and never retries blindly: it answers yes or no, and when the answer
is no it says *which* of five conditions failed, because that determines the response.

The paper's argument is that any system making that kind of decision is checking the same five
things, whether it says so or not.

## One decision, in words

Take a refund. An agent proposes `refund(amount=500)` on an order worth 300.

The gate asks five questions:

1. **Is the evidence fresh, and is the state coupled?** A decision made on evidence older than
   `tau` ticks is a decision about a system that may have moved.
2. **Does the system have room?** Values must not exceed what the environment and the floor
   allow, in rate or capacity.
3. **Does the post-state stay inside the invariant?** `refund <= order_total` is violated, so
   this fails. This is the only question that needs a solver, because the invariant is a
   property of the domain, not a number the gate knows.
4. **Is the price acceptable?** Each admitted act spends from a budget.
5. **Is the act atomic?** A half-applied change is not a change, it is a new problem.

`refund(500)` fails C3. The gate returns the failed set, and the router maps it to an operator
that proposes a smaller step, `suggested_max_step`, rather than the same act again. That is
the difference between a loop and a repair.

## Where each piece lives

| question | code | held by |
|---|---|---|
| the five conditions, built once for every domain | `gps/adapters/base.py` (`SchemaGate.evaluate`) | `tests/test_cross_domain.py`, `tests/test_tcp_conformance.py` |
| C3, the domain's invariant | each adapter's `invariants()` | `tests/test_invariants.py` |
| refusal → operator | `gps/unsat_router.py` (`FeedforwardRouter`) | `tests/test_completeness.py`, `tests/test_router_order.py` |
| the loop that runs it | `gps/adapters/base.py` (`SchemaLoop`) | `tests/test_cross_domain.py` |
| transport wrapper, for a real agent | `gps/middleware.py` (`GatedAgentWrapper`) | `tests/test_middleware.py`, `tests/test_middleware_log.py` |
| tamper-evident record of decisions | `gps/decision_log.py` (`DecisionLog`) | `tests/test_decision_log.py` |
| which frame a decision was made under | `gps/stability.py` (`FrameClock`) | `tests/test_stability.py` |
| schema change: does it widen admission? | `gps/refinement.py` (`compare_regions`) | `tests/test_refinement.py` |
| operational errors, partitioned | `gps/vocabulary.py` | `tests/test_vocabulary.py` |
| time is an input, never read | n/a | `tests/test_no_ambient_clock.py` |

## The numbers you will see quoted

| number | what it means | where |
|---|---|---|
| **222** | proposals admitted by the published ladder order, 120 ticks, seed 7 | `../gps-experiments/benchmarks/ladder_order.py` |
| **226** | admitted by the best order found, one that puts C4 first | `../gps-experiments/benchmarks/ladder_order.py` (`../gps-experiments/benchmarks/ladder_search.py` finds it) |
| **340/340** | frame attribution correct, against 337/340 for parameter digests | `../gps-experiments/benchmarks/frame_shift.py` |
| **2,156 / 211** | proposals refused over 1,200 ticks, and how many of those would break the invariant if committed anyway | `../gps-experiments/benchmarks/realtime.py` |
| **~470 /s** | decisions per second per domain on one core, at half the C1 deadline | `../gps-experiments/benchmarks/realtime.py` |

The first two are counts of *admissibility*, not speed. The last is a measurement on one
machine and is reported as such.

## What it refuses to do

- **Prove an invariant you cannot state.** If M cannot be written down, there is nothing to
  check. This is a limit of the input, not of the method.
- **Create capacity.** A rate deficit has no proposal-level repair; the paper proves this
  (Theorem 2). The answer is upstream shedding or more capacity.
- **Survive a frame shift.** If the environment moves mid-interval, the proof does not cover
  it. The framework detects and attributes the shift (`FrameClock`); it does not prevent it.
- **Decide across threads.** z3's context is process-global, so the gate refuses concurrency
  rather than corrupting. Shard by process.

## Three commands

```bash
python -m pytest tests -q          # the suite
python examples/one_decision.py    # one decision, printed
python benchmarks/verify_paper.py  # every figure the paper prints
```

If a number in the paper and a number in the code disagree, `benchmarks/verify_paper.py` fails. If any
count moves at all, `../gps-experiments/verify.sh` fails. That is the whole mechanism by which
the paper stays true: nothing is asserted that a script does not re-derive.
