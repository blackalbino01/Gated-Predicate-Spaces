# The formal skeleton

Lean 4, no Mathlib. This is a readiness check, not a development. It asks one question: do the
paper's definitions close when stated precisely, and which propositions survive being stated
precisely?

```
cd formal
lake build
```

Toolchain: Lean 4.19.0, fetched by elan from `lean-toolchain`. Nothing here needs Mathlib, because
no statement compares more than an order on natural numbers.

Eighteen theorems, none with `sorry`, and the strongest axiom any of them uses is `propext`:

```
{ echo "import Gps"; grep -hoE "^theorem [a-zA-Z0-9_']+" Gps/*.lean \
    | sed 's/^theorem /#print axioms Gps./'; } > /tmp/ax.lean
lake env lean /tmp/ax.lean
```

Files: `Basic.lean` holds the definitions and the five conditions, `Theorems.lean` the main
propositions, `Digest.lean` soundness against a recorded region, `Repair.lean` the two typings of
the rates and the count of reconciliations.

## The mapping

| Paper | Label | In the skeleton | Status |
| --- | --- | --- | --- |
| Theorem 1, conditional soundness | `thm:soundness` | `Gps.soundness_at_the_next_tick`, `Gps.soundness`, `Gps.digest_soundness`, `Gps.stale_digest_admits_a_breach` | mechanised as the paper indexes it, plus the digest case that motivates the hypothesis |
| Theorem 2, no proposal-level repair for C2 | `thm:asymmetry` | `Gps.no_proposal_repairs_c2`, `Gps.frame_typing_c2_admits_no_repair`, `Gps.snapshot_typing_c2_is_repaired_by_the_evidence` | mechanised under the paper's typing, refuted under the implementation's |
| Proposition 2, capacity form | `prop:capacity` | none | a claim about four domains, held by `tests/test_capacity_conjunct.py` |
| Proposition 3, the gate decides | `prop:decides` | `Gps.decides` | mechanised, holds by `rfl` |
| Proposition 4, refinement safety | `prop:refinement` | `Gps.refinement_safety` | mechanised for the C3 component |
| Proposition 5, closed-frame completeness | `prop:operators` | `Gps.every_reconciliation_is_one_of_four`, `Gps.the_four_reconciliations_are_distinct`, `Gps.completeness_needs_one_coordinate` | count mechanised, completeness shown to need a restriction |

## What the mechanisation forced

### C2 is a theorem about which component supplies the rates

Theorem 2 cannot be stated if `C2` takes a `Proposal`, so the signature is the claim. Writing it
forces a question the prose answers in passing. The paper says `C2` is a function of the frame
rates "only, constant across proposals", and `engine.py` reads `self.temporal.v_env` and passes it
into the snapshot at evaluation, so the code behaves as the paper describes. What the
mechanisation adds is where the guarantee comes from. Under the paper's typing nothing in the
reconciliation set moves `C2`, and that is proved. Under the snapshot typing an evidence change
does move it, and that is proved too, with two snapshots differing only in `v_sys`. Both readings
describe the running code, because the engine fills the snapshot from the frame. They differ in
what enforces the independence: the paper's typing enforces it, and the implementation's typing
does not, since three call sites construct `GateSnapshot` and each of them is trusted to take the
rates from the engine rather than from the proposal. The theorem survives as a constraint on those
call sites.

### Soundness needs the tick, and the tick needs the hypothesis

The paper indexes the theorem: `C3` at tick `t` reads `M_t`, and the hypothesis is that the region
does not move, `M_{t+1} = M_t`. My first encoding collapsed both ticks into one region, which made
the hypothesis vanish, and I read that as a property of the theorem. It was a property of the
encoding. `soundness_at_the_next_tick` states it as the paper does, and `Gps.soundness` is the
degenerate case where both ticks read one region.

The collapse is what the implementation does, in the form of a digest, and it is where the measured
failures live: the scheduler adapter's digest missed 142 of 367 moves. `digest_soundness` proves
that the transfer holds exactly when the recorded region still agrees with the live one, and
`stale_digest_admits_a_breach` exhibits the failure, with a region tightened from 20 to 10, a
digest taken before the tightening, and a proposal of 15 that the digest admits and the live region
forbids. The paper's hypothesis is precisely the safety condition for a digest. The implementation
does not check it, and relies instead on the parameters not moving between digest and evaluation.

### The gate decides is the definition, read backwards

Proposition 3 holds by `rfl`, because admissibility is defined as `P(p)` holding. It carries no
content. It would carry content if `SAT` meant semantic satisfiability over the frame, in which
case the proposition asserts that the Z3 encoding is exact. The evidence for that is empirical
and good: the 32-assignment truth table, and the boundary hunt's 1050 probes with 518 planted
divergences caught. No theorem relates the encoding to the semantics, and with the proposition
written as it is, that theorem is the one that would give it content.

### Boundedness is used once, the projection not at all

`admissible_lands_in_the_bounded_region` shows that every admitted post-state lies in `S`, which
is the one place `M ⊆ S` earns its keep. The projection `π` and its idempotence are used in no
proof. `Refines` does mention `π`, in a commutation field, and `refinement_safety` never reads that
field: dropping it from the relation leaves the proof intact, which was checked by removing it and
building. Removing `π` from `Frame` instead breaks the build in three places, all of them that
mention and none of them a proof.

The code says why. The only projection in the package is `self._envelope.clamp`, and it is called
inside `ClampedBaselineAgent`, the ungated control the gate is measured against. The gated path
refuses a proposal; the baseline projects it. So `π` describes the baseline, and Definition 1
carries it as though it belonged to the frame. Either the definition says which of the two it is
describing, or the projection comes out of it.

### The count of four needs a restriction, and the restriction is a choice

Proposition 5 says a reconciliation alters the evidence, the proposal or the time, with the
evidence admitting two operations. The four are enumerated, exhaustive of their own type, and
pairwise distinct. Remark `rem:operators` already concedes one way out, a reconciliation that
alters `M`, which closure forbids. It does not concede the other: a step that alters two of
`{e, p, t}` at once. `completeness_needs_one_coordinate` shows such a step repairs the gate and is
none of the four. So "and the total is four" holds of an operation set defined to move one
coordinate, and that definition, not the proposition, is what carries the count.

## What this does not establish

Nothing here proves the paper. It proves that five of six statements can be stated precisely, that
one of them is a constraint on an interface rather than a fact about a program, that one is a
definition in disguise, and that one rests on a restriction the paper half-names. The first
encoding of soundness was wrong and the paper was right; the record of that is in the theorem
names rather than hidden.

The paper's PDF and the gate remain the record of the empirical claims. This directory is not
built by CI, because the toolchain is a separate download; the gate checks the static properties
(zero sorries, eighteen statements) and builds here when `lake` is on `PATH`.
