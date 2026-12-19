# Glossary and Companion Guide

A plain-English key to *Gated Predicate Spaces*, and a map from every symbol in the
paper to the code that implements it.

The paper is 6 pages of formal notation. This guide is the same material with the
notation removed. Read it with the paper open in one window and the code in the
other; each entry tells you exactly which file, class and method to look at.

Nothing here is new theory. If this guide and the code disagree, the code is right
and the guide is a bug.

---

## 1. The idea in one page

A system — a person, a trading bot, a theorem prover — keeps two things: a picture
of the world right now, and a set of rules it believes are permanently true. The
paper's claim is that the second thing should never be rewritten. Only the *pointer*
to which rule is currently active moves.

So there are two layers:

- **The live layer** — the board position, updated constantly, cheap to change.
- **The invariant layer** — the rules, which are frozen. When the world stops
  matching a rule, the system does not edit the rule. It switches to a different
  rule that does fit.

Between them sits a gate. Before any change to the live layer is allowed, the gate
asks five questions and requires all five to be answerable with yes. If they are,
the change is committed. If not, the system does not throw the incoming evidence
away and it does not freeze. It runs one of four fixed responses, chosen by a
priority order, so that the same failure always produces the same reaction.

The rest of the paper is consequences: what the five questions are, what the four
responses are, why the system still dies over long horizons without four extra
safety rules, and what happens when you build it and run it.

---

## 2. Symbols at a glance

| Symbol | Everyday meaning | Blitz chess | Where it lives in the code |
|---|---|---|---|
| `Σ = {G, V, M, P}` | The four kinds of thing the model is built from: states, speeds, rules, decisions | The board, the clock, your principles, your move choice | `gps/models.py` + `gps/layers.py` + `gps/gate.py` |
| `x(t)` | Where the system is right now | The current position | `gps/layers.py::TemporalLayer.x` → `gps/models.py::GroundState.vector` |
| `v_env` | How fast the outside world is changing | How fast the opponent is playing | `gps/layers.py::TemporalLayer.v_env` |
| `v_sys` | How fast the system can think and act | How many moves ahead you can calculate per second | `gps/layers.py::TemporalLayer.v_sys` |
| `M_i` | One rule the system holds as permanently true | One principle you never break, e.g. "never leave the king exposed" | `gps/models.py::InvariantModel` |
| `∂M_i` | The region where that rule holds | The positions where that principle still applies | `InvariantModel.domain` (tuple of `Bound`) |
| `∂M_i/∂t = 0` | Rules never get edited | You do not rewrite your principles mid-game | `ConfigDict(frozen=True)` + `AtemporalInvariantLayer.digest()` |
| `∂M_safe` | The overlap of all rules at once | The squares that satisfy every principle simultaneously | `gps/layers.py::AtemporalInvariantLayer.safe_envelope` |
| `P(x)` | The yes/no decision: may this change happen? | "Is this move playable?" | `gps/gate.py::DeductiveRoutingGate.evaluate` → `GateResult` |
| `C1`–`C5` | The five yes/no questions | Five checks before touching a piece | `gps/gate.py::DeductiveRoutingGate._encode` |
| `CA1`–`CA4` | Four long-horizon safety rules | Four rules about the clock, not the board | `GateConfig` + `FeedforwardRouter._cap` + `_active_avoidance` |
| `T1`–`T4` | The four fixed responses to a "no" | Your four standard reactions to a bad position | `gps/models.py::RoutingMode`, `gps/unsat_router.py` |
| `ε` | What one probe costs | Seconds spent on one move | `gps/sandbox.py::AtomicFlashLoanEvaluator.fee` |
| `ε_max` | The most one probe may ever cost | The most clock you can safely spend on a single move | `gps/scenario.py::EPS_CAP` → `GateConfig.eps_cap` |
| `δ_max` | The largest corrective step allowed | The largest retreat you may make in one move | `gps/models.py::DELTA_MAX` → `FeedforwardRouter.delta_max` |

---

## 3. The symbols in detail

### `Σ = {G, V, M, P}` — the four domains

The paper sorts everything into four kinds. `G` holds states, `V` holds speeds, `M`
holds rules, `P` holds decisions. That is why the decision function is written
`P : G × V × M → {SAT, UNSAT}` — it eats a state, a speed and a rule-set, and returns
yes or no.

*Chess:* the board (G), the clocks (V), your opening principles (M), and your choice
of move (P). You cannot describe a chess decision without all four.

