# Gated Predicate Spaces — reference implementation

A self-contained, deterministic implementation of the mechanics specified in
*"Gated Predicate Spaces: A Unified Mechanics of Human Cognition, Provision, and
Automated Reasoning"* (Hussaini Muhammad Auwal, December 2026).

Everything here runs offline: **Python 3.11+, `z3-solver`, `pydantic`, `pytest`**,
and the standard library. No API keys, no network calls, no wall clock, no LLM.

```bash
pip install -r requirements.txt
python -m pytest tests -q            # 73 tests
python benchmarks/run_comparison.py  # baseline vs gated agent
```

---

## 1. Specification → code map

The whitepaper's many-sorted signature `Σ = {G, V, M, P}` maps one-to-one onto
modules and types:

| Specification | Where |
|---|---|
| `Σ = {G, V, M, P}`, `x(t) ∈ G` | `gps/models.py` — `GroundState`, `Vector` |
| `v_env = ‖ẋ(t)‖`, `v_sys` | `gps/layers.py` — `TemporalLayer.v_env`, `.v_sys` |
| `M_i`, boundary domain `∂M_i` | `gps/models.py` — `InvariantModel`, `Bound` |
| `∂M_i/∂t = 0` | frozen pydantic models + content digests (`AtemporalInvariantLayer.model_digests`) |
| `U(M, x(t))` non-destructive update | `gps/layers.py` — `AtemporalInvariantLayer.update`, `.route_to` |
| `P : G × V × M → {SAT, UNSAT}` | `gps/gate.py` — `DeductiveRoutingGate.evaluate` |
| `C1 ∧ C2 ∧ C3 ∧ C4 ∧ C5` | `gps/gate.py` — `DeductiveRoutingGate._encode` |
| Atomic flash-loan evaluation | `gps/sandbox.py` — `AtomicFlashLoanEvaluator.probe` |
| `T_k ∈ {Delay, Inversion, Absorption, Avoidance}` | `gps/unsat_router.py` — `FeedforwardRouter` |
| Safeguards 1–4 (§7) | `gps/engine.py` — `GatedAgent` |

```
gated-predicate-spaces/
├── gps/
│   ├── models.py          Σ sorts: vectors, bounds, manifolds, verdicts, records
│   ├── layers.py          TemporalLayer (G×V) and AtemporalInvariantLayer (M)
│   ├── gate.py            Z3 five-condition gate with unsat cores
│   ├── sandbox.py         atomic probe / commit / rollback with ε accounting
│   ├── unsat_router.py    the four feedforward operators T_k
│   ├── engine.py          GatedAgent loop, BaselineAgent loop, RunLedger
│   ├── environment.py     seeded turbulent telemetry (spikes, traps, dropouts)
│   └── scenario.py        manifolds M1/M2 and factory functions
├── benchmarks/run_comparison.py
├── tests/test_invariants.py
└── README.md
```

## 2. The two layers

**Temporal layer `G × V`** (`gps/layers.py`). Holds the *committed* ground state
`x(t)` — the only value an atomic commit may overwrite — and measures two
velocities: `v_env` from successive telemetry samples (`‖Δx‖/Δt`) and `v_sys`
from routing evaluations actually performed per tick. Telemetry never writes `x`
directly; that separation is what makes rollback meaningful.

**Atemporal invariant layer `M`** (`gps/layers.py`). A tuple of frozen
`InvariantModel`s. Each has a boundary domain `∂M_i` (a box) and an optional
*protected* sub-box that is legal for the outer envelope but forbidden — the
"protected system state" / solvency floor of the whitepaper.

`∂M_i/∂t = 0` is enforced three ways, and all three are tested:

1. the models are `frozen` pydantic models (assignment raises),
2. the library is a tuple (item assignment raises),
3. every manifold carries a content digest, and the digest is asserted stable
   across 50 pointer updates and across a full 240-cycle run.

Updates are *relational only*: `route_to(model_id)` moves the active pointer,
and `update(x)` either re-points to a manifold that already covers `x` or
**appends** a widened manifold, leaving every existing digest untouched.

## 3. The gate

`DeductiveRoutingGate` encodes the five conditions as named Z3 Booleans over
real-valued state, velocity, cost and freshness variables, then checks the
conjunction **as assumptions**:

```python
solver.add(C1 == And(coupled, age <= tau_stale))          # C1 sensory coupling
solver.add(C2 == (v_sys >= v_env))                        # C2 velocity matching
solver.add(C3 == And([inside(M_i) for M_i in models]))    # C3 boundary validity
solver.add(C4 == And(eps <= eps_cap, burned + eps <= eps_budget, eps > 0))  # C4
solver.add(C5 == probe_permitted)                         # C5 non-causal inversion
verdict = solver.check(C1, C2, C3, C4, C5)
```

Two distinct diagnostics come out of an UNSAT verdict:

* `unsat_core` — Z3's *sufficient* reason, i.e. a subset of the conditions whose
  failure already makes the commit impossible;
