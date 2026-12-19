# Gated Predicate Spaces

Implementation of the mechanism in *Gated Predicate Spaces: Five Conditions for
Admissible Action in Bounded Systems* (Hussaini Muhammad Auwal, December 2026, v2.2).

An update to a system state is admitted if and only if five predicates are jointly
satisfiable against that state. On refusal the failed set is mapped deterministically to
one of four operators. Time is an input, not a clock. Python 3.11+, `z3-solver`,
`pydantic`, `pytest`, standard library. No network, no threads, no LLM.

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

### 1.2 The five conditions

| | condition | predicate | failure means |
|---|---|---|---|
| `C1` | temporal alignment | `t − t_last_fresh ≤ τ_stale` | the snapshot is stale |
| `C2` | velocity matching | `v_sys ≥ v_env` and `v_sys ≥ v_min` | the system cannot keep up |
| `C3` | manifold preservation | `x ⊕ Δ ∈ ∂M` | the step leaves the envelope |
| `C4` | bounded simulation cost | `ε ≤ ε_max` and `Σε_window ≤ ε_window` | the probe is unaffordable |
| `C5` | probe permission | `probe_permitted` | the system may not act this cycle |

`P(x) = C1 ∧ C2 ∧ C3 ∧ C4 ∧ C5`. The gate returns **every** failed condition, not Z3's
minimal unsat core: a core names one sufficient reason for UNSAT, which is the wrong input
for a router, since "you would breach the boundary" and "you cannot afford the probe" call
for different responses. The core is computed and retained as the human-readable cause.

### 1.3 Operators

| failed set | operator | mode | axiom |
|---|---|---|---|
| `C3` | active avoidance | `ACTIVE_AVOIDANCE` | `CA3` |
| `C5` | narrative absorption | `NARRATIVE_ABSORPTION` | — |
| `C4` | causal inversion | `CAUSAL_INVERSION` | `CA2` |
| `C1` | temporal delay | `TEMPORAL_DELAY` | — |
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

| claim | status | evidence |
|---|---|---|
| `C1 ∧ … ∧ C5` decides admissibility exactly as specified | proved | `tests/test_invariants.py` |
| probe, commit and rollback are atomic; `ε` is conserved | proved | `tests/test_invariants.py` |
| routing is total and deterministic over the five failure sets | proved | `gps/unsat_router.py`, `tests/test_invariants.py` |
| `CA1`–`CA4` hold over 1,600-tick horizons | measured | `tests/test_completeness.py` |
| the gate costs 1.08 `ε` per valid commit against 7.46 and 6.53 | measured | `benchmarks/run_comparison.py` |
| `C3 ∧ C4 ∧ C5` is 1.2% cheaper than the full conjunction; `C1`/`C2`/`C5` are load-bearing for liveness | measured | `benchmarks/run_ablation.py`, `run_stuck_false.py` |
| an observed row is checked deductively; `UNDETERMINED` when the row does not decide | measured | `tests/test_observation.py` |
| `C1` agrees with GNU make on staleness, including the cycle divergence | measured | companion repository |
| `C3` agrees with the kernel's permission check on all five modes | measured | companion repository |
| `C4` refuses an unaffordable probe; cost is not a function of input size | measured | companion repository |
| all 133 errno constants map onto the five conditions with zero residue | measured | companion repository |
| the naive capacity identity is refuted by exactly the filesystem reservation | measured | companion repository |
| cognition and flash loans are instances of one object | modeled | §3–§6 of the paper |

---

## 3. Scope

Stated as claims about what the code does and does not establish.

- **Not universal problem solving.** The framework decides whether one transition is
  admissible and what to do when it is not. Domain independence is shown by construction —
  one formal object, several instantiations — not by sampling independent domains.
- **The simulator is not evidence about minds.** The benchmarks show the implementation
  matches the specification. The cognitive reading rests on a correspondence argument.
- **"Less brute force" is local.** Inside the decision loop the gate replaces successor
  enumeration with five predicate evaluations. No general search-efficiency claim.
- **The baselines are internal.** Both controls were written here. There is no comparison
  against an external planner or against human subjects.
- **The gate is not the safety mechanism.** The sandbox's post-condition check keeps the
  state legal, and would do so with no gate. The conjunction is a cost-control and
  liveness mechanism in front of a safety mechanism. §6.3 and §6.5 of the paper support
  this, and it is the opposite of the claim the framework is usually read as making.