*Code:* `GroundState` and `Vector` in `gps/models.py` for `G`; the `v_env`/`v_sys`
properties of `TemporalLayer` for `V`; `AtemporalInvariantLayer` for `M`;
`DeductiveRoutingGate` for `P`. The `Σ` notation itself appears only in the paper —
the code expresses it as module boundaries.

### `x(t)` — the current state

Three numbers in this implementation: solvency, reserve, load. The paper writes it
as a vector because the argument does not depend on there being three.

*Chess:* the position on the board. Not the position three moves ago — that is a
different symbol, and confusing the two is exactly the failure `C1` exists to catch.

*Code:* `TemporalLayer.x` returns a `GroundState`; `GroundState.vector` is the tuple.
It changes only through `TemporalLayer.commit`, which only the sandbox calls.

### `v_env` — how fast reality is moving

Measured as the rate of change of the state, not as an ambient clock read. In the code it is
derived from how far the state actually moved over the last few ticks.

*Chess:* how fast your opponent is moving. In bullet, `v_env` is high even if you are
thinking perfectly well.

*Code:* `TemporalLayer.v_env` (`gps/layers.py`). It is fed into the gate through
`GateSnapshot.v_env`.

### `v_sys` — how fast the system is moving

The rate at which the system evaluates predicates and updates pointers — its own
throughput, not the world's.

*Chess:* how quickly you can evaluate candidate moves. `v_sys < v_env` means the
position is outrunning your calculation, which is the definition of being behind on
the clock.

*Code:* `TemporalLayer.v_sys`, fed in as `GateSnapshot.v_sys`. `C2` compares the two
and `CA4` puts a floor under `v_sys` so a collapsed value cannot silently pass.

### `M_i` — one invariant model

A rule the system treats as permanently true: "solvency never goes below zero",
"the reserve floor is never crossed". The benchmark scenario has exactly two, `M1`
(the outer envelope) and `M2` (which additionally protects a sub-box).

*Chess:* one principle you hold fixed — "do not open the king file". It is not a
preference to be traded off. It is either satisfied or the position is not playable.

*Code:* `gps/models.py::InvariantModel`. The two concrete instances are built in
`gps/scenario.py` as `SOLVENCY_ENVELOPE` (`M1`) and `PROTECTED_CORE` (`M2`).

### `∂M_i` — the boundary of a rule

The region where the rule holds. For `M1` that is a box: solvency in [0, 1000],
reserve in [0, 100], load in [0, 100].

*Chess:* the set of positions where your principle still applies. "Don't open the
king file" stops being meaningful once the king has already moved.

*Code:* `InvariantModel.domain`, a tuple of `Bound` objects with `contains()` and
`clamp()`. `M2` also carries `protected`, a sub-box that is *inside* the rule's
domain but forbidden — that is what makes the adversarial lure a real trap rather
than an out-of-range error.

### `∂M_i/∂t = 0` — rules do not change

The central claim, and the one that separates this model from Bayesian updating.
When the world stops fitting a rule, the rule is not revised. The pointer moves to a
different rule instead. The library may grow — a new manifold can be appended — but
no existing manifold is ever edited.

*Chess:* you do not rewrite your principles during the game because you blundered.
You switch to a plan that fits the position you actually have.

*Code:* enforced three ways. `InvariantModel` is a frozen Pydantic model, so
assignment raises. `AtemporalInvariantLayer.digest()` hashes the library, and
`Sandbox._assert_atomic` re-checks that hash after every reverted probe — a mutation
would raise `AtomicityViolation`. `AtemporalInvariantLayer.route_to()` changes only
the active index. The test `test_manifolds_are_immutable` pins all of it.

### `∂M_safe` — the intersection of all rules

Every rule at once. A state is committable only if it satisfies all of them.

*Chess:* the squares that satisfy every principle simultaneously — legal, safe, and
consistent with your plan. One principle violated means the square is not playable,
however good it looks otherwise.

*Code:* `AtemporalInvariantLayer.safe_envelope()` returns the intersection;
`contains()` and `violations()` do the membership test. `M2`'s protected box is
subtracted rather than intersected, so "inside every domain, outside every protected
box" is the real predicate — see `DeductiveRoutingGate._encode`, `C3`.

### `P(x)` — the gate decision

The function that returns SAT or UNSAT. Note it is a decision about a *transition*,
not about a state: "may this change happen?" rather than "is the current situation
fine?" The current situation is always fine by construction, because nothing illegal
was ever committed.

