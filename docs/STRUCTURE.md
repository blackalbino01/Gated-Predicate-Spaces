# The Structural Claim

*What is domain-agnostic in Gated Predicate Spaces, and what is not.*

## 1. The framework is a schema, not a state space

The paper makes no claim to know the state space or the state vector of any system.
It takes five things as parameters and states how they must relate:

| parameter | what it is | cognition | flash loan | tool agent |
|---|---|---|---|---|
| `S` | state space | somatic / economic state | ledger + pool state | context + world state |
| `T` | proposal relation | an intention | a trade sequence | a tool call |
| `M` | invariants not rewritten | identity, core beliefs | capital conservation, fee | schema, policy |
| `ε` | cost functional | effort, exposure | gas | tokens, latency |
| `ε_max` | budget for one probe | what a step may cost | gas limit | spend cap |

Everything the framework says is a constraint on these five, never a claim about
their contents. To apply it to a domain you must name the five; the theory then
states what must hold.

**This is the sense in which the framework is domain-agnostic.** Not coverage — it
has not been tried on many domains — but *form*: it quantifies over models rather
than assuming one. A schema is portable because it is silent about what it is
applied to.

## 2. Why exactly five conditions

A commit is a priced, located, reversible-or-not transition. Any such transition can
be wrong along five dimensions, and each condition is the question that dimension
asks:

| # | question | condition | fails when |
|---|---|---|---|
| C1 | Is the state I am deciding from the world as it is now? | freshness | the snapshot is stale |
| C2 | Can I form snapshots at least as fast as the world changes? | rate matching | `v_sys < v_env` |
| C3 | Where does the transition land? | boundary validity | `x′ ∉ ∂M_safe` |
| C4 | What does it cost, and is that within budget? | commitment bound | `ε ≥ ε_max` |
| C5 | If it fails, is the failure free of permanent damage? | reversibility | the probe cannot be undone |

Exhaustiveness argument: a sixth condition would have to name a way for a commit to
be wrong that is not about *what is* (C1), *how fast* (C2), *where it lands* (C3),
*what it costs* (C4), or *whether it can be undone* (C5). The obvious candidates
collapse — "the wrong goal" is a C3 failure because the goal is part of `M`, or a C1
failure because the goal estimate is stale; "the wrong time" is C1 or C2; "the wrong
amount" is C4.

This is an argument, not a theorem, and §10 of the paper says so. Its virtue is that
it can be attacked: produce a sixth failure mode and the schema is incomplete.

## 3. Why the ladder has that order

The routing priority `C3 ≻ C5 ≻ C4 ≻ C1 ≻ C2` is not stipulated. It is the order of
irreversibility:

| failure | what it destroys | recoverable by |
|---|---|---|
| C3 | the invariant itself | nothing |
| C5 | your position, with no way back | luck |
| C4 | the budget | earning |
| C1, C2 | time | waiting |

The gate repairs the most irreversible failure first, because that is the one you
cannot repair later. C1 and C2 share a single operator for the same reason: both are
repaired by time, so they collapse into one response.

Under this reading the ladder is derivable from the harm ordering. A domain that
inverted it would be one whose harm ordering differs — a testable claim rather than a
stylistic choice.

## 4. Why the bound is not optional

A decision that costs nothing means nothing. With `ε_max = ∞` every transition is
admissible, the gate has no preference, and there is no decision left to make. The
budget is not a safety limit bolted onto the mechanism; it is what makes the gate a
gate. Bounds are the precondition of precision, not its enemy.

This is the one claim in the framework that is normative rather than descriptive, and
it is worth marking as such.

## 5. What the schema does not supply

- The state space `S`, or what a state vector is.
- The contents of `M`.
- The units of `ε`.
- The proposal mechanism `T`.

It supplies only the relations among them. Two systems with entirely different `S`
can be checked against the same five conditions, and that is the whole of the
universality claim.

## 6. How to break it

1. A sixth failure mode (§2).
2. A domain where all five hold and the system still commits something unsafe — the
   conjunction is not sufficient.
3. A ladder inversion where a lower condition should outrank a higher one.
4. A domain where C1 and C2 require different repairs.

Each is checkable in a concrete domain. None has been found; the search has not been
exhaustive, and saying so is part of the claim.

## 7. The adapter interface

`gps/adapters/` is the schema as code. An adapter supplies five things:

| hook | what it provides | example |
|---|---|---|
| `schema` | field → z3 sort | `{"capital": "Real", "blocks_left": "Int"}` |
| `invariants(post)` | `C3`: `M` as a predicate | `capital ≥ 0 ∧ window ≥ 0` |
| `price(proposal)` | `ε` for one probe | gas, CPU slice, tokens |
| atomicity | `C5` | single block, preemptible, dry run |
| `observe / propose / commit / operate / audit` | runtime hooks | domain dynamics |

