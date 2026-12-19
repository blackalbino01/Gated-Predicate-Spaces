# Plan: from a working schema to a precise one

Status: **frozen for planning.** No code or paper changes until the items below are
agreed. Current release: v2.2.0.

## 1. Where it stands

| artifact | state |
|---|---|
| `docs/src/*.tex` → `docs/*.pdf` | 9 pages, builds clean, every figure re-derived in CI |
| gate, sandbox, router, ledger | 301 tests, figures re-derived in CI |
| `docs/STRUCTURE.md` | schema reading, exhaustiveness argument, ladder derivation |
| `gps/adapters/` | 3 synthetic domains, shared gate, 0 violations |
| `gps/oracles/` | 6 independent systems: sqlite3, git, kernel (rlimit, pipe, permissions), make, z3 |
| `gps/observation.py` | an observed row checked against an invariant, three-valued |
| paper §8 | proved / measured / modeled, with falsifiers |

What is *not* established: that the five conditions are exhaustive (the errno
enumeration is one vocabulary), that the ladder order is forced, and that the schema
survives refinement. What *is* now established: every condition has at least one witness
in a system nobody here designed, and one of those divergences (make on cycles) was
predicted before the oracle existed.

## 2. The precision gap

The author's framing, in one sentence: *we bound things so we can communicate,
measure and judge, and in doing so we also bound the problem — forgetting that there
is a ground state from which all models filter. The limit is the boundary itself.*

That sentence is not yet in the formal object. Closing the gap means answering five
questions.

### Q1 — What is the ground state, formally?

Today the paper has a temporal layer, an invariant layer and a gate. It has no object
for *unbounded reality before framing*; `GroundState` in the code is the state vector,
not that.

Proposed formalization:

- `Ω` — the ground state: unbounded, continuous, with no coordinates and no state space.
- A **frame** is `F = (S, π, M, ε, ε_max)` where `π : Ω → S` is the bounding act (a
  quotient or compression), `M ⊆ S` the invariants, `ε` a cost on `S`, `ε_max` a budget.
- The gate sees only `S`. It never sees `Ω`, and cannot.

Consequence, and it is the honest limit of the whole project: **the framework
guarantees precision inside a frame, never the correctness of the frame.** A bad `π`
is invisible to the gate. That is not a defect to be fixed; it is what "the limit is
the boundary" means once written down.

**Decided (author, this round).** (A) `obligation ≤ capacity` is the universal form
of `M` — universal in form, domain-specific in content. (B) Emotion-as-trace goes in
as a hypothesis with a falsifier. (C) The familiarity trap is named as a terminal
condition. (D) The paper is descriptive, not prescriptive.

**Result so far.** Lemma R (refinement) is stated and tested — `docs/STRUCTURE.md`
§8, `tests/test_refinement.py`. Case (iii) is the one that matters: a permissive
refinement silently widens what the gate admits, demonstrated through the real gate.

### Q1b — Can a frame be wrong, and would we notice?

The framework cannot see `Ω`, but it can see its own proposals fail. That gives one
indirect instrument:

> A frame is **well-posed** if a non-trivial share of proposals is admissible.
> A persistently high `C3` failure rate means the declared `M` is not the invariant
> family the system can actually maintain — the boundary is fighting the proposals,
> which is evidence the boundary is drawn wrong, not that the world is hostile.

This is the only place the ground state shows up in the data: as a mismatch between
what you declared and what your own system keeps trying to do. It is a diagnostic,
not a proof — a genuinely hostile environment produces the same signal — but it is
measurable, and it is the closest the framework can get to auditing its own frame.

### Q2 — Is the schema invariant under refinement?

The claim "any model" needs a property, not three examples. Candidate:

> **P1 (refinement).** If `F′` refines `F` — `S′` refines `S`, `π′ = ρ∘π`, `M′ = ρ⁻¹(M)` —
> then a transition is admissible in `F` iff its image is admissible in `F′`.

If P1 holds, how finely you cut the state changes the resolution, not the logic.
If it fails, the schema is resolution-dependent and the "any model" claim weakens to
"any model at a chosen grain".

Testable today on the adapters: split `capital` into `cash + collateral` with the sum
preserved; split `tokens` into `prompt + completion`; refine the queue into
`queue_by_class`. Cheap, and it is the single highest-value experiment in this list.

