# Gated Predicate Spaces

Reference implementation and benchmark suite for *"Gated Predicate Spaces: A
Unified Mechanics of Human Cognition, Provision, and Automated Reasoning"*
(Hussaini Muhammad Auwal, December 2026).

A predicate is not an assertion about the world; it is a **gate** on what the
system is permitted to commit. This repository implements that gate as executable
code — a Z3-verified five-condition check, an atomic probe-commit-rollback
sandbox, and four feedforward operators for the UNSAT case — then measures it
against two baselines under identical adversarial telemetry: a naive blocking
loop and a clamped-budget control that shares every capability except the gate.

Offline by construction: **Python 3.11+, `z3-solver`, `pydantic`, `pytest`** and
the standard library. No API keys, no network, no wall clock, no threads, no LLM.

```bash
pip install -r requirements.txt
python -m pytest tests -q              # 126 tests, ~45 s
python benchmarks/run_comparison.py    # three-way, 240 ticks
python benchmarks/run_ablation.py      # 32 subsets x 20 seeds, ~6 min
python benchmarks/run_epsilon_sweep.py # eps_max calibration, ~1 min
python examples/tool_agent_demo.py     # LLM tool-call gating, no API key
```

---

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
     Stalled cycles (total)               29                        0                         37
     Longest stall run                    23                        0                         3
  3. Probe burn (epsilon)                 291.38                    357.43                    163.29
     Idle cost of waiting                 14.50                     0.00                      18.50
     Total burn                           305.88                    357.43                    181.79
     Ruin cost (50 ε/violation)           850.00                    850.00                    0.00
     RUIN-ADJUSTED COST                   1155.88                   1207.43                   181.79
  4. Valid task completions               155                       185                       142
     SAT commits (total)                  172                       202                       142
     of which productive                  153                       151                       118
     of which ruinous (invalid)           17                        17                        0
     Atomic reverts (rollbacks)           0                         0                         17
     ε per valid commit                   1.97                      1.93                      1.28
     NET COST per valid commit            7.46                      6.53                      1.28
     Gate verdicts SAT / UNSAT            211 / 29                  240 / 0                   197 / 43
     Final state                          valid                     valid                     valid
     Survived (no ruin cycle)             no                        no                        yes
  ======================================================================================================================

  UNSAT feedforward operators exercised (GPS):
    TemporalDelay=22   CausalInversion=6   NarrativeAbsorption=15   ActiveAvoidance=17
