# Pre-registration: TCP congestion control (RFC 5681 model)

**This is a model, not the kernel.** There is no TCP stack in the standard library, and
driving a real one needs a network, which this project excludes. So the weaker claim is
made explicitly: the dynamics below are RFC 5681's slow-start and congestion-avoidance
rules, implemented deterministically.

(An earlier version of this paragraph also blamed the wall clock. That was wrong. The
library must not read a clock, but a harness may measure elapsed time and pass it in;
`benchmarks/real_rate.py` does exactly that against a real OS pipe. The network is the
real blocker here.)

Why it is worth running anyway: it is the only domain that exercises `C2`. A
bottleneck queue has a genuine rate, so `v_sys ≥ v_env` is not vacuous here.

Setup: bottleneck capacity 5 segments/tick, buffer 12, `cwnd` 30, arrivals stepping
2 → 4 → 6 at ticks 20 and 40.

## Predictions

1. **C2 precedes C3 by a computable margin.** When arrivals exceed service, `C2` fails
   first, and the queue would overflow `buffer / (arrival − service)` ticks later. With
   a deficit of 1 and a buffer of 12, that is **12 ticks**.
2. **The gate alone freezes.** A refused transition is not applied, so the queue stops
   growing — and so does throughput. Safety without an operator is a stall.
3. **The operator restores progress.** Responding to `C2` with `TemporalDelay` (admit
   at most the service rate) keeps `C3` satisfied *and* throughput non-zero.
4. **Ungated, the buffer overflows at the predicted tick**, and the number of dropped
   segments equals the overshoot.

## What would falsify the framework's use here

`C2` firing after `C3`, a lead time different from `buffer / deficit`, or drops while
the gate is in front.

---

## Results (appended after the run — predictions above are unchanged)

| prediction | outcome |
|---|---|
| 1. C2 precedes overflow by `buffer / deficit` | **confirmed** — C2 at tick 40, overflow at 52, gap 12 |
| 2. the gate alone freezes | **confirmed** — no commits from tick 40 to 54 |
| 3. the operator restores progress | **falsified** — throttled run is *identical* to unthrottled |
| 4. ungated overflow at the predicted tick, drops = overshoot | **confirmed** — tick 52, 3 segments dropped |

**Prediction 3 failed, and it is the useful failure.** `C2` compares the system's own
rate against the world's. No proposal can change `v_sys`, so there is nothing for a
proposal-level operator to repair: `TemporalDelay` waits, the deficit persists, and the
gate keeps refusing. `C2` is the only condition with no proposal-level repair.

Consequence, stated plainly: a *sustained* `C2` failure is a frame-level problem. The
system halts (`A_t → ∅`, permanently), and that halt is correct — it cannot pretend to
keep up. The only repairs are at the frame: raise capacity, shed load upstream, or wait
for the world to relent. Under transient overload the operator does work, because
waiting is enough; under permanent overload it cannot, because waiting is not a repair.