*Chess:* "is this move playable?" — asked before you touch the piece.

*Code:* `DeductiveRoutingGate.evaluate(GateSnapshot) -> GateResult`. The result
carries `sat`, a per-condition dict, an `unsat_core`, and a `failed` property listing
every violated condition. `evaluate_vector()` is a convenience wrapper that builds
the snapshot for you.

### `C1`–`C5` — the five questions

All five must be yes. Each is a separate boolean literal inside one Z3 query, so the
gate is a conjunction, not five sequential if-statements — that is what makes the
"which ones failed" answer exact rather than order-dependent.

| | Question | Chess | Code |
|---|---|---|---|
| `C1` | Is the channel open and is the information fresh? | Are you looking at the board, or at the position from three moves ago? | `coupled` and `age <= tau_stale` |
| `C2` | Can you keep up? `v_sys >= v_env` | Can you calculate as fast as the position demands? | velocity comparison, plus the `CA4` floor |
| `C3` | Will the move you are *about to make* land inside `∂M_safe`? | Check the destination square before you move, not after | the predicted post-state against every manifold |
| `C4` | Is this probe affordable? `ε <= ε_max`, inside the rolling window | Can you spend this much clock on this move? | `eps_cap`, `eps_window_budget`, `eps > 0` |
| `C5` | Are you permitted to try a speculative probe at all? | May you play a probing move without being certain? | `snapshot.probe_permitted` |

`C3` deserves emphasis because it is the one that changed. It evaluates
`x(t) + Δ_pred`, the state you would be in *after* the move — not `x(t)`, the state
you are in now. Checking the present would be vacuous: the sandbox guarantees the
present is legal, so the test could never fail. In the code this is
`GateSnapshot.predicted` and the `post_state` property; `GatedAgent` passes
`current + delta`. Get this wrong and `C3` becomes dead code that costs a solver call
and never fires.

*Code for all five:* `DeductiveRoutingGate._encode` builds the five literals;
`evaluate` asks Z3 whether their conjunction is satisfiable. `CONDITION_TITLES` holds
the display names.

### `CA1`–`CA4` — the long-horizon rules

The five conditions are all local: they ask whether *this* move is acceptable. A
system can pass all five on every move and still die over 240 of them. The four
completeness axioms fix that. Two constrain capacity directly, two are embedded
inside the responses.

- **`CA1` — rolling replenishment.** Spending is budgeted over a moving window, not
  over a lifetime. `Σε` over the last 40 ticks plus the next probe must fit inside
  48 ε.
  *Chess:* you get an increment, not a lump sum. Burning 30 seconds on one move is
  survivable; burning 30 seconds on each of ten moves is not.
  *Code:* `GateConfig.eps_window`, `eps_window_budget`, and
  `AtomicFlashLoanEvaluator.rolling_burn()`.

- **`CA2` — gain-capped control.** A corrective step is capped at `δ_max` in
  magnitude, preserving direction.
  *Chess:* when you retreat, you retreat one square, not the whole piece across the
  board. Overcorrection is its own blunder.
  *Code:* `FeedforwardRouter._cap()`, using `models.DELTA_MAX` (40.0) through the
  `delta_max` property.

- **`CA3` — safe-envelope projection.** Avoidance projects the state onto the
  intersection of all active boundaries rather than onto any single one.
  *Chess:* when you step out of danger, you step to a square that is safe by every
  principle at once, not just the one you were thinking about.
  *Code:* `FeedforwardRouter._active_avoidance()` using
  `AtemporalInvariantLayer.safe_envelope()`.

- **`CA4` — routing capacity floor.** `v_sys` has a hard lower bound, so a decayed
  routing speed cannot pass `C2` by comparing favourably against a momentarily
  stationary world.
  *Chess:* you must keep some minimum calculation rate. "I'm not thinking at all,
  but neither is my opponent" is not a stable equilibrium.
  *Code:* `GateConfig.v_sys_floor` (`models.V_SYS_MIN`, 1.0), asserted inside the
  `C2` literal.

### `T1`–`T4` — the four responses

When the gate says no, the system does not retry blindly and does not halt. A fixed
priority order picks exactly one response, so identical failures always produce
identical reactions — determinism is the point, not variety.