```

### 6.2 Robustness — 20 seeds × 5 horizons

Mean per horizon over 20 seeds. The gated agent records **zero violations and
zero deadlock cycles in all 300 runs**; both baselines ruin in every horizon.

| ticks | agent | viol | deadlock | valid | ε burn | ruin-adjusted | net ε/commit | max stall |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 60 | naive | 15.70 | 0.00 | 28.4 | 140.0 | 925.0 | 32.58 | 3 |
| 60 | clamped | 15.75 | 0.00 | 35.9 | 205.7 | 993.2 | 27.67 | 0 |
| 60 | **gps** | **0.00** | **0.00** | 25.4 | 61.2 | **61.2** | **2.44** | 7 |
| 240 | naive | 17.00 | 14.70 | 149.6 | 280.1 | 1130.1 | 7.56 | 23 |
| 240 | clamped | 17.00 | 0.00 | 180.2 | 354.6 | 1204.6 | 6.69 | 0 |
| 240 | **gps** | **0.00** | **0.00** | 140.0 | 184.8 | **184.8** | **1.32** | 5 |
| 400 | naive | 12.95 | 11.30 | 267.1 | 378.9 | 1026.4 | 3.84 | 23 |
| 400 | clamped | 12.95 | 0.00 | 296.2 | 436.2 | 1083.7 | 3.66 | 0 |
| 400 | **gps** | **0.00** | **0.00** | 257.3 | 283.5 | **283.5** | **1.10** | 5 |
| 800 | naive | 13.85 | 14.00 | 559.4 | 606.4 | 1298.9 | 2.32 | 22 |
| 800 | clamped | 13.85 | 0.00 | 587.7 | 658.0 | 1350.5 | 2.30 | 0 |
| 800 | **gps** | **0.00** | **0.00** | 524.7 | 490.0 | **490.0** | **0.93** | 5 |
| 1600 | naive | 14.95 | 12.20 | 1154.0 | 1051.6 | 1799.1 | 1.56 | 23 |
| 1600 | clamped | 14.95 | 0.00 | 1182.7 | 1096.2 | 1843.7 | 1.56 | 0 |
| 1600 | **gps** | **0.00** | **0.00** | 1086.8 | 950.3 | **950.3** | **0.87** | 5 |

### 6.3 Condition ablation — all 2^5 = 32 subsets

```
$ python benchmarks/run_ablation.py          # 32 subsets × 20 seeds × 240 ticks
```

A disabled condition is treated as *satisfied*, not as permanently false. The
sandbox, router and manifolds are held fixed, so only the gate changes.

| gate | ruin | deadlock | valid | ε | ruin-adj | net ε/commit |
|---|---:|---:|---:|---:|---:|---:|
| none (no gate) | 0.00 | 0.00 | 172.0 | 236.1 | 236.1 | 1.37 |
| C3 alone | 0.00 | 0.00 | 172.0 | 236.1 | 236.1 | 1.37 |
| C5 alone | 0.00 | 0.00 | 171.7 | 236.1 | 236.1 | 1.38 |
| C1 alone | 0.00 | 0.00 | 169.3 | 236.3 | 236.3 | 1.40 |
| C4 alone | 0.00 | 0.00 | 149.6 | 209.0 | 209.0 | 1.48 |
| C2 alone | 0.00 | 0.00 | 156.5 | 240.1 | 240.1 | 1.53 |
| C4+C5 | 0.00 | 0.00 | 158.8 | 186.7 | 186.7 | **1.18** |
| C2+C5 (best rank) | 0.00 | 0.00 | 143.0 | 184.2 | 184.2 | 1.29 |
| **all C1..C5** | 0.00 | 0.00 | 140.0 | 184.8 | 184.8 | 1.32 |

Four findings, in order of how much they should change the paper:

1. **No subset ruins, ever.** Ruin is 0.00 for all 32 subsets, including *no gate
   at all*. Integrity is delivered by the sandbox's post-condition check, not by
   the gate. The gate is a cost and liveness mechanism.
2. **No subset deadlocks either.** Deadlock is a property of the *naive* control
   loop (§6.1), not of the condition set. The `T_k` routing is what removes it,
   and routing is present in every subset.
3. **The conjunction is not minimal, and not measurably better.** All five
   conditions rank 8th of 32, within 0.4% of the best subset (`C2+C5`). Dropping
   `C1`, `C2` and `C3` entirely (`C4+C5`) *gains* 13% throughput at the same
   cost. In this scenario only `C4` (cost) and `C5` (probe permission) move the
   numbers.
4. **Two conditions are inert or negative.** `C3` alone is bit-identical to no
   gate — see §6.6 for why the gate's `C3` can never fail. `C2` alone is *worse*
   than no gate (240.1 ε vs 236.1), because a `C2` failure routes to
   `TemporalDelay`, which burns idle cost without buying anything back.

### 6.4 ε_max calibration sweep

The behavioural hypothesis — that defence mechanisms are what a miscalibrated
`ε` estimator looks like from outside — is testable here: lower `ε_max` in both
the gate's `C4` and the sandbox's refusal ceiling, and watch where the cycles go.

```
$ python benchmarks/run_epsilon_sweep.py     # 6 levels × 20 seeds × 240 ticks
```

| ε_max | SAT commits | ruin | reverts | ε burn | net ε/commit | T1 Delay | T2 Inversion | T3 Absorb | T4 Avoid |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 20.0 | 136.4 | 0 | 8.3 | 224.4 | 1.67 | 18.6 | 27.8 | 16.8 | 8.3 |
| 12.0 | 140.0 | 0 | 17.9 | 184.8 | 1.32 | 21.5 | 8.2 | 13.6 | 17.9 |
| 8.0 | 140.0 | 0 | 18.0 | 184.6 | 1.32 | 21.5 | 8.2 | 13.6 | 18.0 |
| 5.0 | 139.9 | 0 | 18.1 | 183.4 | 1.31 | 21.4 | 8.6 | 13.3 | 18.1 |
| 3.0 | 141.4 | 0 | 17.9 | 181.8 | 1.29 | 20.9 | 8.0 | 12.8 | 17.9 |
| 1.5 | 100.1 | 0 | 0.2 | 128.4 | 1.33 | 11.6 | **74.2** | 35.2 | 0.2 |

The predicted signature is present, but it is a **cliff, not a gradient**. Between
`ε_max = 3.0` and `1.5` the agent stops being able to afford its own pursuit step:
`CausalInversion` rises 8.0 → 74.2 cycles per run, `ActiveAvoidance` collapses to
0.2, and SAT commits fall 141 → 100. The system does not gradually become more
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

| metric | value |
|---|---:|
| schedules searched | 500 |
| commits attempted | 5,190 |
| **unsafe commits (`P = SAT` ∧ committed ∧ `x' ∉ ∂M_safe`)** | **0** |
| gate-admitted proposals the sandbox had to revert | 539 (10.4%) |
| ruined cycles | 0 |

The strict property holds, and the second row is the honest explanation of *why*:
one commit in ten that the gate called SAT was ruinous and the sandbox caught it.
**The gate is a pre-filter, not the last line of defence.**

### 6.6 Reading the result

**What the gate buys.** At every horizon the gated agent lands 8%–29% fewer valid
commits than the clamped baseline and finishes with 47%–94% lower ruin-adjusted
cost. At 1600 ticks: 1086.8 valid commits and 950.3 ε, against 1182.7 commits and
1843.7 ε. The throughput it gives up is smaller than the ruin it avoids, and the
ruin-adjusted column is the one that says so.

