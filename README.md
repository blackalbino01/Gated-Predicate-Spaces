# Gated Predicate Spaces

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25619182.svg)](https://doi.org/10.5281/zenodo.25619182)

Implementation of the mechanism in *Gated Predicate Spaces: Five Conditions for
Admissible Action in Bounded Systems* (Hussaini Muhammad Auwal, December 2026, v3.33).

An update to a system state is admitted if and only if five predicates are jointly
satisfiable against that state. On refusal the failed set is mapped deterministically to
one of four operators. Time is an input, not a clock. Python 3.11+, `z3-solver`,
`pydantic`, `pytest`, standard library. No network, no threads, no LLM.

---

## Start here

```bash
pip install -e ".[test]"            # z3-solver>=4.12,<5 and pydantic
python -m pytest tests -q           # ~50 s
python examples/one_decision.py     # one decision, printed
```

The paper is `docs/Gated_Predicate_Spaces.pdf`. Every figure it prints is reproduced by
`benchmarks/verify_paper.py`. The companion repository
(`blackalbino01/Gated-Predicate-Spaces-Experiments`) runs every benchmark and checks every
number the paper prints, against this code.

What this does not do, in three lines: it does not prove an invariant you cannot state; it
does not create capacity, so a rate deficit needs upstream shedding or more capacity, not a
better predicate (Theorem 2); and it does not survive a frame shift, it detects one.
The status table states the full list, and `WALKTHROUGH.md` maps each claim to the code and the test
that holds it.

---

## 1. Definitions

### 1.1 Layers

| symbol | object | code |
|---|---|---|
| `Σ = {G, V, M, P}` | state manifold | `models.GroundState` |
| `x(t) = ⟨s(t), m(t), p(t)⟩` | ground state at tick `t` | `GroundState.vector`, `.coupled` |
| `G × V` | temporal layer, writable | `layers.TemporalLayer` |
| `M = ⋂ M_i` | invariant layer, never written | `layers.AtemporalInvariantLayer` |
| `x(t) ⊕ Δ` | post-state of a proposal | `sandbox` shadow copy |
| `digest(snapshot)` | the world a decision read, as an identity | `anchor.SnapshotAnchor`, `sandbox.probe(anchor=, world=)` |

### 1.2 The five conditions

| | condition | predicate | failure means |
|---|---|---|---|
| `C1` | temporal alignment | `coupled ∧ t − t_last_fresh ≤ τ_stale` | the snapshot is stale |
| `C2` | velocity matching | `v_sys ≥ v_env` and `v_sys ≥ v_min` | the system cannot keep up |
| `C3` | manifold preservation | `x′ ∈ M` | the step leaves the envelope |
| `C4` | bounded simulation cost | `ε ≤ ε_max` and `Σε_window ≤ ε_window` | the probe is unaffordable |
| `C5` | atomicity | `probe_permitted` | the act cannot be undone, so it cannot be probed |

`P(x) = C1 ∧ C2 ∧ C3 ∧ C4 ∧ C5`. The gate returns **every** failed condition, not Z3's
minimal unsat core: a core names one sufficient reason for UNSAT, which is the wrong input
for a router, since "you would breach the boundary" and "you cannot afford the probe" call
for different responses. The core is computed and retained as the human-readable cause.

### 1.3 Operators

| failed set | operator | mode | axiom |
|---|---|---|---|
| `C3` | active avoidance | `ACTIVE_AVOIDANCE` | `CA3` |
| `C5` | narrative absorption | `NARRATIVE_ABSORPTION` | n/a |
| `C4` | causal inversion | `CAUSAL_INVERSION` | `CA2` |
| `C1` | temporal delay | `TEMPORAL_DELAY` | n/a |
| `C2` | temporal delay | `TEMPORAL_DELAY` | `CA4` |

`unsat_router.ROUTING_TABLE` is total over the 32 subsets of `{C1..C5}` and
deterministic; `tests/test_invariants.py` checks both.

### 1.4 Completeness axioms

Extracted from 1,600-tick runs, declared in `models.COMPLETENESS_AXIOMS`, enforced at the
point of use, covered by `tests/test_completeness.py`.

| | axiom | closes | enforced at |
|---|---|---|---|
| `CA1` | rolling replenishment budget | `C4` spend that never recovers | `C4` window |
| `CA2` | gain-capped causal inversion | `T2` overshoot | `CAUSAL_INVERSION` |
| `CA3` | global safe-envelope intersection | `T4` local-repair escape | `ACTIVE_AVOIDANCE` |
| `CA4` | minimum routing floor | `C2` starvation under repair | `v_sys ≥ v_min` |

### 1.5 Time

The library does not call `time.time()` or `datetime.now()`; `tests/test_no_ambient_clock.py`
enforces this by AST. Time enters as data: the tick index, `age`, `τ`, `v_env`, `v_sys`,
`ε`. A harness may read a clock at the edge and pass the value in; the model cannot
distinguish it from any other input.

---

## 2. Claims and evidence

### 2.1 The paper's propositions

The paper states its claims without naming files, so this is the bridge. Each row is where
the claim is decided in code; the paper's own table gives the method.

| paper | statement | where |
|---|---|---|
| Proposition 1 | the invariant region is `obligation ≤ capacity` in every domain | proved in the paper; four adapters implement it: `gps/adapters/flash_loan.py`, `scheduler.py`, `tcp_congestion.py`, `tool_agent.py` |
| Proposition 2 | `P(p)` is satisfiable iff the proposal is admissible | `gps/gate.py`, `tests/test_invariants.py` |
| Theorem 1 | soundness, conditional on frame stability | `gps/sandbox.py`, `gps/stability.py` (`FrameClock`), `tests/test_stability.py` |
| Theorem 2 | `C2` alone admits no proposal-level repair | proved in the paper; `tests/test_tcp_conformance.py` is the TCP instance |
| Proposition 3 | refinement (i)–(iii) | `gps/refinement.py` (`compare_regions`), `tests/test_refinement.py`, `tests/test_refinement_api.py` |
| Proposition 4 | four operators exhaust a closed frame | `gps/unsat_router.py` (`ROUTING_TABLE`), `tests/test_completeness.py` |

The routing table in the paper is compared row for row with `ROUTING_TABLE` by
`benchmarks/verify_paper.py`, so a change to one without the other fails `./verify.sh`.


| claim | status | evidence |
|---|---|---|
| `C1 ∧ … ∧ C5` decides admissibility exactly as specified | proved, tested | `tests/test_gate_truth_table.py` (32 rows), `tests/test_invariants.py` |
| probe, commit and rollback are atomic; `ε` is conserved | proved, tested | `tests/test_invariants.py` |
| routing is total and deterministic over the five failure sets | proved, tested | `gps/unsat_router.py`, `tests/test_invariants.py` |
| `CA1`–`CA4` hold over 1,600-tick horizons | measured | `tests/test_completeness.py` |
| the gate costs 1.08 `ε` per valid commit against 7.46 and 6.53 | measured | `benchmarks/run_comparison.py` |
| `C3 ∧ C4 ∧ C5` is 1.2% cheaper than the full conjunction; `C1`/`C2`/`C5` are load-bearing for liveness | measured | `benchmarks/run_ablation.py`, `run_stuck_false.py` |
| an observed row is checked deductively; `UNDETERMINED` when the row does not decide | measured | `tests/test_observation.py` |
| `C1` agrees with GNU make on staleness, including the missing-prerequisite and cycle divergences | measured | separate experiments repository |
| `C3` agrees with the kernel's permission check over 512 read and write permission modes, and over five byte counts around `RLIMIT_FSIZE` | measured | separate experiments repository |
| `C4` refuses an unaffordable probe; cost is not a function of input size | measured | separate experiments repository |
| 104 of the 133 errno constants fall under the five conditions; the other 29 are exclusions with stated reasons (14 precondition, 4 substrate fault, 11 obsolete); 0 are unclassified | measured | separate experiments repository |
| 61 of 133 constants are reproduced by a syscall and all 133 are audited against the kernel's wording | measured | separate experiments repository |
| the naive capacity identity is refuted by exactly the filesystem reservation | measured | separate experiments repository |
| each model's boundary is stated with a case, in each direction, and no case has both admitting | measured | separate experiments repository |
| four domains instantiate one object with different `M` | constructed | the definitions and refinement sections |
| the partition is total over a second, independent vocabulary: 40 HTTP codes, 23 under the predicates, 17 exclusions, residue 0 | measured | separate experiments repository |
| an observed breach is attributable to the frame or to the act: 340 planted breaches, the epoch attributes all 340, a digest 337 | measured | separate experiments repository |
| the gate pays for itself at 25 tokens per evaluation and not at 50 in a tool loop | measured | separate experiments repository |

---

## 3. Scope

Stated as claims about what the code does and does not establish.

- **Not universal problem solving.** The framework decides whether one transition is
  admissible and what to do when it is not. Domain independence is shown by construction
  (one formal object, several instantiations), not by sampling independent domains.
- **The constructed domains test the interface, not the conditions.** Four of the eight
  domains are built here. They show that one object instantiates across domains; they do not
  show that the conditions are necessary in any domain nobody built.
- **"Less brute force" is local.** Inside the decision loop the gate replaces successor
  enumeration with five predicate evaluations. No general search-efficiency claim.
- **The baselines are internal.** Both controls were written here. There is no comparison
  against an external planner or against human subjects.
- **The ladder order is not the safety mechanism.** Permuting the ladder through all 120
  orders leaves invariant violations at zero, so what keeps the state inside `M` is the
  atomic post-condition, not the order. The order moves how many proposals stay admissible,
  not safety, and it moves that through one thing only: where `C4` sits relative to `C1` and
  `C3`. Grouping the 120 orders by those two relations leaves the total constant inside every
  group, and no single relation does. The published order puts `C3` first and admits 222; an
  order with `C4` ahead of both admits 226. Execution is not a variable, since the gate admits a
  post-state or it does not, so this is an admissibility count, not a speed measurement. The
  order is a parameter (`SchemaLoop(..., order=...)`), so it can be varied without patching a
  module global. The paper's section on the four operators states this.

---

## 4. Reproduce

```bash
pip install -r requirements.txt     # or scripts/setup.sh, which also installs LaTeX
python -m pytest tests -q           # ~50 s
python examples/one_decision.py     # the worked example of the paper
python benchmarks/run_comparison.py # three-way, 240 ticks
python benchmarks/run_ablation.py   # 32 subsets x 20 seeds
python benchmarks/run_epsilon_sweep.py
python benchmarks/run_stuck_false.py
python benchmarks/run_cross_domain.py
python benchmarks/verify_paper.py   # every figure the paper prints
python -m gps domains               # the four adapters
python -m gps decide scheduler -n 20
python -m gps frame --all           # every adapter's frame contract
python -m gps vocabulary ../gps-experiments/vocabulary/eai.json   # audit any failure vocabulary
```

`gps vocabulary` is the whole audit in one command: point it at a JSON list of
`{"code", "bucket", "reason", "also"}` rows and it reports whether anything is unclassified,
whether every exclusion carries a reason, and which rows were adjudicated. The paper's third
vocabulary, the 12 resolver failures, is audited this way and the gate pins its verdict.

`verify_paper.py` exits non-zero if any printed figure disagrees with the code.

The `z3-solver<5` pin is deliberate. Version 5 changes cost behaviour and fails
`tests/test_z3_budget.py`, which asserts that the solver's cost is not a function of input
size, a claim the paper relies on.

`../gps-experiments/verify.sh` runs both suites and every benchmark in the companion
(clone it under that name, or adjust the path, since the repository is
`Gated-Predicate-Spaces-Experiments`)
repository, and exits non-zero if any number the paper prints has moved.

---

## 5. Symbols → code

| symbol | implementation |
|---|---|
| `Σ = {G, V, M, P}` | `models.GroundState`, `layers.TemporalLayer`, `layers.AtemporalInvariantLayer` |
| `x(t) = ⟨s(t), m(t), p(t)⟩` | `GroundState.vector`, `.coupled` |
| `M_i`, `∂M_i`, `∂M_i/∂t = 0` | `models.InvariantModel`, `.domain`, `ConfigDict(frozen=True)` |
| `M = ⋂ M_i` (the safe envelope) | `layers.AtemporalInvariantLayer.safe_envelope` |
| `v_env`, `v_sys` | `layers.TemporalLayer.v_env`, `.v_sys` |
| `P(x) → {SAT, UNSAT}` | `gate.DeductiveRoutingGate.evaluate()` |
| `coupled ∧ t − t_last_fresh ≤ τ_stale` | `gate.CONDITION_NAMES[0]`, `GateConfig.tau_stale` |
| `v_sys ≥ v_env` and `v_sys ≥ v_min` | `gate.CONDITION_NAMES[1]`, `GateConfig.v_min` |
| `x′ ∈ M` | `gate.CONDITION_NAMES[2]`, `GateSnapshot.predicted` |
| `ε ≤ ε_max` and `Σε_window ≤ ε_window` | `gate.CONDITION_NAMES[3]`, `GateConfig.eps_cap`, `.eps_window_budget` |
| act can be undone, so it may be probed | `gate.CONDITION_NAMES[4]` |
| `T_k` | `unsat_router.ROUTING_TABLE` |
| `δ_max` | `models.DELTA_MAX` → `FeedforwardRouter.delta_max` |
| `ε`, borrow → verify → repay-or-revert | `sandbox.AtomicFlashLoanEvaluator.fee` |
| four mechanisms | `engine.GatedAgent` |

### 5.1 Reading the paper with this README

The paper and this README were written at different times and use different symbols for the
same objects. The paper is the authority for the theory; this table is the bridge.

| paper | here |
|---|---|
| frame `F = (S, M, ε, ε_en)` | `Σ = {G, V, M, P}` with `ε_max` for `ε_en` |
| proposal `p = (x′, a)` | `x(t) ⊕ Δ` with `probe_permitted` for `a` |
| `x′ ∈ M` | `x′ ∈ M`, where `M = ⋂ M_i` is the safe envelope |
| `∂M` (the boundary) | `∂M_i`, the edge of each model's region |
| `τ` (evidence age bound) | `τ_stale` |
| `v_min` | `v_floor` / `v_sys_floor` |
| the four operators, by name | `T_k`, `unsat_router.ROUTING_TABLE` |

| row + invariant → verdict | `observation.check`, `Outcome` |

The gate is evaluated twice in different forms: as a pre-condition on `x(t)` over the
snapshot, and as a post-condition on `x(t) ⊕ Δ` in the sandbox's shadow copy. The second
makes rollback atomic; the first makes refusal cheap. `C3` is the condition that depends
on this: it tests the predicted post-state, not the present one, because the sandbox
guarantees the present is legal and a test on it could never fail.

---

## 6. Use

One decision:

```python
from gps.adapters import FlashLoanAdapter
from gps.adapters.base import Proposal, SchemaGate
from gps.unsat_router import FeedforwardRouter

adapter = FlashLoanAdapter(seed=7)
result = SchemaGate(adapter).evaluate(
    adapter.observe(0),
    Proposal(post={"capital": -3.0, "fee_due": 100.9, "blocks_left": 0}, price=1.0, atomic=True),
)

result.sat                                    # False
result.failed                                 # ('C3',)
FeedforwardRouter.select(result.failed).value # ActiveAvoidance
```

One observation:

```python
from gps.observation import Observation, check

schema = {"total": "Int", "used": "Int", "free": "Int", "reserved": "Int"}
invariants = {"naive": lambda v: v["used"] + v["free"] == v["total"]}
row = Observation(at=0, values={"total": 100, "used": 60, "free": 40, "reserved": None})

verdict = check([row], invariants, schema)[0]
verdict.outcome       # Outcome.HOLDS
verdict.violating     # None
```

Outcomes are `HOLDS` (no completion violates), `VIOLATED` (no completion satisfies),
`UNDETERMINED` (some completion does each). A field set to `None` is unobserved and is
filled by the solver rather than assumed.

A new domain supplies `schema`, `invariants`, `observe`, `propose`, and the four
parameters `τ_stale`, `v_floor`, `eps_cap`, `v_env`/`v_sys` telemetry. Nothing else is
domain-specific; see `gps/adapters/base.py`.

Tool-call middleware, transport-agnostic (`gps/middleware.py`):

```python
from gps.middleware import GatedAgentWrapper, gated_tool

@gated_tool("execute_trade", effect=lambda a: (-a["notional"], -0.1 * a["notional"], 0.0))
def execute_trade(notional: float) -> str: ...

wrapper = GatedAgentWrapper([execute_trade], invariants=..., temporal=..., gate=..., sandbox=...)
wrapper.tools_schema()          # OpenAI `tools` array
wrapper.run(llm, messages)      # every call gated
```

A refused call returns `{"status": "UNSAT", "executed": false, "steering": {...}}` rather
than raising. Invariants of the wrapper, each covered by `tests/test_middleware.py`: a tool
that did not run does not move the ledger; a tool's effect is exact, so a ruinous step is
reported as `C3` and not as cost; `C5` withheld implies no acting operator is available;
`suggested_max_step` is the largest step that would have been legal from the pre-steering
state.

The result names the conditions that failed, and passing `log=DecisionLog(...)` to the wrapper
records every call, admitted or refused, so the refusals an operator will be asked about
later are on the record and not only in a context window that has since been truncated.

---

## 7. Layout

```
gps/
  models.py        state, bounds, manifolds, verdicts, completeness axioms
  layers.py        TemporalLayer (G×V), AtemporalInvariantLayer (M)
  gate.py          Z3 five-condition gate
  sandbox.py       atomic probe / commit / rollback, ε ledger
  unsat_router.py  T1–T4 operators, selection ladder
  observation.py   observed row against invariant, deductively
  anchor.py        snapshot digest: decides C1 at commit instead of defaulting to it
  stability.py     FrameClock: counts frame moves between commits
  refinement.py    compare_regions: does a schema change widen admission
  decision_log.py  DecisionLog: append-only, hash-chained decision record
  vocabulary.py    audit: is a failure vocabulary totally classified
  diagnose.py      audit_frame: can an adapter's stability check fire
  cli.py           python -m gps domains | decide | frame | vocabulary
  adapters/        schema instantiation: flash loan, scheduler, TCP window, tool agent
  engine.py        gated loop, two baselines, run ledger
  environment.py   seeded adversarial telemetry
  scenario.py      manifolds M1/M2, factories
  middleware.py    @gated_tool, GatedAgentWrapper
benchmarks/        comparison, ablation, epsilon sweep, forced-false, cross-domain, verify_paper
examples/          one_decision.py (the paper's worked example), tool_agent_demo.py
tests/             the suite the gate and CI run
docs/
  Gated_Predicate_Spaces.pdf      the paper
  src/Gated_Predicate_Spaces.tex  source; rebuild with pdflatex (TinyTeX works, no root needed)
formal/            the six formal claims in Lean 4; see formal/README.md
scripts/setup.sh
```

The `formal/` directory states the paper's six formal claims in Lean 4 and records where they
are weaker than the prose. It is a readiness check rather than a proof of the paper, and
`formal/README.md` says plainly what it does not establish. Building it needs elan and takes
seconds; the Python suite and the gate run without it.

---

## 8. Reference

Hussaini Muhammad Auwal, *Gated Predicate Spaces: Five Conditions for Admissible Action in
Bounded Systems*, December 2026 (v3.33). `docs/Gated_Predicate_Spaces.pdf`.