---

## 4. Reproduce

```bash
pip install -r requirements.txt     # or scripts/setup.sh, which also installs LaTeX
python -m pytest tests -q           # 203 tests, ~50 s
python examples/one_decision.py     # the worked example of §10.1
python benchmarks/run_comparison.py # three-way, 240 ticks
python benchmarks/run_ablation.py   # 32 subsets x 20 seeds
python benchmarks/run_epsilon_sweep.py
python benchmarks/run_stuck_false.py
python benchmarks/run_cross_domain.py
python benchmarks/verify_paper.py   # every figure the paper prints
```

`verify_paper.py` exits non-zero if any printed figure disagrees with the code.

---

## 5. Symbols → code

| paper | symbol | implementation |
|---|---|---|
| §2 state manifold | `Σ = {G, V, M, P}` | `models.GroundState`, `layers.TemporalLayer`, `layers.AtemporalInvariantLayer` |
| §2 ground state | `x(t) = ⟨s(t), m(t), p(t)⟩` | `GroundState.vector`, `.coupled` |
| §2 invariant | `M_i`, `∂M_i`, `∂M_i/∂t = 0` | `models.InvariantModel`, `.domain`, `ConfigDict(frozen=True)` |
| §2 envelope | `∂M_safe = ⋂ M_i` | `layers.AtemporalInvariantLayer.safe_envelope` |
| §3 telemetry | `v_env`, `v_sys` | `layers.TemporalLayer.v_env`, `.v_sys` |
| §3 gate | `P(x) → {SAT, UNSAT}` | `gate.DeductiveRoutingGate.evaluate()` |
| §4 `C1` | `t − t_last_fresh ≤ τ_stale` | `gate.CONDITION_NAMES[0]`, `GateConfig.tau_stale` |
| §4 `C2` | `v_sys ≥ v_env` and `v_sys ≥ v_min` | `gate.CONDITION_NAMES[1]`, `GateConfig.v_min` |
| §4 `C3` | `x ⊕ Δ_pred ∈ ∂M_safe` | `gate.CONDITION_NAMES[2]`, `GateSnapshot.predicted` |
| §4 `C4` | `ε ≤ ε_max` and `Σε_window ≤ ε_window` | `gate.CONDITION_NAMES[3]`, `GateConfig.eps_cap`, `.eps_window_budget` |
| §4 `C5` | `probe_permitted` | `gate.CONDITION_NAMES[4]` |
| §5 routing | `T_k` | `unsat_router.ROUTING_TABLE` |
| §5 correction | `δ_max` | `models.DELTA_MAX` → `FeedforwardRouter.delta_max` |
| §6 sandbox | `ε`, borrow → verify → repay-or-revert | `sandbox.AtomicFlashLoanEvaluator.fee` |
| §7 safeguards | four mechanisms | `engine.GatedAgent` |
| §10.2 observation | row + invariant → verdict | `observation.check`, `Outcome` |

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
  adapters/        schema instantiation: flash loan, scheduler, TCP window, tool agent
  engine.py        gated loop, two baselines, run ledger
  environment.py   seeded adversarial telemetry
  scenario.py      manifolds M1/M2, factories
  middleware.py    @gated_tool, GatedAgentWrapper
benchmarks/        comparison, ablation, epsilon sweep, forced-false, cross-domain, verify_paper
examples/          one_decision.py (paper §10.1), tool_agent_demo.py
tests/             203 tests
docs/
  Gated_Predicate_Spaces.pdf      the paper
  src/Gated_Predicate_Spaces.tex  source; rebuild with pdflatex
scripts/setup.sh
```

**Companion repository.** Evidence about systems nobody here wrote — sqlite3, git, the
kernel, GNU make, z3 — with the pre-registrations that precede each experiment, the errno
enumeration, and the real-rate harness. This package is a dependency of it. The split is
structural: this repository holds the mechanics and the tests of the mechanics; that one
holds evidence about the world, which changes on a different schedule.

---

## 8. Reference

Hussaini Muhammad Auwal, *Gated Predicate Spaces: Five Conditions for Admissible Action in
Bounded Systems*, December 2026 (v2.2). `docs/Gated_Predicate_Spaces.pdf`.
