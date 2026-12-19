# Pre-registration: sqlite3

Written before running anything. sqlite3 is a 25-year-old engine whose transaction
semantics were specified by other people; nothing in it was designed with this
framework in mind.

Model: table `orders(sku TEXT PRIMARY KEY, qty INTEGER CHECK (qty BETWEEN 1 AND 10))`.
State: `(qty : Int, present : Bool)`. Invariant `M: 1 ≤ qty ≤ 10 ∧ ¬present`.

## Predictions

1. **Agreement.** On a fresh snapshot, the gate's verdict equals sqlite's outcome on
   100% of cases. Any disagreement is a defect in the Z3 encoding or in my reading
   of sqlite, and will be reported as such.
2. **C4 is vacuous.** A single INSERT has constant cost, so no proposal is ever
   unaffordable. Prediction: `CausalInversion` never fires in this domain.
3. **C1 is load-bearing.** If the world takes a key after the agent's read but before
   its write, the gate returns SAT and sqlite raises `IntegrityError`. Prediction:
   with freshness tracking off, false positives occur; with it on, they do not.
4. **C5 holds trivially.** A failed INSERT leaves no row behind — the probe is
   atomic because the engine makes it so.

## What would falsify the framework's use here

A case where the gate refuses and sqlite would have accepted, or the gate accepts and
sqlite accepts, with `M` correctly written. Both are countable.