| | Response | What it does | Chess | Code |
|---|---|---|---|---|
| `T1` | Temporal delay | Buffers, waits, re-reads; bounded by a watchdog | Think longer; let the position clarify | `FeedforwardRouter._temporal_delay` |
| `T2` | Causal inversion | Reverses the plan and retries smaller, capped by `CA2` | You were about to blunder — retreat instead | `FeedforwardRouter._causal_inversion` |
| `T3` | Narrative absorption | Reframes the divergence symbolically; keeps the rules intact | Rationalise the position instead of acting on it | `FeedforwardRouter._narrative_absorption` |
| `T4` | Active avoidance | Throttles and steers away, projected by `CA3` | Do not play into that; step to a safe square | `FeedforwardRouter._active_avoidance` |

*Selection:* `FeedforwardRouter.select()` walks `ROUTING_TABLE` in the paper's
priority order and returns the first matching mode. The table is a single tuple, so
the priority order is readable at a glance and testable in isolation.

> **A discrepancy that used to be here.** Earlier prints of §5 attributed `T3` to
> `C1` and `T2` to `C5` or `C4`. The implementation routes `C1 → T1 TemporalDelay`,
> `C5 → T3 NarrativeAbsorption`, `C4 → T2 CausalInversion`, and the vendored
> specification now says so. The code's assignment is the deliberate one: the comment
> above `ROUTING_TABLE` argues that when probing is not permitted (`C5`), an inversion
> that "retries smaller" is not available, so the divergence has to be absorbed, and
> the mapping is pinned by `tests/test_invariants.py`. If you hold an older PDF, that
> is the difference.

### `ε` — what a probe costs

Every probe costs something irreversible. In this implementation the cost is
`0.5 + 0.06 × ‖Δ‖`: a fixed fee plus a term proportional to how far the state moves.

*Chess:* seconds off the clock. They do not come back. The board may end up
unchanged after a bad line of calculation, but the time is still gone.

*Code:* `AtomicFlashLoanEvaluator.fee()`; the running total is `burned`, and each
`ProbeOutcome` reports its own `epsilon`.

### `ε_max` — the per-probe ceiling

No single probe may cost more than this. It is the line between "expensive" and
"existential".

*Chess:* the most clock you can spend on one move without losing on time later.
Cross it and every move becomes unaffordable, which is the paralysis cliff.

*Code:* `gps/scenario.py::EPS_CAP` (12.0), threaded into `GateConfig.eps_cap` and
enforced in both `C4` and `AtomicFlashLoanEvaluator.probe` — the sandbox refuses
before touching live state.

### `δ_max` — the largest corrective step

Bounds how hard the system may steer when it decides to steer.

*Chess:* the largest retreat you may make in one move. It stops panic from becoming
a worse position than the threat.

*Code:* `gps/models.py::DELTA_MAX` (40.0), exposed as `FeedforwardRouter.delta_max`,
applied in `_cap()`.

### Two words that are not symbols but matter

- **Ruin** — a committed state that sits outside `∂M_safe`. Counted as `violations`
  in the ledger and priced at 50 ε per cycle by `RUIN_PENALTY`. "Ruin events" counts
  *entries* into ruin, which is a different number from ruin *cycles*; the
  baselines show 17 violation cycles but only 4 entries.
- **Atomic sandbox** — the thing that actually enforces `∂M_safe`. It simulates the
  transition off to the side, checks the result, and only then commits. If the check
  fails it reverts, charges the fee, and asserts that neither the state nor the
  manifold library drifted. This is the component that guarantees zero ruin, and it
  is worth remembering when reading claims about which condition provides safety.

---

## 4. Guided reading order for `gps/`

Read in this order. Each file depends only on the ones above it, so you never have
to hold a forward reference in your head.

**1. `gps/models.py` (386 lines) — the nouns.**
Start with `Bound`, `InvariantModel`, `GroundState`. Then `GateResult` and
`RoutingMode`. Skip `LedgerSummary` on the first pass; come back when you care about
accounting. If you only read one thing, read `InvariantModel.contains()` — the whole
model is downstream of that five-line idea.

**2. `gps/layers.py` (267 lines) — the two layers.**
`TemporalLayer` is the live one: `observe`, `commit`, `v_env`, `v_sys`.
`AtemporalInvariantLayer` is the frozen one: `contains`, `safe_envelope`,
`route_to`, `digest`. Note that `route_to` moves an index and `digest` proves nothing
else moved.

**3. `gps/gate.py` (292 lines) — the five questions.**
`GateSnapshot` is the evidence, `GateConfig` the thresholds. Read `_encode` slowly:
five literals, one conjunction. Then `evaluate`, and pay attention to how `failed` is
recovered by re-checking each literal — the Z3 unsat core is a *sufficient* reason,
not the complete one, and routing needs the complete one.

