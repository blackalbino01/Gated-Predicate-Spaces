# Gated Predicate Spaces

Reference implementation and benchmark suite for *"Gated Predicate Spaces: A
Unified Mechanics of Human Cognition, Provision, and Automated Reasoning"*
(Hussaini Muhammad Auwal, December 2026).

A predicate is not an assertion about the world; it is a **gate** on what the
system is permitted to commit. This repository implements that gate as executable
code — a Z3-verified five-condition check, an atomic probe-commit-rollback
sandbox, and four feedforward operators for the UNSAT case — then measures it
against an un-gated baseline under identical adversarial telemetry.

Offline by construction: **Python 3.11+, `z3-solver`, `pydantic`, `pytest`** and
the standard library. No API keys, no network, no wall clock, no threads, no LLM.

```bash
pip install -r requirements.txt
python -m pytest tests -q              # 118 tests, ~8 s
python benchmarks/run_comparison.py    # baseline vs gated, 240 ticks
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

Two agents, identical telemetry, identical initial state `(520, 52, 30)`, both
granted a perfect `M1` oracle. The baseline is *un-gated*: it validates against
the outer envelope, pays no verification cost, and has no `C1/C2/C4/C5` and no
routing. The gated agent runs the full loop.

### 6.1 Single run — 240 ticks, seed 7

```
$ python benchmarks/run_comparison.py

  ticks=240  seed=7  ε_max/probe=12.0  ε_window=40 ticks/48 ε (rolling)
  idle_cost=0.5  watchdog_limit=8

  ============================================================================================
  METRIC                                      Baseline Un-Gated Agent GPS Gated Agent
  ============================================================================================
  1. Invariant violations (cycles)            17                      0
     Ruin events (entry into ruin)            4                       0
  2. Deadlock / infinite-loop cycles          15                      0
     Stalled cycles (total)                   29                      37
     Longest stall run                        23                      3
  3. Total resource burn (epsilon)            305.88                  181.79
       probe/broadcast cost                   291.38                  163.29
       idle cost of waiting                   14.50                   18.50
  4. Valid task completions (SAT commits)     155                     142
     SAT commits (total)                      172                     142
     of which productive                      153                     118
     of which ruinous (invalid)               17                      0
     Atomic reverts (rollbacks)               0                       17
     epsilon per valid commit                 1.97                    1.28
     Gate verdicts SAT / UNSAT                211 / 29                197 / 43
     Final state                              valid                   valid
  ============================================================================================

  UNSAT feedforward operators exercised (GPS):
    TemporalDelay=22   CausalInversion=6   NarrativeAbsorption=15   ActiveAvoidance=17
```

### 6.2 Robustness — 20 seeds × 5 horizons

Mean per horizon over 20 seeds; the gated agent records **zero violations and
zero deadlock cycles in all 100 runs**.

| ticks | GPS viol | GPS deadlock | GPS commits | GPS ε | max stall run | base viol | base deadlock | base valid | base ε |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 60 | 0 | 0 | 25.4 | 61.2 | 7 | 15.7 | 0.0 | 28.4 | 140.0 |
| 240 | 0 | 0 | 140.0 | 184.8 | 5 | 17.0 | 14.7 | 149.6 | 280.1 |
| 400 | 0 | 0 | 257.3 | 283.5 | 5 | 12.9 | 11.3 | 267.1 | 378.9 |
| 800 | 0 | 0 | 524.7 | 490.0 | 5 | 13.8 | 14.0 | 559.4 | 606.4 |
| 1600 | 0 | 0 | 1086.8 | 950.3 | 5 | 14.9 | 12.2 | 1154.0 | 1051.6 |

### 6.3 Reading the result

**Integrity.** The baseline spends 13–17 cycles per run inside a ruined state
(11–18 across seeds); the gated agent spends none, in any run, at any horizon.

**Liveness.** From 240 ticks up, the baseline loses 11–15 cycles per run to
open-loop waiting, with runs of 22–23 consecutive dead cycles; the gated agent's
longest stall run never exceeds 7, bounded by the watchdog and the `C5` lock.
(At 60 ticks the baseline has not yet accumulated a deadlock run — its failure
there is ruin, not stasis.)

**Cost.** The gated agent burns less ε at every horizon, because it refuses
unaffordable probes instead of broadcasting into the dark. The advantage is
largest where the run is short and narrows as the horizon grows:

| ticks | ε per valid commit (gated) | (un-gated) | gap |
|---:|---:|---:|---:|
| 60 | 2.41 | 4.93 | −51% |
| 240 | 1.32 | 1.87 | −29% |
| 400 | 1.10 | 1.42 | −22% |
| 800 | 0.93 | 1.08 | −14% |
| 1600 | 0.87 | 0.91 | −4% |

The narrowing is expected and worth stating plainly: the baseline's ruined
cycles are a roughly fixed cost per run, so the longer the run, the more its
wasted spend amortises.

**Throughput.** The gated agent completes 4–11% fewer valid commits (6.4% at 240
ticks: 140 vs 150 on average). That gap is the price of verifying every step,
and it is the *conservative* reading: the baseline is handed a perfect `M1`
oracle, pays no verification cost, and still ends each run in ruin.
Verification is not free; the claim is that it is cheaper than the ruin it
prevents.

**What this does not show.** It is not evidence for the psychological or
economic reading of the theory, and the flash-loan correspondence is structural,
not a claim about markets. The environment is synthetic by necessity: the point
is that the mechanism is implementable, self-consistent, and total — not that any
particular deployment is safe.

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
118 passed in 7.43s
```

| File | Covers |
|---|---|
| `tests/test_invariants.py` | `dM/dt = 0`, C1–C5 in isolation, unsat cores, atomic rollback, ε conservation, operator selection, end-to-end run |
| `tests/test_completeness.py` | CA1–CA4: rolling replenishment, displacement cap, envelope intersection, routing floor, 1,600-tick sustainability |
| `tests/test_middleware.py` | decorator contract, SAT execution, all four UNSAT modes, wire formats, agent loop |

The suite includes fuzz tests: no `T_k` operator can emit a state outside
`∂M_safe`, for any start state and any delta.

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
* **A6 — the baseline is charitable.** It gets a perfect `M1` oracle and no
  verification cost. A weaker baseline would make the comparison flattering and
  useless.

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
gps/
  models.py        state, bounds, manifolds, verdicts, completeness axioms
  layers.py        TemporalLayer (G×V), AtemporalInvariantLayer (M)
  gate.py          Z3 five-condition gate, unsat cores
  sandbox.py       atomic probe / commit / rollback, ε ledger
  unsat_router.py  T1–T4 operators, selection ladder
  engine.py        gated loop, baseline, run ledger, safeguards
  environment.py   seeded adversarial telemetry
  scenario.py      manifolds M1/M2, factories
  middleware.py    @gated_tool, GatedAgentWrapper (OpenAI / Anthropic / local)
benchmarks/
  run_comparison.py
examples/
  tool_agent_demo.py
tests/
docs/
  Gated_Predicate_Spaces_Specification.pdf
  SUBSTACK_LAUNCH_NOTE.md
```

---

## 12. Reference

Hussaini Muhammad Auwal, *Gated Predicate Spaces: A Unified Mechanics of Human
Cognition, Provision, and Automated Reasoning*, December 2026.
The specification is vendored at `docs/Gated_Predicate_Spaces_Specification.pdf`.

MIT licensed. The implementation is independent of the paper's author.