### Q3 — Are the five conditions exhaustive?

§2 of `STRUCTURE.md` gives an argument, not a proof. What would settle it: a search
over commit-failure taxonomies in systems literature (databases, networks, schedulers,
type systems), checking that every documented failure mode maps to one of the five.
Any residue is a sixth condition — or a proof that the five are not exhaustive.

### Q4 — Is the ladder order forced?

The derivation says C3 ≻ C5 ≻ C4 ≻ C1 ≻ C2 is the order of irreversibility. A domain
whose harm ordering differs would refute it. This is a prediction, and predictions
should be written before the test.

### Q5 — Does `C3` alone carry the domain?

The adapter work suggests four conditions are structural and only C3 is domain-specific.
That is a strong claim and currently rests on three domains. It should be stated as a
conjecture and attacked.

## 3. Pending, with cost

| # | item | cost | blocked by |
|---|---|---|---|
| 1 | ~~epigraph, page 1~~ | done | placed in v2.2, attributed to the essay |
| 2 | P1 refinement test on the three adapters | 2 h | — |
| 3 | `sqlite3` adapter (independent, stdlib) | 3 h | — |
| 4 | ground-state section (Q1) in the paper | 4 h | decision: paper or separate note |
| 5 | adversarial search for a sixth condition (Q3) | 1 day | — |
| 6 | ladder counter-domain (Q4) | 1 day | needs a domain with a different harm order |
| 7 | paper integration of results | 4 h | 2–6 |
| 8 | test-count drift guard (assert README/abstract match `pytest --collect-only`) | 1 h | — |

## 4. Domains worth trying — free, local, independently documented

The point of these is that their semantics were written by other people, so agreement
is evidence rather than restatement. All run offline with no paid API.

| system | access | C3 (boundary) | C5 (reversibility) | C4 (budget) | what would falsify us |
|---|---|---|---|---|---|
| **sqlite3 transactions** | stdlib | constraint / uniqueness violation | `ROLLBACK` availability | `busy_timeout`, lock wait | a commit that violates a constraint while all five hold |
| **git index + merge** | local CLI | merge conflict | `index.lock` atomicity | none natural (weak C4) | a conflict reported with `M` satisfied |
| **TCP congestion control** | RFC 5681, simulated | packet loss / queue overflow | retransmit vs irrevocable send | congestion window | loss at `cwnd` below the path capacity |
| **pip resolver** | local, offline wheels | version conflict (UNSAT) | backtrack vs pin | resolution budget | a conflict resolved without backtracking |
| **GNU make** | local CLI | cycle in the DAG | `.PHONY` / partial rebuild | none natural | a stale target treated as fresh |
| **stockfish** | local binary | illegal move | irreversible vs reversible move | clock | time forfeit with budget remaining |

Recommended order: **sqlite3**, then **TCP**, then **pip**. sqlite3 is in the standard
library, its isolation semantics are documented independently of this paper, and
`BEGIN IMMEDIATE` / `ROLLBACK` is an atomic-probe mechanism that predates the framework
by decades — which makes it the cleanest possible test of C5.

## 5. Protocol: pre-registration

The strongest objection to any adapter written here is that the same hand wrote the
schema and the domain. Pre-registration answers it cheaply:

1. Before touching the domain, commit `docs/prereg/<domain>.md` stating what the gate
   should predict: which conditions will bind, which operators will fire, where the
   `ε_max` cliff sits.
2. Run it. Commit the raw output.
3. Compare. Publish the misses with the hits.

A prediction that fails is worth more than three that succeed, and it is the only way
"works across domains" stops being a claim about the author's imagination.

## 6. Ship criteria

Ship when all of these hold, and not before:

- [ ] P1 (refinement) tested and reported, pass or fail
- [ ] at least two independent-system adapters, pre-registered, results committed
- [ ] zero invariant violations across every domain in CI
- [x] Q3 search documented: 133/133 errno constants classified, residue 0 (`docs/EXHAUSTIVENESS.md`)
- [ ] Q1 written down, with the frame-validation limit stated plainly
- [ ] paper §10 upgraded only for what was actually measured
- [ ] one command reproduces everything: `pip install -r requirements.txt && python -m pytest -q`

