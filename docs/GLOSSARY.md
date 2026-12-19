# Symbols

Every symbol used in the paper, its formal meaning, and where the code implements it. If
this table and the code disagree, the code is correct and this table is a defect.

| symbol | formal meaning | code |
|---|---|---|
| `Σ = {G, V, M, P}` | the four domains: ground states, velocities, invariant models, pointers | `models`, `layers`, `gate` |
| `x(t) = ⟨s(t), m(t), p(t)⟩` | ground state at tick `t` | `models.GroundState.vector`, `.coupled` |
| `v_env` | rate at which the environment presents obligations | `layers.TemporalLayer.v_env` |
| `v_sys` | rate at which the system can discharge them | `layers.TemporalLayer.v_sys` |
| `v_min` | floor on `v_sys` under repair (`CA4`) | `GateConfig.v_min` |
| `M_i` | one invariant model, frozen | `models.InvariantModel` |
| `∂M_i` | the region where `M_i` holds | `InvariantModel.domain` (tuple of `Bound`) |
| `∂M_i/∂t = 0` | invariants are not rewritten | `ConfigDict(frozen=True)`, `AtemporalInvariantLayer.digest()` |
| `∂M_safe = ⋂ M_i` | intersection of every invariant | `layers.AtemporalInvariantLayer.safe_envelope` |
| `P(x) → {SAT, UNSAT}` | admissibility of a proposal at `x` | `gate.DeductiveRoutingGate.evaluate` → `GateResult` |
| `C1` | `t − t_last_fresh ≤ τ_stale` | `gate.CONDITION_NAMES[0]` |
| `C2` | `v_sys ≥ v_env ∧ v_sys ≥ v_min` | `gate.CONDITION_NAMES[1]` |
| `C3` | `x(t) ⊕ Δ_pred ∈ ∂M_safe` | `gate.CONDITION_NAMES[2]`, `GateSnapshot.predicted` |
| `C4` | `ε ≤ ε_max ∧ Σε_window ≤ ε_window` | `gate.CONDITION_NAMES[3]` |
| `C5` | `probe_permitted` | `gate.CONDITION_NAMES[4]` |
| `τ_stale` | staleness bound used by `C1` | `GateConfig.tau_stale` |
| `ε` | cost charged for one probe | `sandbox.AtomicFlashLoanEvaluator.fee` |
| `ε_max` | per-probe ceiling | `scenario.EPS_CAP` → `GateConfig.eps_cap` |
| `ε_window` | rolling spend ceiling (`CA1`) | `GateConfig.eps_window_budget` |
| `δ_max` | largest corrective step | `models.DELTA_MAX` → `FeedforwardRouter.delta_max` |
| `T1`–`T4` | the four operators for the UNSAT case | `models.RoutingMode`, `unsat_router.ROUTING_TABLE` |
| `CA1`–`CA4` | long-horizon completeness axioms | `models.COMPLETENESS_AXIOMS` |
| `HOLDS` / `VIOLATED` / `UNDETERMINED` | outcome of checking an observed row | `observation.Outcome` |

`C3` is evaluated on the predicted post-state `x(t) ⊕ Δ_pred`, not on `x(t)`. The sandbox
guarantees `x(t)` is legal, so a test on the present state could never fail.