* `failed` — every condition that does not hold, recovered by asking the solver
  whether each literal can still be satisfied under the pinned evidence.

Routing consumes `failed` (all violated conditions), so the choice of operator
never depends on which minimal core Z3 happened to return. `explain()` prints
both.

## 4. The sandbox

`AtomicFlashLoanEvaluator.probe(delta)` is the flash-loan isomorphism:

| Flash loan | Sandbox |
|---|---|
| `eth_call` off-chain simulation | `shadow = current.moved(delta)` on a frozen copy |
| post-condition check | `invariants.violations(shadow.vector)` |
| commit | `temporal.commit(shadow)` + pointer update |
| atomic revert | live state and digests asserted **bit-identical** to pre-probe |
| gas fee `ε` | `fee = fee_base + fee_rate·‖delta‖`, charged on commit *and* on revert |
| `ε > ε_max` | probe refused before touching live state, `ε` charged = 0 |

The revert path calls `_assert_atomic`, which raises `AtomicityViolation` if the
live state drifted or any manifold digest changed. Rollback correctness is not
assumed anywhere in the suite; it is checked on every reverted probe.

`sandbox.shrink_to_affordable(delta)` implements safeguard 2 (cap commitment
gain): scale a step down until `ε ≤ ε_max`, so a forced probe is always
affordable.

## 5. UNSAT routing

`FeedforwardRouter` maps a failure set to one operator through a fixed,
total ladder — `C3 → C4 → C5 → C1 → C2`, first match wins:

| Failed | Operator | Effect |
|---|---|---|
| `C3` boundary | **ActiveAvoidance** | reroute away from the lure, project inside `∂M_i`, attenuate `C1` to 40% for one cycle |
| `C4` cost | **CausalInversion** | apply `−0.35·u(t)`, project inside `∂M_i` |
| `C5` permission | **NarrativeAbsorption** | compress the divergence to a symbol; `M` and control parameters untouched |
| `C1` freshness | **TemporalDelay** | buffer and wait, watchdog-armed |
| `C2` velocity | **TemporalDelay** | wait for reality to slow down, watchdog-armed |

Both steering operators are *boundary-projecting* (assumption A1): their output
is projected into every `∂M_i` before it is written back, and the displacement is
capped at `max_steer_norm`. A test fuzzes all four operators over adversarial
deltas and asserts the emitted state is always valid. Without the cap, `−u(t)`
against a persistent lure is a positive feedback loop that pins the state to a
boundary — which is exactly what a naive implementation does.

## 6. Safeguards against causal inversion (§7)

| Safeguard | Implementation |
|---|---|
| 1. Symbolic bounded probes instead of `IF-TRUE` gates | every step goes through gate → sandbox, never a blocking prerequisite |
| 2. Cap commitment gain (`ε ≤ ε_max`) | `shrink_to_affordable` on watchdog-forced probes |
| 3. Simulation watchdog timer | `GatedAgent._no_commit_run`: after 3 cycles without a commit the loop *must* touch reality, overriding `C1` and `C5` (never `C3`/`C4`) |
| 4. Somatic friction as interrupt | `C2`/`C4` failures are surfaced as telemetry (`CycleRecord.v_env`, `.epsilon`) rather than swallowed |

The watchdog deliberately counts **cycles without a commit**, not cycles without
movement: steering that never resolves the divergence is still a stall.

## 7. Benchmark

Two agents, one telemetry stream, identical manifolds and starting state. Each
keeps its own invariant library, so neither can perturb the other.

**Environment** (`gps/environment.py`) — deterministic, seeded per `(seed, tick)`:
sinusoidal drift plus Gaussian noise (noisy telemetry), four kinds of disturbance:

* `spike` — solvency telemetry dislocates by +980 for 3 ticks (`v_env` explodes)
* `trap` — reserve lured to 3.0 for 22 ticks, below the protected floor of 15
* `overload` — load lured to 132 for 24 ticks, above the envelope cap of 100
* `dropout` — the sensor is blinded for 4 ticks (stale telemetry, `C1` fails)

**Baseline** (`BaselineAgent`) — the charitable control: a blocking `IF-TRUE`
gate that validates the candidate state against the *outer envelope only*, then
writes it to live state with no sandbox, no freshness check, no velocity check,
no protected-state check, no cost check, no probe permission and no routing. When
the envelope check fails it enters `WHILE P(x) == False: WAIT` with no watchdog.
It is granted a perfect `M1` oracle and pays no verification cost — a
conservative comparison.

**Metrics.** Violations are counted per cycle; a *ruin event* is an entry into an
invalid committed state. A *stall* is a cycle with no commit and no steering; a
*deadlock cycle* is a stall run longer than `WATCHDOG_LIMIT` (8 = 3-cycle defer
budget + a short velocity episode). ε burn is the sum of probe fees plus an idle
cost of 0.5 per stalled cycle — open-loop waiting is not free, it consumes time
and attention.

### Result (`--ticks 240 --seed 7`)