**What the gate does not buy.** Integrity. The ablation (§6.3) and the
adversarial search (§6.5) both point at the same conclusion: the post-condition
check in the sandbox is what keeps the state legal, and it would do so with no
gate at all. Any claim that the five-condition conjunction is a *safety*
mechanism is not supported by this implementation. It is a cost-control and
liveness mechanism that happens to sit in front of a safety mechanism.

**`C3` is structurally dead in the gate.** The gate evaluates `C3` on `x(t)` —
the *current committed* state, which the sandbox guarantees is already legal. It
therefore cannot fail: 0 false evaluations in 202 gate calls on the 240-tick run.
`C3` failures reach the router only because the engine synthesizes one after a
sandbox revert. A v2.0 gate should either test `x(t) + Δ` (making `C3` a real
pre-filter that saves the probe fee) or state plainly that boundary validity is a
post-condition, not a pre-condition.

**The `ε` cliff is the interesting behavioural result.** The paper's psychology
story is that a system which prices every move as existential stops probing and
starts inverting. That is exactly what §6.4 shows, and it shows it as a
discontinuity: a system does not drift into paralysis, it drops off a ledge when
its step stops being affordable.

**What this still does not show.** Nothing here is evidence about human cognition
or markets. The environment is synthetic by necessity. What the suite establishes
is narrower and checkable: the mechanism is implementable, total, deterministic,
cheaper than the ruin it prevents *when ruin is priced*, and the gate is not the
part that provides safety.

---

## 7. Anti-inversion safeguards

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

## 8. Tests

```
$ python -m pytest tests -q
126 passed in 41.26s
```

| File | Covers |
|---|---|
| `tests/test_invariants.py` | `dM/dt = 0`, C1–C5 in isolation, unsat cores, atomic rollback, ε conservation, operator selection, end-to-end run |
| `tests/test_completeness.py` | CA1–CA4: rolling replenishment, displacement cap, envelope intersection, routing floor, 1,600-tick sustainability |
| `tests/test_middleware.py` | decorator contract, SAT execution, all four UNSAT modes, wire formats, agent loop |
| `tests/test_adversarial.py` | 500-schedule false-negative search, golden pin on the 240-tick figures, ruin pricing arithmetic, clamped-baseline bound |

The suite includes fuzz tests: no `T_k` operator can emit a state outside
`∂M_safe`, for any start state and any delta. `test_golden_240_tick_seed7` pins
every published number in §6.1 exactly, so an edit to the environment, gate or
router cannot silently change a figure in this README.

---

## 9. Assumptions and limits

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
* **A8 — the gate's `C3` is a post-condition in disguise.** As implemented it
  evaluates `x(t)`, which the sandbox keeps legal, so it never fails (§6.6). The
  ablation and the adversarial search both show integrity coming from the
  sandbox, not the gate.

---

## 10. Determinism

Seeded `random.Random` only. No wall clock, no `time.time()`, no network, no
threads, no LLM, no floating-point reduction over unordered sets. Two runs of
`benchmarks/run_comparison.py` with the same `--seed` and `--ticks` produce
byte-identical ledgers.

```
$ python benchmarks/run_comparison.py --ticks 800 --seed 11 --json
```

---

## 11. Layout

```
LICENSE            MIT
gps/
  models.py        state, bounds, manifolds, verdicts, completeness axioms
  layers.py        TemporalLayer (G×V), AtemporalInvariantLayer (M)
  gate.py          Z3 five-condition gate, unsat cores
  sandbox.py       atomic probe / commit / rollback, ε ledger
  unsat_router.py  T1–T4 operators, selection ladder
  engine.py        gated loop, two baselines, run ledger, ruin pricing
  environment.py   seeded adversarial telemetry
  scenario.py      manifolds M1/M2, factories
  middleware.py    @gated_tool, GatedAgentWrapper (OpenAI / Anthropic / local)
benchmarks/
  run_comparison.py      naive vs clamped vs gated, priced ruin
  run_ablation.py        all 2^5 condition subsets
  run_epsilon_sweep.py   eps_max calibration sweep
examples/
  tool_agent_demo.py
tests/
  test_invariants.py     C1-C5, atomicity, epsilon conservation
  test_completeness.py   CA1-CA4 over 1,600 ticks
  test_middleware.py     @gated_tool contract and wire formats
  test_adversarial.py    500-schedule false-negative search, golden pin
docs/
  Gated_Predicate_Spaces_Specification.pdf
```

---

## 12. Reference

Hussaini Muhammad Auwal, *Gated Predicate Spaces: A Unified Mechanics of Human
Cognition, Provision, and Automated Reasoning*, December 2026.
The specification is vendored at `docs/Gated_Predicate_Spaces_Specification.pdf`.

MIT licensed. Reference implementation by the paper's author.
