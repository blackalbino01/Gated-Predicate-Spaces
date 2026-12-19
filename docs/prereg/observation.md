# Pre-registration: checking an observation deductively

Registered before `gps/observation.py` was written.

## What this is for

Every oracle so far asks a system to *decide* something and compares the gate's verdict.
This asks something different: given a row of facts observed from outside, is that row
consistent with the invariant? That is not inference. The invariant is supplied; the row
is supplied; the question is whether both can be true at once, which is a satisfiability
question and therefore deductive.

## The observation

The capacity law of the paper is `obligation <= capacity`. On a real filesystem the
capacity that exists and the capacity available to an actor are different numbers, and the
difference is the root reservation. That is observable locally, with no network and no
privileges, from `os.statvfs`.

## Predictions

1. The naive identity `used + free == total` is **false** on a real filesystem, and the
   deficit equals the reserved block count exactly — not approximately.
2. The corrected identity `used + free_blocks + reserved == total` holds exactly, with no
   tolerance.
3. The actor-visible capacity `bavail` is strictly less than `bfree` whenever the
   reservation is non-zero, so a law stated against `total` overstates what the actor may
   spend.
4. `used <= total` and `avail >= 0` hold in every sample, including the naive ones.

## What a violation would mean

Prediction 1 failing would mean the naive law is fine and the reservation story is wrong.
Prediction 2 failing would mean the arithmetic of the filesystem is not what `statvfs`
reports, which would make it a bad oracle.

## Result

All four predictions confirmed, on the real filesystem of this machine.

- P1: the naive identity fails in 5 of 5 samples, with a deficit of exactly 16,777,216
  bytes — 4,096 reserved blocks at 4,096 bytes each. Exact, not approximate.
- P2: the corrected identity holds in 5 of 5 samples with no tolerance.
- P3: `bavail < bfree` wherever the reservation is non-zero, so a law stated against
  `total` overstates what the actor may spend.
- P4: `used <= total` and `free >= 0` hold everywhere, including the samples where the
  identity fails.

`tests/test_observation.py` (8 tests), `examples/observe_capacity.py`.

## What this establishes, and what it does not

It establishes that an observation can be checked deductively: the row is pinned, the
invariant is negated, and the solver decides whether both can hold at once. No sample is
generalised over and nothing is estimated.

It does not establish the invariant. `used + free + reserved == total` was written by
hand, from knowledge of how the filesystem reserves blocks. The checker found that the
naive version was false; it could not have found the corrected version. That is the
division of labour: induction writes the constraint, deduction checks the row.

## The number worth keeping

The reservation is capacity that exists in the state and is invisible to the actor using
`shutil.disk_usage`. That is the paper's residue with a byte count: 16 MiB of the 24 GiB,
present in `total`, absent from `free`, and the reason a naive capacity law is false
rather than merely imprecise.
