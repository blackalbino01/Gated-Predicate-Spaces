# Pre-registration: git merge

Written before running. git's merge semantics are documented independently of this
framework, and `git merge --abort` is an atomic-probe mechanism that predates it.

## Predictions

1. **Conflict.** A merge conflicts iff the same region is modified on both sides.
   Prediction: 100% agreement over the cases tested, including the non-conflicting
   case where both sides edit different files.
2. **C5 is exact.** `git merge --abort` restores the pre-merge tree hash exactly, not
   approximately. Prediction: `HEAD` and `git write-tree` are byte-identical before
   and after an aborted merge.
3. **C4 is vacuous.** git does not budget a merge; there is no `ε_max`. Prediction:
   no `CausalInversion` in this domain.
4. **C2 is vacuous.** There is no rate at which the repository moves; a merge is
   instantaneous with respect to its own state. Prediction: `C2` never binds.

## What would falsify the framework's use here

A conflict that the model predicts as clean, or an abort that leaves the tree
changed. Both are checkable by hash.

---

## Results (appended after the run — predictions above are unchanged)

**Prediction 1: partially falsified.**

| ours / theirs | observed | naive model |
|---|---|---|
| same line (1, 1) | conflict | conflict ✓ |
| 1 and 3 | clean | clean ✓ |
| ends (0, 4) | clean | clean ✓ |
| **adjacent (2, 3)** | **conflict** | clean ✗ |

git's merge is not line-isolated: edits within one line of each other are treated as
one region, because the diff carries context. The naive model was too coarse. The
corrected model is "conflict iff the edited regions overlap after context expansion",
and it is recorded here as a correction rather than folded back into the prediction.

**Prediction 2: confirmed.** `git merge --abort` restores `HEAD` and `write-tree`
byte-identically, and leaves no `MERGE_HEAD` or staged residue. C5 is exact in this
domain.

**Predictions 3 and 4: not tested.** git has no probe budget and no rate, so `C4` and
`C2` are structurally absent rather than measured vacuous. Recording that as a
structural observation, not a result.