```
  ============================================================================================
  METRIC                                      Baseline Un-Gated Agent GPS Gated Agent
  ============================================================================================
  1. Invariant violations (cycles)            17                      0
     Ruin events (entry into ruin)            4                       0
  2. Deadlock / infinite-loop cycles          15                      0
     Stalled cycles (total)                   29                      34
     Longest stall run                        23                      3
  3. Total resource burn (epsilon)            305.88                  187.41
       probe/broadcast cost                   291.38                  170.41
       idle cost of waiting                   14.50                   17.00
  4. Valid task completions (SAT commits)     155                     142
     SAT commits (total)                      172                     142
     of which productive                      153                     118
     of which ruinous (invalid)               17                      0
     Atomic reverts (rollbacks)               0                       17
     epsilon per valid commit                 1.97                    1.32
     Gate verdicts SAT / UNSAT                211 / 29                197 / 43
     Final state                              valid                   valid
  ============================================================================================
```

All four operators fire in the run: `TemporalDelay=22  CausalInversion=9
NarrativeAbsorption=12  ActiveAvoidance=17`.

**How to read it.** The gated loop never enters ruin and never deadlocks; the
baseline does both, and spends 63% more ε doing it. The baseline makes 13 more
valid commits — it acts on every tick without verifying, and it is handed a
perfect envelope oracle — so the honest reading is *throughput parity at zero
ruin, at lower cost per valid commit*, not a throughput win. GPS's 17 reverts are
the price of the sandbox: every one of them is a transition that the baseline
would have committed.

Across 20 seeds × 5 horizons (60/240/400/800/1600 ticks, 100 runs) the gated
agent records **0 violations and 0 deadlock cycles**, with the longest stall run
never exceeding 5 cycles; the baseline ruins and deadlocks in every run. At 1600
ticks the gated loop makes 1085 commits on 957 ε against the baseline's 1159
valid commits on 1052 ε.

## 8. Tests

```bash
python -m pytest tests -q      # 73 passed
```

| Group | What is proven |
|---|---|
| `∂M_i/∂t = 0` | digests stable across 50 pointer updates, across a 240-cycle run, across library expansion; frozen models reject assignment |
| Z3 gate | SAT when all conditions hold; each of `C1..C5` isolated as the sole blocker; multi-condition failure sets; cumulative ε budget; determinism; tightened thresholds flip verdicts |
| Atomic rollback | commit advances state and charges ε; protected transition reverts with state and digests bit-identical; over-budget probe refused at zero cost; ε conservation |
| `T_k` operators | selection is total and deterministic; delay holds state and propagates the watchdog; inversion reverses polarity; absorption leaves `M` untouched and emits a symbol; avoidance moves away from the lure and stays legal; all operators are boundary-projecting under fuzzing |
| End to end | gated agent: 0 violations, 0 deadlocks, all four operators exercised, gate consulted every cycle, run-to-run determinism; baseline: ruins and deadlocks |

## 9. Assumptions and limits

Stated plainly, because a benchmark is only as honest as its assumptions:

* **A1 — boundary-projective steering.** `T_k` outputs are projected into every
  `∂M_i` and capped in magnitude. Without projection, feedforward steering can
  itself violate an invariant, which would break the "0 violations" claim.
* **A2 — charitable baseline.** The baseline is given a perfect `M1` oracle and
  pays no verification cost. It is not a strawman: it never writes a state
  outside `M1`. Everything it gets wrong follows from the conditions it does not
  model.
* **A3 — idle cost.** Waiting is charged 0.5 ε/cycle. This is a modelling choice,
  not a measurement; without it, unbounded waiting looks free.
* **A5 — replenishing ε budget.** The gate always enforces a cumulative budget,
  and `test_gate_enforces_the_cumulative_epsilon_budget` exhausts it deliberately.
  In the benchmark the allowance scales with the horizon
  (`scenario.budget_for`: 3 ε per tick, floor 400) so that running 1600 cycles
  measures the mechanism rather than bankruptcy — a fixed 400 ε cap turns every
  long run into permanent `C4` failure, which is resource exhaustion, not
  deadlock.
* **A4 — metric definitions.** "Deadlock" is a stall run longer than 8 cycles;
  "productive" is a commit within 25 units of telemetry. Both are parameters of
  this harness, not claims of the paper.
* **What this does not show.** It does not validate the psychological or economic
  reading of the theory, and it is not evidence about human cognition. It shows
  that the *formal mechanism* — five-condition gate, atomic evaluation boundary,
  four feedforward operators, bounded probe cost — is implementable,
  self-consistent, and behaves as specified under adversarial telemetry. The
  isomorphism to flash loans is structural, not a claim about markets.

## 10. Determinism

No wall-clock reads, no network, no threads; every random draw comes from a
seeded `random.Random`. `test_benchmark_is_deterministic` runs both agents twice and compares
the ledgers for equality. Changing `--seed` changes the disturbance schedule;
changing `--ticks` changes the horizon. Both are reproducible.

```bash
python benchmarks/run_comparison.py --ticks 400 --seed 11
python benchmarks/run_comparison.py --json | head -40
```
