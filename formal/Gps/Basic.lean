/-
The five conditions, as the paper states them.

This file is a readiness check, not a development: it asks whether Definition 1 and Table 1
close as definitions before any proof is attempted. Where the prose left a choice open, the
choice is marked `NOTE` and the README records what it cost.

Prices, ages and rates are `Nat` here. The paper uses `ℝ≥0`; no statement below compares
numbers except through order, so nothing is lost, and staying off Mathlib keeps the toolchain
to a single download.
-/

namespace Gps

/-- Frame rates. The paper calls these frame properties and the implementation reads them off
the snapshot; that divergence is the first note in the README. -/
structure Rates where
  v_env : Nat
  v_sys : Nat

/-- Definition 1. A frame: a bounded region, an invariant region inside it, a price, and the
thresholds the conditions compare against. The bounding projection is not a field: the gate
refuses a proposal rather than projecting it, and the only projection in the implementation
belongs to the ungated baseline. -/
structure Frame (Ω : Type) where
  S : Ω → Prop
  M : Ω → Prop
  M_sub_S : ∀ x, M x → S x
  /-- The declared price ε, read off the post-state the proposal asserts. -/
  eps : Ω → Nat
  /-- Table 1's cost ceiling `Men`. -/
  budget : Nat
  /-- C1's staleness tolerance τ. -/
  tau : Nat
  /-- C2's routing floor `v_min`. -/
  v_min : Nat
  rates : Rates

/-- Definition 2. A proposal: the post-state it asserts, and whether a probe is permitted. -/
structure Proposal (Ω : Type) where
  x' : Ω
  probe : Bool

/-- What the gate consults about the world at one instant. Kept separate from `Proposal`
because the whole asymmetry turns on which conditions may read it. -/
structure Evidence where
  age : Nat
  coupled : Bool

variable {Ω : Type}

/-- Table 1, C1: freshness. `coupled ∧ age ≤ τ`. -/
def C1 (f : Frame Ω) (e : Evidence) : Bool :=
  e.coupled && decide (e.age ≤ f.tau)

/-- Table 1, C2: rate. `v_sys ≥ v_env` and `v_sys ≥ v_min`.

NOTE: the paper's proof of the asymmetry needs C2 to be constant across proposals, so it
cannot take a `Proposal` at all. This signature is the mechanised form of that claim. -/
def C2 (f : Frame Ω) : Bool :=
  decide (f.rates.v_env ≤ f.rates.v_sys) && decide (f.v_min ≤ f.rates.v_sys)

/-- Table 1, C3: invariant. `x' ∈ M`.

`Decidable` membership has to be carried in the frame, since `M` is an arbitrary set. -/
def C3 (f : Frame Ω) [DecidablePred f.M] (p : Proposal Ω) : Bool :=
  decide (f.M p.x')

/-- Table 1, C4: budget. `ε(p) ≤ Men`, per-tick ceiling; the sliding window CA1 is not
modelled here because no theorem in the paper uses it. -/
def C4 (f : Frame Ω) (p : Proposal Ω) : Bool :=
  decide (f.eps p.x' ≤ f.budget)

/-- Table 1, C5: atomicity. `probe_permitted`. -/
def C5 (p : Proposal Ω) : Bool :=
  p.probe

/-- Definition 3. The gate is the conjunction. -/
def gate (f : Frame Ω) [DecidablePred f.M] (e : Evidence) (p : Proposal Ω) : Bool :=
  C1 f e && C2 f && C3 f p && C4 f p && C5 p

/-- Definition 4. A proposal is admissible iff the gate is satisfiable, here written as the
conjunction holding. -/
def Admissible (f : Frame Ω) [DecidablePred f.M] (e : Evidence) (p : Proposal Ω) : Prop :=
  gate f e p = true

end Gps
