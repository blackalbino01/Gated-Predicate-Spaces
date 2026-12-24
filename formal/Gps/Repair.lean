/-
Two questions the formalisation asked and the prose answers implicitly.

1. Where do the rates live? The paper types `v_env` and `v_sys` as frame properties, and
   `gate.py` carries them on the snapshot, which is evidence. Under the paper's typing the
   asymmetry is a theorem. Under the implementation's typing it is not, because an evidence
   change repairs `C2`. Both are proved here, so the choice is visible rather than assumed.

2. Is the count of four reconciliations complete? Not as stated: a step that alters the evidence
   and the proposal at once repairs the gate and is none of the four. Completeness needs the
   restriction to one coordinate, and that restriction is a modelling decision, not a theorem.
-/

import Gps.Theorems

namespace Gps

variable {Ω : Type}

/-! ## Where the rates live -/

/-- Evidence as the implementation carries it: the snapshot, including the rates. -/
structure Snapshot where
  age : Nat
  coupled : Bool
  v_env : Nat
  v_sys : Nat

/-- `C2` under the implementation's typing: the rates arrive with the snapshot. -/
def C2snap (v_min : Nat) (s : Snapshot) : Bool :=
  decide (s.v_env ≤ s.v_sys) && decide (v_min ≤ s.v_sys)

/-- Under the paper's typing, no evidence or proposal move can repair `C2`: it takes neither. -/
theorem frame_typing_c2_admits_no_repair (f : Frame Ω) [DecidablePred f.M]
    (h : C2 f = false) : ∀ (e : Evidence) (p : Proposal Ω), gate f e p = false := by
  intro e p
  simp [gate, h]

/-- Under the implementation's typing, changing the evidence repairs it, so the asymmetry is not
a property of the code. The two snapshots differ only in `v_sys`. -/
theorem snapshot_typing_c2_is_repaired_by_the_evidence :
    C2snap 1 ⟨0, true, 2, 1⟩ = false ∧ C2snap 1 ⟨0, true, 2, 9⟩ = true := by
  decide

/-! ## The count of four, questioned -/

/-- A reconciliation acts on a state: evidence, proposal, evaluation time. -/
structure State (Ω : Type) where
  e : Evidence
  p : Proposal Ω
  t : Nat

/-- The coordinates a reconciliation may move. -/
inductive Coord where
  | evidence
  | proposal
  | time
  deriving DecidableEq

/-- Which coordinates each of the four operations is allowed to move. -/
def Reconciliation.touches : Reconciliation → Coord → Bool
  | .refreshEvidence, .evidence => true
  | .reobserveEvidence, .evidence => true
  | .chooseProposal, .proposal => true
  | .deferEvaluation, .time => true
  | _, _ => false

/-- An operation takes `s` to `s'` when it leaves every coordinate it does not touch alone. -/
def Reconciliation.alters (r : Reconciliation) (s s' : State Ω) : Prop :=
  (r.touches .evidence = false → s.e = s'.e) ∧
    (r.touches .proposal = false → s.p = s'.p) ∧
      (r.touches .time = false → s.t = s'.t)

/-- No operation of the four touches both the evidence and the proposal. -/
theorem touches_skips_evidence_or_proposal (r : Reconciliation) :
    r.touches .evidence = false ∨ r.touches .proposal = false := by
  cases r <;> simp [Reconciliation.touches]

/-- Completeness fails unless a reconciliation is restricted to one coordinate. A step that
changes the evidence and the proposal together can repair the gate, and it is none of the four,
which is why the paper's "and the total is four" is a definition of the operation set rather
than a consequence of the gate. -/
theorem completeness_needs_one_coordinate (s s' : State Ω)
    (he : s.e ≠ s'.e) (hp : s.p ≠ s'.p) : ¬ ∃ r : Reconciliation, r.alters s s' := by
  rintro ⟨r, h⟩
  rcases touches_skips_evidence_or_proposal r with ht | ht
  · exact he (h.1 ht)
  · exact hp (h.2.1 ht)

end Gps
