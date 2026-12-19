# Gated Predicate Spaces

Reference implementation, benchmark suite and specification for *"Gated Predicate
Spaces: Five Conditions for Admissible Action in Bounded Systems"* (Hussaini Muhammad
Auwal, December 2026, Version 2.2).

**The mechanism.** A system holds a model it will not rewrite and a pointer it may
re-route. An update is admitted only when five conditions are jointly satisfiable
against the current state. When they are not, the failure set is routed to one of
four deterministic operators rather than discarding the evidence or retrying
blindly. Admissibility is decided by evaluating five predicates, not by enumerating
successors, and the probe is priced before it is taken — so a refusal costs nothing
and an illegal commit cannot occur.

**What is verified, and how.** Every row below is checked by code in this
repository, and the benchmark figures are re-derived from that code on every push.

| claim | status | evidence |
|---|---|---|
| `C1 ∧ … ∧ C5` decides admissibility exactly as specified | proved | Z3 encoding, `tests/test_invariants.py` |
| probe, commit and rollback are atomic; ε is conserved | proved | `tests/test_invariants.py` |
| routing is total and deterministic over the five failure sets | proved | `gps/unsat_router.py`, `tests/test_invariants.py` |
| CA1–CA4 hold over 1,600-tick horizons | measured | `tests/test_completeness.py` |
| the gate costs 1.08 ε per valid commit against 7.46 and 6.53 | measured | `benchmarks/run_comparison.py` |
| `C3` alone is not sufficient; the best proper subset (`C3∧C4∧C5`) is 1.2% cheaper than the full conjunction, while `C1`/`C2`/`C5` are load-bearing for liveness | measured | `run_ablation.py`, `run_stuck_false.py` |
| `C1` agrees with GNU make on staleness, including the cycle divergence | measured | companion repository |
| `C3` agrees with the kernel's permission check on all five modes | measured | companion repository |
| `C4` refuses an unaffordable probe; cost is not a function of input size | measured | companion repository |
| all 133 errno constants map onto the five conditions with zero residue | measured | companion repository |
| an observed row is checked deductively, with `undetermined` when it does not decide | measured | `tests/test_observation.py` |
| the naive capacity identity is refuted by exactly the filesystem reservation | measured | companion repository |
| cognition and flash loans are instances of one object | modeled | §3–§6 of the paper |

**What this does not claim.**

- *Not universal problem solving.* Nothing here solves arbitrary problems. The
  framework decides whether one specific transition is admissible, and what to do
  when it is not. Domain independence is shown by construction — one formal object
  instantiated twice — not by sampling independent domains.
- *The simulator is not evidence about minds.* The benchmarks show that the
  implementation matches the specification. The cognitive reading rests on the
  correspondence argument, which is an argument.
- *"Less brute force" is local.* Inside the decision loop the gate replaces
  successor enumeration with five predicate evaluations. No general
  search-efficiency claim is made or tested.
- *The baselines are internal.* Both controls were written for this paper; there is
  no comparison against an external planner, a search-based agent, or human
  subjects.

§10 of the paper states this in full, together with what would falsify the account.
The companion repository's `docs/EXHAUSTIVENESS.md` answers "are five conditions enough?" by classifying all 133
`errno` constants: residue zero, and `C4` turns out to be the one condition that nature
almost never supplies — 1 of 133 — which is why a bound on deliberation must be chosen.

`docs/STRUCTURE.md` states the schema reading: what the framework takes as parameters,
why exactly five conditions are exhaustive, and why the routing ladder has the order it
has.

Offline by construction: **Python 3.11+, `z3-solver`, `pydantic`, `pytest`** and
the standard library. No API keys, no network, no threads, no LLM.

Time is *modeled*, not *read*. The library never calls `time.time()` or
`datetime.now()`: a clock read is a hidden input, and a benchmark that depends on one
cannot be reproduced. Instead time enters as explicit data — the tick index, `age`,
`τ`, `v_env`, `v_sys`, `ε` — which is what `C1` and `C2` are statements about. A
harness may measure real elapsed time at the edge and pass it in; the model cannot
tell the difference. See the companion repository's `benchmarks/real_rate.py` for a rate measured against a real
OS pipe with a real clock, kept outside the library.

```bash
pip install -r requirements.txt
python -m pytest tests -q              # full suite, ~50 s
python benchmarks/run_comparison.py    # three-way, 240 ticks
python benchmarks/run_ablation.py      # 32 subsets x 20 seeds, ~6 min
python benchmarks/run_epsilon_sweep.py # eps_max calibration, ~1 min
python benchmarks/run_stuck_false.py   # forced-false sensitivity, ~80 s
python benchmarks/verify_paper.py      # every figure the paper prints, ~9 min
python benchmarks/run_cross_domain.py  # same gate across three unrelated domains
python examples/tool_agent_demo.py     # LLM tool-call gating, no API key
```

---

## 0. Quick start

```bash
pip install -e .                  # or scripts/setup.sh, which also installs the LaTeX toolchain
python examples/one_decision.py   # the worked example the paper walks through
python -m pytest tests -q
```

The smallest complete use — one proposal, one verdict, one operator:

```python
from gps.adapters import FlashLoanAdapter
from gps.adapters.base import Proposal, SchemaGate
from gps.unsat_router import FeedforwardRouter

adapter = FlashLoanAdapter(seed=7)
gate = SchemaGate(adapter)
ev = adapter.observe(0)

result = gate.evaluate(ev, Proposal(
    post={"capital": -3.0, "fee_due": 100.9, "blocks_left": 0},
    price=1.0,
    atomic=True,
))

print(result.sat, result.failed)                        # False ('C3',)
print(FeedforwardRouter.select(result.failed).value)    # ActiveAvoidance
```

