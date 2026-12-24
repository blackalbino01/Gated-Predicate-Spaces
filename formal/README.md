# The formal skeleton

Lean 4, no Mathlib. This is a readiness check, not a development. It asks one question: do the
paper's definitions close when stated precisely, and which propositions survive being stated
precisely?

```
cd formal
lake build
```

Toolchain: Lean 4.19.0, fetched by elan from `lean-toolchain`. Nothing here needs Mathlib,
because no statement compares more than an order on natural numbers.

Every theorem below is free of `sorry`, and the strongest axiom any of them uses is `propext`:

```
lake env lean <(printf 'import Gps.Theorems\n#print axioms Gps.soundness\n...')
```

## The mapping

| Paper | Label | In the skeleton | Status |
| --- | --- | --- | --- |
| Theorem 1, conditional soundness | `thm:soundness` | `Gps.soundness` | mechanised, and weaker than the paper |
| Theorem 2, no proposal-level repair for C2 | `prop:asymmetry` | `Gps.no_proposal_repairs_c2` | mechanised for the claim the routing uses |
| Proposition 2, capacity form | `prop:capacity` | none | a claim about four domains, held by `tests/test_capacity_conjunct.py` |
| Proposition 3, the gate decides | `prop:decides` | `Gps.decides` | mechanised, holds by `rfl` |
| Proposition 4, refinement safety | `prop:refinement` | `Gps.refinement_safety` | mechanised for the C3 component |
| Proposition 5, closed-frame completeness | `prop:operators` | `Gps.every_reconciliation_is_one_of_four`, `Gps.the_four_reconciliations_are_distinct` | count mechanised, completeness not |

## What the mechanisation forced

### C2 has to be a function of the frame

Theorem 2 cannot even be stated if `C2` takes a `Proposal`: the theorem is that no proposal moves
it. The signature `C2 (f : Frame Ω) : Bool` is the mechanised claim. Writing it exposes a
divergence the prose hides. The paper says C2 reads the frame rates `(v_sys, v_env)`, and
`gps/gate.py` reads them from `GateSnapshot`, which is evidence. Operationally the claim still
holds, since a proposal carries only `x'` and `probe`, so no proposal choice can alter the rates
inside one evaluation. But the repair locus in the paper's table is the frame, and in the
implementation it is a field of the snapshot. A reader who takes the prose as the model would
conclude the rates are constant across ticks, which they are not.

### Soundness is definitional, and does not cover the digest

Theorem 1 holds under this encoding with no hypothesis about `M` being unchanged, because `C3`
is membership in `M` and nothing else. The paper's second hypothesis earns its place only if `C3`
is evaluated against a cached digest of `M`. That is what the implementation does, and it is
where the measured failures live: the scheduler adapter's digest missed 142 of 367 moves. So the
mechanised theorem is sound and does not cover the failure mode that motivated it. A faithful
version needs the digest, the tick at which it was taken, and a staleness relation. That is the
next formal obligation, and it is a design problem rather than a proof problem.

### The gate decides is the definition, read backwards

Proposition 3 holds by `rfl`, because admissibility is defined as `P(p)` holding. It carries no
content. It would carry content if `SAT` meant semantic satisfiability over the frame, in which
case the proposition asserts that the Z3 encoding is exact. The evidence for that is empirical
and good: the 32-assignment truth table, and the boundary hunt's 1050 probes with 518 planted
divergences caught. No theorem relates the encoding to the semantics, and with the proposition
written as it is, that theorem is the one that would give it content.

### The projection is used by nothing

Definition 1 carries a bounded region `S`, a bounding projection `π` with `π ∘ π = π`, and
`M ⊆ S`. No proposition consumes any of them. `refinement_safety` proves with a relation that
drops the commutation hypothesis `π = ρ ∘ π'` entirely, which was checked by removing it and
building. Either a theorem about boundedness is missing, or the definition is heavier than the
theory. The empirical work on frame shift suggests the projection matters in practice, which
makes the missing theorem the more likely reading.

### The count of four is mechanised; completeness is not

Proposition 5 says a reconciliation alters the evidence, the proposal or the time, with the
evidence admitting two operations. The skeleton enumerates four and proves the list exhaustive
of its own type and pairwise distinct. The completeness half, that nothing else is a
reconciliation, needs a definition of reconciliation that the prose leaves implicit, and that
definition is the whole content of the proposition.

## What this does not establish

Nothing here proves the paper. It proves that five of six statements can be stated precisely,
that two of them are definitions in disguise, that one is weaker than its motivation, and that
one rests on structure no other statement uses. That is what a readiness check is for.

The paper's PDF and the gate remain the record of the empirical claims. This directory is not
built by CI, because the toolchain is a separate download; the gate checks the static properties
(`sorries` zero, the theorem count) and builds here when `lake` is on `PATH`.
