/-
The paper's propositions, attempted in the order of their difficulty.

Two of them are expected to be definitional, which is itself the finding: a proposition that
holds by `rfl` records a definition accurately and buys no assurance beyond it. The rest are
attempted with the weakest hypotheses the prose allows.
-/

import Gps.Basic

namespace Gps

variable {Ω : Type}

/-! ## The gate decides

Proposition 3 says `p` is admissible iff `P(p)` is satisfiable. With admissibility *defined*
as the conjunction holding, the proposition is the definition read backwards. -/

theorem decides (f : Frame Ω) [DecidablePred f.M] (e : Evidence) (p : Proposal Ω) :
    Admissible f e p ↔ gate f e p = true :=
  Iff.rfl

/-! ## Conditional soundness

Theorem 1: if `P(p)` holds and the parameters defining `M` are unchanged, the post-state is in
`M`. Under this encoding the second hypothesis is not needed, because `C3` is membership in
`M` and nothing else. It is needed only if `C3` is evaluated against a cached digest of `M`,
which is what the implementation does, and which the prose does not model. -/

theorem soundness (f : Frame Ω) [DecidablePred f.M] (e : Evidence) (p : Proposal Ω)
    (h : gate f e p = true) : f.M p.x' := by
  have h' : C1 f e = true ∧ C2 f = true ∧ C3 f p = true ∧ C4 f p = true ∧ C5 p = true := by
    simpa [gate, Bool.and_eq_true, and_assoc] using h
  exact of_decide_eq_true h'.2.2.1

/-! ## No proposal-level repair for C2

Theorem 2. `C2` takes no `Proposal`, so once it is false no choice of proposal moves it. The
prose's "among C1..C5, C2 alone" is not mechanised as a uniqueness claim: C1 is also unmoved
by a proposal, and the paper's own repair table puts C1's locus at the evidence. What is
mechanised is the claim the routing table rests on. -/

/-- Every admissible post-state lies in the bounded region. This is the one place `M ⊆ S` earns
its keep: because `M` is inside `S`, the projection is not needed to keep admitted states bounded.
It is the projection's own role, in refinement, that remains unproved. -/
theorem admissible_lands_in_the_bounded_region (f : Frame Ω) [DecidablePred f.M] (e : Evidence)
    (p : Proposal Ω) (h : gate f e p = true) : f.S p.x' :=
  f.M_sub_S p.x' (soundness f e p h)

theorem no_proposal_repairs_c2 (f : Frame Ω) [DecidablePred f.M] (e : Evidence)
    (h : C2 f = false) : ∀ p : Proposal Ω, gate f e p = false := by
  intro p
  simp [gate, h]

/-! ## The repair loci, by example

The paper's Table "Repair locus by predicate" is a table of existence claims: each condition
other than C2 can be moved by altering one coordinate. Each is discharged on a concrete frame. -/

/-- A frame in which every condition can be made true, so each can be broken deliberately. -/
def demoFrame : Frame Nat where
  S := fun _ => True
  π := id
  proj_idem := fun _ => rfl
  M := fun x => x ≤ 10
  M_sub_S := fun _ _ => trivial
  eps := fun x => x
  budget := 5
  tau := 2
  v_min := 1
  rates := { v_env := 2, v_sys := 9 }

instance demoFrameDecidable (x : Nat) : Decidable (demoFrame.M x) := by
  unfold demoFrame
  infer_instance

theorem c1_is_repaired_by_the_evidence :
    gate demoFrame ⟨3, true⟩ ⟨3, true⟩ = false ∧
    gate demoFrame ⟨1, true⟩ ⟨3, true⟩ = true := by
  decide

theorem c3_is_repaired_by_the_proposal :
    gate demoFrame ⟨0, true⟩ ⟨30, true⟩ = false ∧
    gate demoFrame ⟨0, true⟩ ⟨3, true⟩ = true := by
  decide

theorem c4_is_repaired_by_the_proposal :
    gate demoFrame ⟨0, true⟩ ⟨7, true⟩ = false ∧
    gate demoFrame ⟨0, true⟩ ⟨3, true⟩ = true := by
  decide

theorem c5_is_repaired_by_the_proposal :
    gate demoFrame ⟨0, true⟩ ⟨3, false⟩ = false ∧
    gate demoFrame ⟨0, true⟩ ⟨3, true⟩ = true := by
  decide

/-! ## Refinement safety

Proposition 4(i): with `M' = ρ⁻¹(M)`, a proposal is admissible in the refined frame iff its
image is admissible in the coarse one. Only the `C3` component is discharged here; the other
four are hypotheses of the proposition, and `C1`, `C2`, `C4`, `C5` do not mention the state. -/

structure Refines {Ω' : Type} (f' : Frame Ω') (f : Frame Ω) (ρ : Ω' → Ω) : Prop where
  pi_comm : ∀ x, ρ (f'.π x) = f.π (ρ x)
  /-- `M' = ρ⁻¹(M)`, written pointwise. -/
  M_eq : ∀ x, f'.M x ↔ f.M (ρ x)

theorem refinement_safety {Ω' : Type} (f' : Frame Ω') (f : Frame Ω) [DecidablePred f.M]
    [DecidablePred f'.M] (ρ : Ω' → Ω) (h : Refines f' f ρ) (p' : Proposal Ω') :
    C3 f' p' = C3 f ⟨ρ p'.x', p'.probe⟩ := by
  unfold C3
  by_cases hx : f'.M p'.x'
  · have hm : f.M (ρ p'.x') := (h.M_eq p'.x').mp hx
    simp [hx, hm]
  · have hm : ¬ f.M (ρ p'.x') := fun hm => hx ((h.M_eq p'.x').mpr hm)
    simp [hx, hm]

/-! ## Closure over a closed frame

Proposition 5: a reconciliation of `P(p) = ⊥` alters the evidence, the proposal, or the
evaluation time, with the evidence admitting two operations. The count is mechanised; the
completeness half (that nothing else is a reconciliation) is not, and cannot be without a
definition of reconciliation that the prose leaves implicit. -/

inductive Reconciliation where
  | refreshEvidence
  | reobserveEvidence
  | chooseProposal
  | deferEvaluation
  deriving DecidableEq

theorem every_reconciliation_is_one_of_four (r : Reconciliation) :
    r = .refreshEvidence ∨ r = .reobserveEvidence ∨
    r = .chooseProposal ∨ r = .deferEvaluation := by
  cases r <;> simp

theorem the_four_reconciliations_are_distinct :
    [Reconciliation.refreshEvidence, .reobserveEvidence, .chooseProposal,
      .deferEvaluation].Nodup := by
  decide

end Gps