The gate returns the conditions that failed, not a bare verdict, so the router can map the
failure set to an operator deterministically. Nothing is discarded and nothing is retried
blindly. Section 10 of the paper runs this exact example and prints its output.

## 1. Architecture

```
                    telemetry s(t) = (v_env, fresh)
                                  │
                                  ▼
      ┌──────────────────────────────────────────────────────────┐
      │  TemporalLayer  (G × V)                                  │
      │  x(t) ← s(t)   ·   age = t − t_last_fresh                │
      │  v_sys: routing capacity, high-water mark ≥ v_min   [CA4]│
      └──────────────────────────┬───────────────────────────────┘
                                 │  snapshot ⟨x(t), v_env, v_sys, ε, age⟩
                                 ▼
      ┌──────────────────────────────────────────────────────────┐
      │  DeductiveRoutingGate   (Z3)                             │
      │  P(x) = C1 ∧ C2 ∧ C3 ∧ C4 ∧ C5                           │
      │  unsat core → failure set → operator selection           │
      └──────┬───────────────────────────────────────┬───────────┘
             │ SAT                                   │ UNSAT
             ▼                                       ▼
   ┌────────────────────────────┐      ┌───────────────────────────────────┐
   │  AtomicSandbox             │      │  FeedforwardRouter  (T_k)         │
   │   shadow x′ = x + Δ        │      │   C3 → ActiveAvoidance      [CA3] │
   │   post-conditions on x′    │      │   C5 → NarrativeAbsorption        │
   │   commit | rollback        │      │   C4 → CausalInversion      [CA2] │
   │   ε charged atomically     │      │   C1 → TemporalDelay              │
   └─────────────┬──────────────┘      │   C2 → TemporalDelay              │
                 │                     └──────────────┬────────────────────┘
                 ▼                                    ▼
          commit to x(t)                    steering / deferral / absorption
                 │                                    │
                 └──────────────► next cycle ◄────────┘

   AtemporalInvariantLayer (M):  dM_i/dt = 0 — no path above can write it.
```

The gate decides **before** the effect; the sandbox verifies **after** the
simulation but **before** the commit. Neither alone is sufficient: the gate
cannot see the post-state, and the sandbox cannot explain a refusal in terms the
caller can act on.

---

## 2. Specification → code

| Whitepaper | Symbol | Implementation |
|---|---|---|
| §2 State manifold | `Σ = {G, V, M, P}` | `models.GroundState`, `layers.TemporalLayer`, `layers.AtemporalInvariantLayer` |
| §2 Ground state | `x(t) = ⟨s(t), m(t), p(t)⟩` | `GroundState.vector` + `coupled` + `tick` |
| §2 Invariant manifold | `M = ⋂ M_i` | `AtemporalInvariantLayer.models`, `safe_envelope()`, `contains()` |
| §3 Temporal layer | `v_sys`, `v_env` | `TemporalLayer.v_sys`, `.v_env`, `.sample_age()` |
| §3 Gate | `P(x) → {SAT, UNSAT}` | `DeductiveRoutingGate.evaluate()` |
| §4 C1 | `age(x) ≤ τ_stale` | `gate.CONDITION_NAMES[0]` |
| §4 C2 | `v_sys ≥ v_env` | `gate.CONDITION_NAMES[1]` (+ CA4 floor) |
| §4 C3 | `x ⊕ Δ ∈ ∂M` | `gate.CONDITION_NAMES[2]`, re-verified by the sandbox |
| §4 C4 | `ε ≤ ε_max` | `gate.CONDITION_NAMES[3]` (+ CA1 rolling window) |
| §4 C5 | `probe_permitted` | `gate.CONDITION_NAMES[4]` |
| §5 UNSAT routing | `T_k`, `k ∈ {1..4}` | `unsat_router.ROUTING_TABLE` |
| §5 T1 Temporal Delay | buffer + watchdog | `RoutingMode.TEMPORAL_DELAY` |
| §5 T2 Causal Inversion | `−u(t)` | `RoutingMode.CAUSAL_INVERSION` (CA2-capped) |
| §5 T3 Narrative Absorption | symbolic compression | `RoutingMode.NARRATIVE_ABSORPTION` |
| §5 T4 Active Avoidance | throttle + reroute | `RoutingMode.ACTIVE_AVOIDANCE` (CA3-projected) |
| §6 Epsilon sandbox | atomic probe/commit/rollback | `sandbox.AtomicFlashLoanEvaluator` |
| §6 Flash-loan isomorphism | borrow → verify → repay-or-revert | `ProbeOutcome`, `SandboxLedger` |
| §7 Anti-inversion safeguards | 4 mechanisms | `engine.GatedAgent` (see §6 below) |

