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

Their state spaces share nothing: `Real` + `Int`, three `Int`s, and `Int` + `Int` +
`Bool`. What transfers is the decision procedure, not the data.

**The caveat that keeps this honest.** These adapters were written by the same hand
as the schema. They show that the interface is *sufficient* — three unrelated
domains can be expressed through it without touching the gate — not that the
domains are independent evidence. The independent test is a system someone else
built: take a real scheduler, a real transaction manager, a real agent runtime, and
ask whether its observed failure modes land in the five and its repairs in the four.
That experiment has not been run, and until it is, §10 of the paper's "modeled" row
stays where it is.

## 8. What it buys

Portability with accountability. To apply the framework you name five parameters, and
then every claim becomes checkable in that domain. The paper does this twice
(cognition, flash loans); `examples/tool_agent_demo.py` does it a third time.

The schema also predicts before you look: a cliff at `ε_max`, a surge in
CausalInversion when cost is bounded but the bet is priced as permanent, deadlock
when C1 or C2 is pinned — the same four operators, whatever the domain's content.
That prediction is what separates a schema from a metaphor.