## 7. Notation and cross-references

| symbol | meaning | defined in |
|---|---|---|
| `Ω` | ground state — unbounded, no frame surjective onto it | §2 Q1 |
| `F = (S, π, M, ε, ε_max)` | a frame | §2 Q1 |
| `S` | state space | §2 Q1 |
| `π : Ω → S` | the bounding map | §2 Q1 |
| `M` | invariant family; universal form `obligation ≤ capacity` | §2 Q1 |
| `ε`, `ε_max` | probe cost, probe budget | §2 Q1 |
| `A_t` | admissible set at tick `t` | `STRUCTURE.md` §8 |
| `C1…C5` | the five conditions | `STRUCTURE.md` §2 |
| `P` | the gate | `STRUCTURE.md` §2 |

Section numbers move when docs grow. **This table is the index of record**: when a
section is renumbered, update every reference in `README.md`, `STRUCTURE.md`, this
file, and the paper's `.tex` in the same commit. `§` is a reference, not a symbol —
`S` is the state space.

## 8. Results so far

| experiment | outcome |
|---|---|
| Lemma R (refinement) | (i) holds, (ii) conservative, (iii) permissive refinement widens admission — demonstrated in the real gate |
| sqlite3 exhaustive | 90/90 agreement with the engine's own constraint check |
| sqlite3 dynamic | 0 false positives over 200 ticks; 0 violations |
| `C1` ablation | 10 false positives without freshness tracking → 0 with it |
| `C4` vacuity in sqlite | predicted, confirmed: no `CausalInversion` |
| git conflict model | **1 prediction falsified** (adjacent lines conflict); corrected and recorded |
| git `--abort` | `HEAD` and `write-tree` byte-identical after abort |
| TCP lead time | C2 fires 12 ticks before overflow = `buffer / deficit`, exact |
| TCP operator | **1 prediction falsified** — C2 has no proposal-level repair |
| TCP permanent overload | `A_t → ∅` permanently; halt is correct, repair is frame-level |
| errno exhaustiveness | 133/133 classified, **residue 0**; C3 51.9%, C4 0.8% |
| kernel capacity | `RLIMIT_FSIZE` matches the gate at every size incl. both sides of the boundary |
| real `C2` (OS pipe) | 480/s offered vs 103/s served → C2 fails; pipe blocks at 0.149 s (predicted 0.170 s) |
| make staleness | agrees on every mtime ordering; on a cycle make warns and continues, the gate refuses — **predicted** |
| kernel permissions | gate and kernel agree on all five modes, read and write |
| z3 budget | `unknown` below the limit, gate refuses; one decision costs 45,133 units; cost is not a function of input size |
| observation check | naive capacity identity refuted by exactly the reservation; drop the reservation and the correction becomes undetermined |

## 9. Paper status

The paper was restructured in v2.2 from a specification-with-abstract into a
problem-first paper: Section 1 states the problem and the result, Sections 2--6 give the
mechanism, Section 7 gives the evidence in ascending order of independence, Section 8
separates proved from measured from modelled, Section 9 states the limitations.

Removed: the abstract, the "unified mechanics" framing, the prescription, and the claim
that the five conditions are sufficient. Added: the capacity law at two levels, the `C2`
asymmetry, the admissible-set dynamics, the refinement lemma, the oracles, the errno
enumeration, and the honest ablation row showing `C1`/`C2` cost 1.2% and buy liveness
rather than cost.

Every figure in Sections 4 and 7 is re-run by `benchmarks/verify_paper.py` on every push.
Section 10.2's figures are from the development machine; the test suite checks the relation
there, not the constant.

Section 10 is now two modes of use: 10.1 an act through the gate, 10.2 an observation
checked against an invariant.

## 10. Order of work

1. **P1** — cheapest, and it either supports or breaks the central claim.
2. **sqlite3** — first independent system, pre-registered.
3. **Q1** — write the ground state down; it reframes §2 and §10.
4. **Q3** — the exhaustive-search pass over documented failure taxonomies.
5. **TCP / pip** — second and third independent systems.
6. Paper integration, then one release that carries all of it.

Items 2 and 4 of §3 are decisions for the author, not work items.