The gate is evaluated twice in different forms: once as a **pre-condition** on
`x(t)` (Z3, over the snapshot), once as a **post-condition** on `x(t) ⊕ Δ` (the
sandbox's shadow copy). The second is what makes the rollback atomic; the first
is what makes the refusal cheap.

---

## 3. The five conditions

| | Condition | Formal | Failure means |
|---|---|---|---|
| C1 | Temporal Alignment | `t − t_last_fresh ≤ τ_stale` | the snapshot is stale |
| C2 | Velocity Matching | `v_sys ≥ v_env` and `v_sys ≥ v_min` | the system cannot keep up (Ashby) |
| C3 | Manifold Preservation | `x ⊕ Δ ∈ ∂M` | the step would leave the envelope |
| C4 | Bounded Simulation Cost | `ε ≤ ε_max`, `Σε_window ≤ ε_window` | the probe is unaffordable |
| C5 | Probe Permission | `probe_permitted` | the system may not act this cycle |

The gate reports **every** failed condition, not Z3's minimal core. A minimal
core names one sufficient reason for UNSAT, which is the wrong input for a
router: if C3 and C4 both fail, "you would breach the boundary" and "you cannot
afford the probe" call for different responses. The core is still computed and
kept for the human-readable "why".

---

## 4. Completeness & long-horizon invariants

Four stability invariants were extracted from the 1,600-tick stress runs. Each
closes a failure mode that only appears when the loop runs long enough for a
transient to become a fixed point. They are first-class: declared in
`models.COMPLETENESS_AXIOMS`, enforced at the point of use, and covered by
`tests/test_completeness.py`.

### CA1 — Rolling replenishment budget (C4)

```
Σ ε over the last W ticks  +  ε_next  ≤  ε_window        (W = 40, ε_window = 48)
ε_next ≤ ε_max = 12                                      (per probe)
```

A lifetime budget makes long-horizon failure a matter of *when*, not *if*: run
the loop for 1,600 ticks with a 400-ε cap and `C4` is permanently false from
about tick 500, which reads as a deadlock but is bankruptcy. The budget is
therefore a **rolling window** (`sandbox.rolling_burn(tick, W)`): spend ages out,
capacity replenishes, and the constraint stays binding on any single burst.

*Enforced in* `GateConfig.eps_window` / `.eps_window_budget`, `GateSnapshot.rolling_burn`,
`AtomicFlashLoanEvaluator.rolling_burn`.
*Optional* `eps_lifetime_budget` exists for callers who genuinely want a hard cap;
it is `None` by default.

### CA2 — Gain-capped causal inversion (T2)

```
‖ −u(t) ‖  ≤  δ_max = 40
```

`T2` reverses control polarity. Against a persistent lure that is a positive
feedback loop: the error grows, the counter-step grows with it, and the state is
walked into a boundary corner where every subsequent step clamps to a no-op.
The displacement cap bounds one move; the engine's adaptive commitment gain
(halved on each `C4` failure, restored on commit) bounds the sequence.

*Enforced in* `unsat_router.FeedforwardRouter._cap`, `RoutingDecision.displacement_norm`,
`DELTA_MAX`.

### CA3 — Global safe-envelope intersection (T4)

```
∂M_safe  =  ⋂_i ∂M_i        (all domains, minus all protected boxes)
```

`T4` steers laterally. Projecting onto the *active* manifold lets avoidance
drift into a protected floor that the active manifold permits — the classic
"escaped the fire into the basement". Every steering operator therefore projects
onto the intersection, protected boxes included, and pushes *just past* the
protected edge rather than onto it (a closed bound would otherwise re-admit the
point).

*Enforced in* `AtemporalInvariantLayer.clamp`, `.safe_envelope()`, `.protected_boxes()`,
`RoutingDecision.axiom`.

### CA4 — Minimum routing floor (C2)

```
v_sys  ≥  v_min = 1.0  >  0
```

If `v_sys` were a decaying average, deferral would be self-reinforcing: stall →
capacity drops → `C2` fails harder → stall longer. `v_sys` is a monotone
high-water mark of per-cycle routing work (capacity is a property of the engine,
not of whether it chose to act), and `C2` additionally requires
`v_sys ≥ v_min`, so a collapsed capacity cannot be laundered through a
momentarily still environment.

*Enforced in* `TemporalLayer.v_sys`, `TemporalLayer.end_cycle`, `GateConfig.v_sys_floor`,
`V_SYS_MIN`.

---

## 5. LLM tool-call middleware

`gps/middleware.py` puts the same gate between a model's tool call and its side
effect. It is transport-agnostic: normalize once, then render as an OpenAI
`tool` message or an Anthropic `tool_result` block.

```python
from gps.middleware import GatedAgentWrapper, gated_tool

@gated_tool("execute_trade", effect=lambda a: (-a["notional"], -0.1 * a["notional"], 0.0))
def execute_trade(notional: float) -> str:
    ...

wrapper = GatedAgentWrapper([execute_trade], invariants=..., temporal=...,
                            gate=..., sandbox=...)
wrapper.tools_schema()                     # OpenAI `tools` array
messages = wrapper.run(llm, messages)      # gate every call in the loop
```

A refused call returns structured feedback rather than an exception:

```json
{"status": "UNSAT", "executed": false,
 "steering": {"mode": "CausalInversion", "axiom": "CA2",
              "directive": "REDUCE COMMITMENT (C4): ...",
              "suggested_max_step": 40.0}}
```

Design rules, learned the hard way:

- **A tool that did not run must not move the ledger.** Only `ActiveAvoidance`
  repositions the state (that is its job); the other three answer in feedback.
- **A tool's effect is exact**, so the post-condition can be previewed for free
  before the gate. A ruinous step is reported as `C3`, not as "too expensive".
- **`C5` is a prior gate.** If probe permission is withheld, no operator that
  acts is available either, so the divergence is absorbed.
- **Feedback must be actionable**: `suggested_max_step` is the largest step that
  would have been legal, measured from the pre-steering state.

`python examples/tool_agent_demo.py` runs a mock function-calling model (no API
key) whose plan includes an irreversible `liquidate_all()`. All four operators
appear; the irreversible call never executes.

---

## 6. Benchmark

Three agents, identical telemetry, identical initial state `(520, 52, 30)`, all
granted a perfect `M1` oracle. Each column adds exactly one capability, so the
difference between two columns is attributable to the mechanism that separates
them:

| agent | knows `M1` | clamps to `M1` | fixed step budget | `M2` intersection | five-condition gate | `T_k` routing |
|---|:--:|:--:|:--:|:--:|:--:|:--:|
| Naive (blocking) | ✓ | — | — | — | — | — |
| Clamped-budget | ✓ | ✓ | ✓ | — | — | — |
| GPS gated | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

The clamped-budget agent is the control that matters. The naive baseline is easy
to beat — it blocks and then ruins. The clamped agent never leaves `M1` and never
overruns its budget; it fails only where the theory says it should, at the `M2`
protected floor it cannot see.

Ruin is priced at **50 ε per ruined cycle**. Without that charge, "zero
violations at a small throughput cost" compares two quantities that are not
commensurable.

`C3` is a **pre-condition on the transition**: the gate evaluates
`x(t) + Δ_pred ∈ ∂M_safe`, not `x(t)`. An illegal post-state is therefore refused
before the probe fee is spent, instead of being broadcast and reverted (§6.6).

### 6.1 Single run — 240 ticks, seed 7

```
$ python benchmarks/run_comparison.py

  ticks=240  seed=7  ε_max/probe=12.0  ε_window=40 ticks/48 ε (rolling)
  idle_cost=0.5  watchdog_limit=8  ruin_penalty=50

  ======================================================================================================================
  METRIC                                  Naive Baseline (blocking) Clamped-Budget Baseline   GPS Gated Agent
  ======================================================================================================================
  1. Invariant violations (cycles)        17                        17                        0
     Ruin events (entry into ruin)        4                         4                         0
  2. Deadlock / infinite-loop cycles      15                        0                         0
     Stalled cycles (total)               29                        0                         31
     Longest stall run                    23                        0                         3
  3. Probe burn (epsilon)                 291.38                    357.43                    141.70
     Idle cost of waiting                 14.50                     0.00                      15.50
     Total burn                           305.88                    357.43                    157.20
     Ruin cost (50 ε/violation)           850.00                    850.00                    0.00
     RUIN-ADJUSTED COST                   1155.88                   1207.43                   157.20
  4. Valid task completions               155                       185                       146
     SAT commits (total)                  172                       202                       146
     of which productive                  153                       151                       119
     of which ruinous (invalid)           17                        17                        0
     Atomic reverts (rollbacks)           0                         0                         0
     ε per valid commit                   1.97                      1.93                      1.08
     NET COST per valid commit            7.46                      6.53                      1.08
     Gate verdicts SAT / UNSAT            211 / 29                  240 / 0                   184 / 56
     Final state                          valid                     valid                     valid
     Survived (no ruin cycle)             no                        no                        yes
  ======================================================================================================================

  UNSAT feedforward operators exercised (GPS):
    TemporalDelay=22   CausalInversion=4   NarrativeAbsorption=9   ActiveAvoidance=21
```

### 6.2 Robustness — 20 seeds × 5 horizons

Mean per horizon over 20 seeds. The gated agent records **zero violations and
zero deadlock cycles in all 300 runs**; both baselines ruin in every horizon.

| ticks | agent | viol | deadlock | valid | ε burn | ruin-adjusted | net ε/commit | max stall |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 60 | naive | 15.70 | 0.00 | 28.4 | 140.0 | 925.0 | 32.58 | 3 |
| 60 | clamped | 15.75 | 0.00 | 35.9 | 205.7 | 993.2 | 27.67 | 0 |
| 60 | **gps** | **0.00** | **0.00** | 28.1 | 56.3 | **56.3** | **2.03** | 7 |
| 240 | naive | 17.00 | 14.70 | 149.6 | 280.1 | 1130.1 | 7.56 | 23 |
| 240 | clamped | 17.00 | 0.00 | 180.2 | 354.6 | 1204.6 | 6.69 | 0 |
| 240 | **gps** | **0.00** | **0.00** | 145.8 | 157.6 | **157.6** | **1.08** | 5 |
| 400 | naive | 12.95 | 11.30 | 267.1 | 378.9 | 1026.4 | 3.84 | 23 |
| 400 | clamped | 12.95 | 0.00 | 296.2 | 436.2 | 1083.7 | 3.66 | 0 |
| 400 | **gps** | **0.00** | **0.00** | 261.4 | 253.5 | **253.5** | **0.97** | 5 |
| 800 | naive | 13.85 | 14.00 | 559.4 | 606.4 | 1298.9 | 2.32 | 22 |
| 800 | clamped | 13.85 | 0.00 | 587.7 | 658.0 | 1350.5 | 2.30 | 0 |
| 800 | **gps** | **0.00** | **0.00** | 527.9 | 461.1 | **461.1** | **0.87** | 5 |
| 1600 | naive | 14.95 | 12.20 | 1154.0 | 1051.6 | 1799.1 | 1.56 | 23 |
| 1600 | clamped | 14.95 | 0.00 | 1182.7 | 1096.2 | 1843.7 | 1.56 | 0 |
| 1600 | **gps** | **0.00** | **0.00** | 1090.5 | 920.7 | **920.7** | **0.84** | 5 |

### 6.3 Condition ablation — all 2^5 = 32 subsets

```
$ python benchmarks/run_ablation.py          # 32 subsets × 20 seeds × 240 ticks
```

A disabled condition is treated as *satisfied*, not as permanently false. The
sandbox, router and manifolds are held fixed, so only the gate changes.

| gate | ruin | deadlock | valid | ε | ruin-adj | net ε/commit | reverts |
|---|---:|---:|---:|---:|---:|---:|---:|
| none (no gate) | 0.00 | 0.00 | 172.0 | 236.1 | 236.1 | 1.37 | 21.3 |
| C1 alone | 0.00 | 0.00 | 169.3 | 236.3 | 236.3 | 1.40 | 21.3 |
| C2 alone | 0.00 | 0.00 | 156.5 | 240.1 | 240.1 | 1.53 | 19.7 |
| **C3 alone** | 0.00 | 0.00 | 172.0 | **198.1** | **198.1** | **1.15** | **0.0** |
| C4 alone | 0.00 | 0.00 | 149.6 | 209.0 | 209.0 | 1.48 | 18.9 |
| C5 alone | 0.00 | 0.00 | 171.7 | 236.1 | 236.1 | 1.38 | 21.2 |
| C4+C5 | 0.00 | 0.00 | 158.8 | 186.7 | 186.7 | 1.18 | 20.2 |
| all−C3 | 0.00 | 0.00 | 140.0 | 184.8 | 184.8 | 1.32 | 18.0 |
| **C3+C4+C5** (best) | 0.00 | 0.00 | 165.9 | **155.8** | **155.8** | **0.94** | **0.0** |
| **all C1..C5** | 0.00 | 0.00 | 145.8 | 157.6 | 157.6 | 1.08 | 0.0 |

Five findings:

1. **No subset ruins, ever.** Ruin is 0.00 for all 32 subsets, including *no gate
   at all*. Integrity is delivered by the sandbox's post-condition check. The gate
   is a cost and liveness mechanism.
2. **`C3` is the cheapest single condition.** On its own it saves 38 ε against no
   gate (198.1 vs 236.1, 16%) and beats `C4` (209.0), because it refuses
   transitions that would otherwise be broadcast and reverted. Reverts are a clean
   binary signature: **0.0 for every subset containing `C3`, 17.7–21.3 for every
   subset without it.**
3. **Dropping `C3` is the most expensive omission.** `all−C3` costs 184.8 ε
   against 157.6 for the full gate: +27.2 ε (+17.3%).
4. **The conjunction is now close to minimal.** All five rank 4th of 32, within
   1.2% of the best subset (`C3+C4+C5`). The load-bearing three are `C3` (refuse
   before paying), `C4` (do not pay what you cannot afford) and `C5` (permission
   to probe at all).
5. **`C1` and `C2` still add little.** `C2` alone is *worse* than no gate (240.1
   vs 236.1), because a `C2` failure routes to `TemporalDelay`, which burns idle
   cost without buying anything back. This is the open question left for the
   next revision.

### 6.4 ε_max calibration sweep

The behavioural hypothesis — that defence mechanisms are what a miscalibrated
`ε` estimator looks like from outside — is testable here: lower `ε_max` in both
the gate's `C4` and the sandbox's refusal ceiling, and watch where the cycles go.

```
$ python benchmarks/run_epsilon_sweep.py     # 6 levels × 20 seeds × 240 ticks
```

| ε_max | SAT commits | ruin | reverts | ε burn | net ε/commit | T1 Delay | T2 Inversion | T3 Absorb | T4 Avoid |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 20.0 | 148.3 | 0 | 0.0 | 201.9 | 1.36 | 19.9 | 9.1 | 8.7 | 18.8 |
| 12.0 | 145.8 | 0 | 0.0 | 157.6 | 1.08 | 21.4 | 4.2 | 8.9 | 21.3 |
| 8.0 | 145.8 | 0 | 0.0 | 157.2 | 1.08 | 21.4 | 4.2 | 8.9 | 21.3 |
| 5.0 | 144.7 | 0 | 0.0 | 152.7 | 1.06 | 21.4 | 5.0 | 9.6 | 20.6 |
| 3.0 | 144.1 | 0 | 0.0 | 151.1 | 1.05 | 20.3 | 6.1 | 10.2 | 20.2 |
| 1.5 | 101.5 | 0 | 0.0 | 129.1 | 1.33 | 11.8 | **71.2** | 34.1 | 2.1 |

The predicted signature is present, but it is a **cliff, not a gradient**. Between
`ε_max = 3.0` and `1.5` the agent stops being able to afford its own pursuit step:
`CausalInversion` rises 6.1 → 71.2 cycles per run, `ActiveAvoidance` collapses to
2.1, and SAT commits fall 144 → 102. The system does not gradually become more
cautious; it flips into inversion and stays there. Between 12.0 and 3.0 the
routing mix is flat — that range is where the calibration is *sane*, and changing
the budget inside it costs throughput, not behaviour.

Ruin stays 0 at every level: tightening the budget costs throughput, not safety.

### 6.5 Adversarial false-negative search

```
$ python -m pytest tests/test_adversarial.py -q
```

500 overlapping adversarial schedules — spikes, traps, overloads, dropouts and
multi-step drift, free to collide in ways the benchmark schedule never allows —
against the gated loop:

| metric | before the `C3` pre-filter | after |
|---|---:|---:|
| schedules searched | 500 | 500 |
| commits attempted | 5,190 | 5,422 |
| **unsafe commits (`P = SAT` ∧ committed ∧ `x' ∉ ∂M_safe`)** | **0** | **0** |
| gate-admitted proposals the sandbox had to revert | 539 (10.4%) | **0** |
| ruined cycles | 0 | 0 |

Before the fix, one commit in ten that the gate called SAT was ruinous and the
sandbox caught it — the gate was a pre-filter in name only. Now the two agree by
construction: `C3` evaluates the same predicate the sandbox does, on the same
state, so nothing reaches the sandbox that would be reverted.

### 6.6 Reading the result

**What the gate buys.** At every horizon the gated agent lands 8%–30% fewer valid
commits than the clamped baseline and finishes with 47%–94% lower ruin-adjusted
cost. At 1600 ticks: 1090.5 valid commits and 920.7 ε, against 1182.7 commits and
1843.7 ε. The throughput it gives up is smaller than the ruin it avoids, and the
ruin-adjusted column is the one that says so.

**What the `C3` pre-filter buys, measured.** Across 20 seeds at 240 ticks:

| | `C3` on the transition | `C3` removed |
|---|---:|---:|
| probe burn | 142.4 ε | 167.3 ε |
| reverts | 0.0 | 17.9 |
| valid commits | 145.8 | 140.0 |

**24.9 ε per run (14.9%), range 13.1–36.5**, plus 4% more valid commits — the
steer happens instead of a probe that is thrown away. This is the one place where
the gate does work the sandbox cannot do for it: it declines to pay for a
transition it already knows will fail.

**What the gate still does not buy.** Integrity. The ablation (§6.3) and the
adversarial search (§6.5) both point at the same conclusion: the post-condition
check in the sandbox is what keeps the state legal, and it would do so with no
gate at all. Any claim that the five-condition conjunction is a *safety*
mechanism is not supported by this implementation. It is a cost-control and
liveness mechanism that sits in front of a safety mechanism.

**The `ε` cliff is the interesting behavioural result.** The paper's psychology
story is that a system which prices every move as existential stops probing and
starts inverting. That is exactly what §6.4 shows, and it shows it as a
discontinuity: a system does not drift into paralysis, it drops off a ledge when
its own step stops being affordable.

**What this still does not show.** Nothing here is evidence about human cognition
or markets. The environment is synthetic by necessity. What the suite establishes
is narrower and checkable: the mechanism is implementable, total, deterministic,
cheaper than the ruin it prevents *when ruin is priced*, and the gate is not the
part that provides safety.

---

### 6.7 Forced-False Sensitivity

§6.3 asks what the gate loses *without* a term: a disabled condition is treated as
satisfied. That is the right question for attribution, but it cannot test the
paper's "necessary condition" claim, which is about a term that can never hold.
This sweep pins each condition permanently false, keeping it in the conjunction at
⊥ so the gate can never return SAT and the router runs every tick.

```
$ python benchmarks/run_stuck_false.py      # 6 configs × 20 seeds × 240 ticks
```

| condition | ruin | deadlock | valid | ε burn | ruin-adj | stall | dominant route |
|---|---:|---:|---:|---:|---:|---:|---|
| none (control) | 0.00 | 0.00 | 145.8 | 142.4 | 157.6 | 30.4 | TemporalDelay |
| C1 pinned ⊥ | 0.00 | 211.9 | 0.0 | 0.0 | 116.6 | 233.2 | TemporalDelay |
| C2 pinned ⊥ | 0.00 | 211.9 | 0.0 | 0.0 | 116.6 | 233.2 | TemporalDelay |
| C3 pinned ⊥ | 0.00 | 0.00 | 0.0 | 0.0 | 0.0 | 0.0 | ActiveAvoidance |
| C4 pinned ⊥ | 0.00 | 0.00 | 0.0 | 0.0 | 59.3 | 118.6 | CausalInversion |
| C5 pinned ⊥ | 0.00 | 232.0 | 0.0 | 0.0 | 120.0 | 240.0 | NarrativeAbsorption |

Three results, and together they are the division of labour the theory is actually
making:

1. **Ruin is 0.00 in every row.** Even with a condition permanently false the state
   never leaves `∂M_safe`. The atomic post-condition sandbox is the integrity
   mechanism, and no gate configuration removes it. §6.3 says the same from the
   other direction: ruin is 0.00 with no gate at all.
2. **`C3` buys the fee back, not the safety.** §6.3 measures its 24.9 ε saving
   against a gate without it; here, pinning `C3` false produces 0 valid commits and
   0 ε. A pre-filter that refuses every transition is free and useless — which is
   exactly what a pure pre-filter *should* look like when it is broken.
3. **`C1`–`C5` are liveness.** Pin `C1`, `C2` or `C5` false and the loop stops
   committing altogether: 212–232 deadlock cycles per run. Pin `C4` false and it
   stalls at idle cost, 59.3 ε, with no probe ever affordable. The conjunction is
   what keeps the system *moving*; the sandbox is what keeps it *legal*.

The dominant route is read from the ledger, not assumed, so a change to the routing
table shows up in this column. `C1` and `C2` produce identical rows because both
failures map to `TemporalDelay`: same operator, same telemetry, same trajectory.
`C5` maps to `NarrativeAbsorption` and `C4` to `CausalInversion`, and their stall
profiles differ accordingly — 232.0 versus 211.9 deadlock cycles for the pinned
`C5` and `C1` rows.

---

## 7. Cross-domain adapters

The framework is a schema, not a description of one system. `gps/adapters/` makes
that executable: three unrelated state spaces driven by **the same gate, the same
ladder and the same loop**, with no adapter overriding either.

An adapter supplies sorts, one invariant predicate (`C3`), a price, an atomicity
flag and four runtime hooks. It does **not** supply `C1`, `C2`, `C4`, `C5`, the
routing ladder, or the loop — those are structural and shared:

| condition | form | supplied by |
|---|---|---|
| `C1` | `coupled ∧ age ≤ τ` | the schema |
| `C2` | `v_sys ≥ v_env ∧ v_sys ≥ v_floor` | the schema |
| `C3` | `M(x′)` | **the adapter** |
| `C4` | `ε ≤ ε_max ∧ ε > 0` | the schema (adapter prices the probe) |
| `C5` | `atomic` | the schema (adapter reports atomicity) |

```bash
python benchmarks/run_cross_domain.py    # 120 ticks, seed 7
```

```
domain           commits refusals  eps/commit violations   TemporalD  CausalInv  Narrative  ActiveAvo
flash_loan            45       75        0.87          0          18          1         12         44
scheduler             35       85        1.34          0          70          1         14          0
tcp_congestion       105       15        1.00          0          15          0          0          0
tool_agent            37       83      238.65          0          48          1          7         27
------------------------------------------------------------------------------------------------
invariant violations across all domains: 0
operators exercised: 4/4
adapters override the gate or the loop: 0
```

The four state spaces share no structure: `Real` capital + `Int` block window, three
`Int`s (queue, slack, capacity), a TCP window, and `Int` tokens + `Int` retries +
`Bool` conformance. What transfers is the decision procedure, not the data.

`tcp_congestion` is the only domain with a real rate, and it produced the one
asymmetry in the framework: **`C2` has no proposal-level repair.** Every other
condition can be fixed by changing the proposal; `C2` compares the system's rate
against the world's, and no proposal changes the system's rate. So a sustained `C2`
failure is a frame-level problem — the gate halts, correctly, and the repair is
capacity, not cleverness. Measured in the companion repository's `docs/prereg/tcp.md`.

One honest caveat: these adapters were written by the same hand as the schema, so
they show that the interface is *sufficient* — that three different domains can be
expressed through it — not that the domains are independent evidence. A genuinely
independent test is a system someone else built, where you check whether its
failure modes land in the five.

---

## 8. Anti-inversion safeguards

§7 of the paper names four mechanisms that keep the loop from inverting into
"infinite retry". All four are in `engine.GatedAgent`:

| Safeguard | Implementation |
|---|---|
| 1. Deadline / watchdog | `_no_commit_run ≥ Σ deferral budgets` forces a bounded probe |
| 2. Capped commitment gain | `shrink_to_affordable` + adaptive `_gain_scale` (halved on `C4`) |
| 3. Bounded certainty lock | `certainty_lock_after` deferrals → one forced probe, then release |
| 4. Audit trail | `RunLedger` / `CycleRecord` per cycle: verdict, mode, ε, state |

The watchdog counts cycles **without a commit**, not cycles without movement: a
system that keeps nudging itself sideways without ever committing has not made
progress, and counting movement would hide exactly that failure.

---

## 9. Tests

```
$ python -m pytest tests -q
133 passed in 40.55s
```

| File | Covers |
|---|---|
| `tests/test_invariants.py` | `dM/dt = 0`, C1–C5 in isolation, unsat cores, forced-false pinning, atomic rollback, ε conservation, operator selection, end-to-end run |
| `tests/test_completeness.py` | CA1–CA4: rolling replenishment, displacement cap, envelope intersection, routing floor, 1,600-tick sustainability |
| `tests/test_middleware.py` | decorator contract, SAT execution, all four UNSAT modes, wire formats, agent loop |
| `tests/test_adversarial.py` | 500-schedule false-negative search, golden pin on the 240-tick figures, ruin pricing arithmetic, clamped-baseline bound, `C3` pre-filter saving |

The suite includes fuzz tests: no `T_k` operator can emit a state outside
`∂M_safe`, for any start state and any delta. `test_golden_240_tick_seed7` pins
every published number in §6.1 exactly, so an edit to the environment, gate or
router cannot silently change a figure in this README.

---

## 10. Assumptions and limits

* **A1 — steering projection.** Every `T_k` projects its output into `∂M_safe`
  and caps displacement. Without this, `−u(t)` is a positive feedback loop.
  This is an implementation choice, not a paper theorem.
* **A2 — full failure set.** The router consumes all failed conditions, not the
  minimal core. The core is a *proof* artifact; the router needs the *diagnosis*.
* **A3 — idle cost.** Waiting costs 0.5 ε/cycle. A modelling choice, not a
  measurement; without it, unbounded waiting looks free.
* **A4 — deterministic routing ladder** `C3 > C5 > C4 > C1 > C2`. The paper
  fixes the vocabulary, not the policy. `C3` outranks everything because a
  boundary breach is non-negotiable; `C5` outranks `C4` because "you may not
  probe" makes a probe-shaped response unavailable.
* **A5 — disjoint disturbances.** Episodes are laid out without overlap so each
  metric is attributable; short horizons drop episodes that no longer fit.
* **A6 — the baselines are charitable.** Both get a perfect `M1` oracle; the
  clamped one also gets the fixed budget and the envelope clamp. A weaker
  baseline would make the comparison flattering and useless.
* **A7 — ruin is priced at 50 ε/cycle.** A modelling choice, not a measurement.
  It is what makes safety and throughput commensurable (§6.6); a different price
  changes the ratios, not the ordering.
* **A8 — `C3` is a pre-condition on the transition.** It evaluates
  `x(t) + Δ_pred ∈ ∂M_safe`, not `x(t)`. Evaluating the current state would be
  vacuous — the sandbox keeps it legal — and an earlier build did exactly that:
  `C3` never fired in 202 evaluations. Moving it onto the predicted post-state
  makes it the cheapest single condition (§6.3) and saves **24.9 ε per 240-tick
  run (14.9%)** by refusing transitions before the probe fee is spent (§6.6).
  Integrity still comes from the sandbox; `C3` buys the fee back.

---

## 11. Determinism

Seeded `random.Random` only. No ambient clock, no `time.time()`, no network, no
threads, no LLM, no floating-point reduction over unordered sets. Two runs of
`benchmarks/run_comparison.py` with the same `--seed` and `--ticks` produce
byte-identical ledgers.

```
$ python benchmarks/run_comparison.py --ticks 800 --seed 11 --json
```

---

## 12. Checking an observation

The gate decides an act. The same machinery checks a measurement: pin the observed facts,
negate the invariant, and ask the solver whether both can hold. That is satisfiability,
not inference — the invariant is supplied by hand.

```python
from gps.observation import Observation, check

schema = {"total": "Int", "used": "Int", "free": "Int", "reserved": "Int"}
invariants = {
    "naive":     lambda v: v["used"] + v["free"] == v["total"],
    "corrected": lambda v: v["used"] + v["free"] + v["reserved"] == v["total"],
}

row = Observation(at=0, values={"total": 100, "used": 60, "free": 40, "reserved": None})
verdict = check([row], invariants, schema)[0]

verdict.outcome               # Outcome.UNDETERMINED
verdict.detail["naive"]       # Outcome.HOLDS
verdict.detail["corrected"]   # Outcome.UNDETERMINED
verdict.violating             # {'total': 100, 'used': 60, 'free': 40, 'reserved': 1}
```

Three outcomes, because an incomplete observation often decides nothing:

| outcome | meaning |
|---|---|
| `HOLDS` | no completion of the row violates the invariant |
| `VIOLATED` | no completion satisfies it |
| `UNDETERMINED` | some completion does each; the observation does not decide |

Set a field to `None` to mark it unobserved. The solver fills it rather than assuming it,
and reports the completion it used in `violating` / `satisfying`.

The companion repository's `examples/observe_capacity.py` runs this against the real filesystem. The naive identity
`used + free == total` is refuted by exactly the root reservation (16 MiB of 24 GiB on the
development machine); the corrected identity holds exactly. Drop the reservation from the
observation and the correction becomes undetermined — the gap is visible, its cause is not.

## 13. Layout

```
LICENSE            MIT
gps/
  models.py        state, bounds, manifolds, verdicts, completeness axioms
  layers.py        TemporalLayer (G×V), AtemporalInvariantLayer (M)
  gate.py          Z3 five-condition gate, unsat cores
  sandbox.py       atomic probe / commit / rollback, ε ledger
  unsat_router.py  T1–T4 operators, selection ladder
  adapters/        the schema instantiated: flash loan, scheduler, tool agent, TCP window
  observation.py   checking an observed row against an invariant, deductively
  engine.py        gated loop, two baselines, run ledger, ruin pricing
  environment.py   seeded adversarial telemetry
  scenario.py      manifolds M1/M2, factories
  middleware.py    @gated_tool, GatedAgentWrapper (OpenAI / Anthropic / local)
benchmarks/
  run_comparison.py      naive vs clamped vs gated, priced ruin
  run_ablation.py        all 2^5 condition subsets
  run_epsilon_sweep.py   eps_max calibration sweep
  run_stuck_false.py     one condition pinned permanently false
  verify_paper.py        asserts the paper's Table 4 figures against the code
  run_cross_domain.py    one gate, one ladder, four unrelated state spaces
examples/
  one_decision.py        the worked example in Section 10.1 of the paper
  tool_agent_demo.py
tests/
  test_invariants.py     C1-C5, atomicity, epsilon conservation
  test_completeness.py   CA1-CA4 over 1,600 ticks
  test_middleware.py     @gated_tool contract and wire formats
  test_adversarial.py    500-schedule false-negative search, golden pin
docs/
  Gated_Predicate_Spaces.pdf      the paper, built from src/
  src/Gated_Predicate_Spaces.tex  the paper's source; rebuild with pdflatex
  STRUCTURE.md                    what is domain-agnostic, and why
  GLOSSARY_AND_GUIDE.md           plain-English symbol map and reading order
scripts/
  setup.sh                        python deps + LaTeX toolchain, one command
```

**Companion repository.** Evidence about systems nobody here wrote — sqlite3, git, the
kernel, GNU make, z3 — lives in a separate repository, together with the
pre-registrations that precede each experiment, the errno enumeration, and the real-rate
harness. The framework here is a dependency of it, not a copy: install this package, then
run that suite. The split is deliberate. This repository holds the mechanics, the tests of
the mechanics, and the paper. That one holds evidence about the world, which changes on a
different schedule and would otherwise pin the framework to facts it does not depend on.

---

## 14. Reference

Hussaini Muhammad Auwal, *Gated Predicate Spaces: Five Conditions for Admissible
Action in Bounded Systems*, December 2026 (Version 2.2).
The specification ships as `docs/Gated_Predicate_Spaces.pdf`, typeset from
`docs/src/Gated_Predicate_Spaces.tex`; edit the source and rerun `pdflatex`
twice rather than patching the PDF.

The works cited in the paper name the vocabulary the specification is written in,
not its ancestry: the architecture is the author's, and the references exist so the
language has anchors a reader can follow. Every figure the paper prints is
re-derived from this code by `benchmarks/verify_paper.py` on each push.

MIT licensed. Reference implementation by the paper's author.