**4. `gps/sandbox.py` (173 lines) — the enforcement.**
`probe()` is the whole story: refuse if too expensive, simulate off to the side,
check, commit or revert, charge, assert atomicity. `_assert_atomic` is the line that
makes "non-destructive" checkable rather than aspirational.

**5. `gps/unsat_router.py` (214 lines) — the four responses.**
`ROUTING_TABLE` first, then `select`, then the four private methods. `_cap` is the
whole of `CA2`; `_active_avoidance` is the whole of `CA3`.

**6. `gps/engine.py` (528 lines) — the loop, and the two controls.**
`GatedAgent._step` is the GPS loop: observe, gate, probe, route. Then read the two
baselines — they exist so the comparison is honest, and `ClampedBaselineAgent` is the
one that matters, because it already does most of what a reasonable engineer would
build without this paper.

**7. `gps/middleware.py` (473 lines) — the same gate around a tool call.**
Optional on a first read. It is the bridge that lets the gate wrap an LLM tool call
(`gated_tool`, `GatedToolResult`), and it demonstrates that the mechanism is not
specific to the benchmark.

**8. `gps/scenario.py` (104 lines) and `gps/environment.py` (172 lines) — the wiring
and the weather.** Read last. `scenario.py` is where `M1`, `M2` and `ε_max` get their
concrete values; `environment.py` generates the five disturbance kinds (spike, trap,
overload, dropout, drift) that make the benchmarks adversarial.

Then the benchmarks, in the order `run_comparison.py` → `run_ablation.py` →
`run_stuck_false.py` → `run_epsilon_sweep.py`, which is also the order in which the
argument builds.

---

## 5. The four experiments in plain English

All four are deterministic: fixed seeds, no wall clock, no network, no model calls.
Re-running gives byte-identical output.

### 5.1 Priced-Ruin Benchmark — `benchmarks/run_comparison.py`

**Question:** against two reasonable baselines, does the gated loop actually do
better?

**Setup:** 240 ticks, seed 7, with adversarial drift and shocks. Three agents run on
identical telemetry with identical manifold definitions. The naive baseline blocks on
the outer envelope only. The clamped baseline additionally clamps every step into
that envelope and enforces a fixed per-step budget — so it is not a strawman, and
beating it is the real test.

**Result:**

| | Naive | Clamped | GPS |
|---|---:|---:|---:|
| Invariant violation cycles | 17 | 17 | **0** |
| Ruin events (entries into ruin) | 4 | 4 | **0** |
| Net cost per valid commit | 7.46 ε | 6.53 ε | **1.08 ε** |
| Valid commits | 155 | 185 | 146 |

**What it shows:** the gated loop trades 39 valid commits for zero ruin and a 6.0×
to 6.9× lower cost per valid commit. Both baselines "work" until a trap episode
appears, and then they walk straight into the protected box because neither checks
where the move lands before making it.

### 5.2 The 2⁵ Ablation — `benchmarks/run_ablation.py`

**Question:** which of the five conditions actually earn their place?

**Setup:** all 32 subsets of the five conditions, 20 seeds, 240 ticks each — 640
runs. A disabled condition is treated as *satisfied*, which is the right convention
for attribution: the question is what the gate loses without a term.

**Result:** full gate 157.6 ε ruin-adjusted. No gate at all: 236.1 ε. Best subset:
`C3+C4+C5` at 155.8 ε, within 1.2% of the full gate. `C3` alone is the cheapest
single condition at 198.1 ε; `C2` alone is *worse than no gate* at 240.1 ε.

**What it shows:** two things, and the second is uncomfortable. First, `C3` is the
workhorse — removing it costs 27.2 ε per run and reintroduces 17.9 atomic reverts.
Second, **ruin is 0.00 in every one of the 32 subsets, including no gate at all.**
The ablation therefore cannot show that any single condition prevents ruin. That is
not a flaw in the experiment; it is the experiment reporting that the sandbox is
doing the safety work, and the gate is doing the economics.

### 5.3 Forced-False Sensitivity — `benchmarks/run_stuck_false.py`

**Question:** the ablation disabled a condition by treating it as satisfied. What if
a condition is *stuck off* — permanently false, never satisfiable? That is what a
"necessary condition" claim actually asserts, and it is a different question.