It supplies **no** formula for `C1`, `C2` or `C4`, no ladder, and no loop. Those
are built once in `base.py` and shared. `tests/test_cross_domain.py` asserts that
no adapter overrides `SchemaGate.evaluate` or `SchemaLoop.run` — if one could, the
schema claim would be decorative.

Three domains, 120 ticks, seed 7 (`python benchmarks/run_cross_domain.py`):

```
domain       commits refusals  eps/commit violations   TemporalD  CausalInv  Narrative  ActiveAvo
flash_loan        45       75        0.87          0          18          1         12         44
scheduler         35       85        1.34          0          70          1         14          0
tool_agent        37       83      238.65          0          48          1          7         27
invariant violations across all domains: 0
operators exercised: 4/4
```

Their state spaces share nothing: `Real` + `Int`, three `Int`s, `Int` + `Int` +
`Bool`, and a TCP window. What transfers is the decision procedure, not the data.

### The one asymmetry: `C2` has no proposal-level repair

`C3`, `C4` and `C5` can all be repaired by changing the proposal — land somewhere
else, make the probe cheaper, wait for atomicity. `C1` is repaired by refreshing the
snapshot. `C2` compares the *system's* rate against the world's, and no proposal can
change the system's rate.

So a sustained `C2` failure is a **frame-level** problem, not a transition-level one.
Measured in the TCP domain (the companion repository's `docs/prereg/tcp.md`): with arrivals at 6 and service at
5, the gate halts at tick 40 and stays halted, while the buffer would have overflowed
at tick 52 — twelve ticks of warning that no operator can spend, because the repair
is not in the transition. The halt is correct: the system cannot pretend to keep up.
Under transient overload waiting is enough and the operator works; under permanent
overload waiting is not a repair and the admissible set stays empty.

**The caveat that keeps this honest.** These adapters were written by the same hand
as the schema. They show that the interface is *sufficient* — three unrelated
domains can be expressed through it without touching the gate — not that the
domains are independent evidence. The independent test is a system someone else
built: take a real scheduler, a real transaction manager, a real agent runtime, and
ask whether its observed failure modes land in the five and its repairs in the four.
That experiment has not been run, and until it is, §10 of the paper's "modeled" row
stays where it is.

## 8. The admissible set

The gate is a filter. What it admits at time `t` is

```
A_t = { p : P(p) = SAT }
```

The system's life is the trajectory of `A_t`, not of its state. Three limits:

- `A_t → ∅` — no admissible move. **Death.** Feedback cannot recover, because
  correction is only defined on states you can still leave. This is why the gate
  must be feedforward: it is not an optimisation over feedback, it is the
  precondition for feedback having anything to steer.
- `A_t → {p*}` — one admissible move left, and it is the one already taken.
  **The familiarity trap.** Monotone constraint-tightening produces it, so it is
  structurally forced by closure rather than a psychological accident. The only
  in-system thing that widens `A_t` without touching `M` is the atomic probe:
  `C5` is the anti-ossification valve.
- `A_t` large, `M` holding — **health**.

Capacity is then measurable rather than metaphorical: `|A_t|`. The
capacity–obligation law is `obligation ≤ |A_t|`.

### The law at two levels

`ε` is a term (a cost functional), not a predicate; `ε ≤ ε_max` is the predicate.

- **Domain level** — `obligation(x) ≤ capacity(x)`, a constraint inside `M`,
  tested by `C3`.
- **Probe level** — `ε ≤ ε_max`, the same law with the *act of checking* as its
  object: the obligation is the cost of finding out, the capacity is the budget,
  tested by `C4`.

So `C4` is `C3` applied to the gate's own operation. The gate obeys the law it
enforces — self-similar at one level of reflection. This is why `ε_max` is not an
engineering knob: it is the framework's own capacity constraint, and removing it
leaves the gate with no capacity to respect.

### Lemma R (refinement)

Let `F = (S, π, M, ε, ε_max)` and `F′ = (S′, ρ∘π, M′, ε, ε_max)`.

| case | condition | consequence |
|---|---|---|
| (i) | `M′ = ρ⁻¹(M)` | `p′` admissible in `F′` ⟺ `ρ(p′)` admissible in `F` |
| (ii) | `M′ ⊊ ρ⁻¹(M)` | admissible in `F′` ⟹ admissible in `F` (conservative) |
| (iii) | `M′ ⊋ ρ⁻¹(M)` | admissible in `F′` ⇏ admissible in `F` (**permissive, unsafe**) |

Case (i) says a lossless refinement is free: cut the state finer and the verdicts
agree. Case (iii) is the warning — refining a model can *silently widen* what it
permits, because the finer frame no longer carries the constraint the coarse one
did. That is the standard way a model upgrade becomes a safety regression, and it
is why refinement must be checked, not assumed.

All three cases are tested in `tests/test_refinement.py`, including (iii) through
the real gate rather than through Z3 alone. Case (i) is close to definitional; the
content of the lemma is in (ii) and (iii).

## 9. Oracles: the gate against systems that never heard of it

An **adapter** is a model of a domain, and it tests whether the interface is
sufficient. An **oracle** is a real system that already makes the decision, and it
tests whether the gate's verdict matches an independent implementation. The second
is the stronger test, because the semantics were written by someone else.

### sqlite3 — `oracles/sqlite_ledger.py` in the companion repository

A table with `CHECK (qty BETWEEN 1 AND 10)` and `sku` as `PRIMARY KEY`. The
invariant is written twice and separately: as SQL DDL that sqlite enforces, and as
a Z3 predicate over the post-state. Then the gate decides and sqlite executes.

| check | result |
|---|---|
| exhaustive agreement, 3 table states × 6 quantities × 5 keys (90 cases) | **90/90** |
| 200-tick run, gate in front of the engine | 0 false positives, 0 violations |
| `C4` vacuous, as predicted (one statement, constant cost) | no `CausalInversion` |
| stale snapshot, freshness **not** tracked | **10 false positives** |
| stale snapshot, freshness tracked | **0 false positives**, 10 `TemporalDelay` |

The last two rows are the same world and the same seed with one variable changed.
Ten cases where the gate said SAT and sqlite said `IntegrityError`; with `C1`
enforced, those ten become `TemporalDelay` and the false positives go to zero. That
is a measurement of what `C1` is for, against a real engine rather than a model.

### git merge — `tests/test_git_conformance.py`

Prediction: a merge conflicts iff both sides modify the same region.

| ours / theirs | observed | naive model |
|---|---|---|
| same line | conflict | ✓ |
| 1 and 3 | clean | ✓ |
| the ends | clean | ✓ |
| **adjacent lines** | **conflict** | **✗** |

**One prediction failed.** git is not line-isolated — edits within one line of each
other are one region, because the diff carries context. The correction is recorded
in the companion repository's `docs/prereg/git.md` rather than folded back into the prediction, because a
pre-registration that gets quietly updated is not a pre-registration.

`git merge --abort` does restore `HEAD` and `write-tree` byte-identically and leaves
no `MERGE_HEAD`. `C5` is exact there.

### What the oracles establish, and what they do not

A third kind of check sits at the edge of the library rather than inside it.
The companion repository's `benchmarks/real_rate.py` measures a real rate on a real OS pipe — 480 chunks/s offered
against 103/s served — hands both numbers to the gate as evidence, and finds `C2` false
from the first tick while the pipe itself blocks at 0.149 s. The clock is read by the
harness and never by `gps/`; `tests/test_no_ambient_clock.py` enforces that. This is the
only real-`C2` witness, and it exists because the rule is about *ambient* time, not about
time.

They establish that `C3` is an accurate encoding of two independent engines' own
admissibility tests, and that `C1` is load-bearing rather than decorative. They do
not establish that the five conditions are exhaustive — both systems could be
describing a subset — and they say nothing about `C2`, which neither domain exercises.

## 10. Exhaustiveness

Answered by enumeration rather than assertion: every constant in `errno` — 133 of
them, written by people who never heard of this framework — is classified into exactly
one bucket. Residue: zero. Full argument and caveats in the companion repository's `docs/EXHAUSTIVENESS.md`.

Two results from it:

- **`C4` is almost absent from nature.** One constant in 133 (`ETIMEDOUT`) budgets
  deliberation. Every other budget in the OS is on *acting* — bytes, descriptors,
  locks. Four conditions are found; `C4` is installed. A bound on `ε` is the only one
  of the five that must be chosen rather than discovered, which is why the third essay
  is about imposing one.
- **Capacity is the largest recognisable family.** 17 of the 69 boundary errors are
  literally `obligation > capacity`, which makes the universal form of `M` an
  observation about the OS's own vocabulary rather than a hypothesis about it.

The kernel was asked directly as well: `RLIMIT_FSIZE` admits exactly `limit` bytes and
refuses `limit + 1` (the companion repository's `oracles/fsize_limit.py` and `tests/test_fsize_conformance.py`).
The gate's verdict matched the kernel at every size tested, including both sides of
the boundary.

## 11. What it buys

Portability with accountability. To apply the framework you name five parameters, and
then every claim becomes checkable in that domain. The paper does this twice
(cognition, flash loans); `examples/tool_agent_demo.py` does it a third time.

The schema also predicts before you look: a cliff at `ε_max`, a surge in
CausalInversion when cost is bounded but the bet is priced as permanent, deadlock
when C1 or C2 is pinned — the same four operators, whatever the domain's content.
That prediction is what separates a schema from a metaphor.