**Setup:** six configurations (control plus one condition pinned to false), 20
seeds, 240 ticks. The term stays in the conjunction but is pinned at ⊥, so the gate
can never return SAT.

**Result:**

| Condition | Ruin | Deadlock cycles | Valid commits | Route taken |
|---|---:|---:|---:|---|
| none (control) | 0.00 | 0.00 | 145.8 | TemporalDelay |
| C1 pinned ⊥ | 0.00 | 211.9 | 0.0 | TemporalDelay |
| C2 pinned ⊥ | 0.00 | 211.9 | 0.0 | TemporalDelay |
| C3 pinned ⊥ | 0.00 | 0.00 | 0.0 | ActiveAvoidance |
| C4 pinned ⊥ | 0.00 | 0.00 | 0.0 | CausalInversion |
| C5 pinned ⊥ | 0.00 | 232.0 | 0.0 | NarrativeAbsorption |

**What it shows:** the division of labour, cleanly. Ruin is 0.00 in every row —
the sandbox holds even when the gate is crippled. What breaks is *throughput*: pin
`C1`, `C2` or `C5` and the loop stops committing entirely, spending 212–232 cycles
per run in open-loop stasis. Pin `C4` and it stalls at idle cost with no probe ever
affordable. Pin `C3` and it is perfectly safe, perfectly free, and perfectly
useless.

So: the sandbox provides safety, `C3` provides cheapness, and `C1`–`C5` together
provide liveness.

### 5.4 The ε_max Paralysis Cliff — `benchmarks/run_epsilon_sweep.py`

**Question:** is "execution paralysis" a gradual degradation or a discontinuous
transition?

**Setup:** sweep the per-probe ceiling from 20.0 down to 1.5 across stress regimes
and count which operator fires.

**Result:** at `ε_max = 3.0`, avoidance dominates (20.2 cycles) and inversion is rare
(6.1). At `ε_max = 1.5`, the numbers invert: avoidance collapses to 2.1 while
inversion surges to 71.2 — more than elevenfold.

**What it shows:** a genuine phase transition, not a slope. Above the threshold, cost
constraints are loose and the system deals with boundary threats. Below it, every
probe looks unaffordable, cost dominates the priority ladder, and the system locks
into `T2` — it keeps trying to act and keeps being told it cannot afford to. That is
the mechanism the paper claims underlies procrastination, and in this model it is a
cliff you can locate to two significant figures.

---

## 6. What to read if you only have ten minutes

1. `gps/models.py::InvariantModel.contains` — the frozen-rule idea.
2. `gps/gate.py::DeductiveRoutingGate._encode` — the five questions, and the `C3`
   comment explaining why it checks the predicted state.
3. `gps/sandbox.py::AtomicFlashLoanEvaluator.probe` — commit or revert, with the
   cost charged either way.
4. `gps/unsat_router.py::ROUTING_TABLE` — four responses, one priority order.
5. `README.md` §6.3 and §6.7 — the two ablation results, side by side.

The claim that survives all four experiments is narrower than the paper's abstract
and more interesting than a slogan: a system can have perfectly preserved invariants
and still be useless, because preservation and liveness are different problems solved
by different components. The sandbox solves the first. The five-condition conjunction
solves the second. Confusing them is what makes people believe a gate is a safety
mechanism when it is really a cost mechanism.


---

## Time: modeled versus ambient

The framework needs time and cannot be stated without it. `C1` says how old a sample is.
`C2` compares two rates. `ε` is a cost. `τ` is a horizon. Strip the temporal layer out and
`C1` and `C2` stop meaning anything.

What the library must not do is *read* a clock. A clock read is a hidden input: the same
program then produces different results on different machines, and the benchmark suite
loses the reproducibility it depends on. So the rule is narrower than "no time":

- **Modeled time** — tick index `t`, staleness `age`, horizon `τ`, rates `v_env` and
  `v_sys`, cost `ε` — is an explicit input, and the framework is meaningless without it.
- **Ambient time** — `time.time()`, `datetime.now()` called from inside `gps/` — is
  forbidden, because the model cannot see it.

The clock lives at the edge, as a sensor. A harness measures elapsed real time and hands
it in as evidence; the model cannot tell the difference, and the result stays reproducible
because the harness records what it fed in.

Put in the author's terms: the temporal layer is *timeless* — it is a coordinate, not a
clock — but acting within it must be *timely*, and timeliness can only be judged against
a reference. The layer does not need a clock. The act does.
