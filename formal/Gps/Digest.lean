/-
Soundness against a digest, which is what the implementation actually does.

`C3` in the implementation is checked against a recorded region, not the live one, and that is
where the measured failures live: the scheduler adapter's digest missed 142 of 367 moves. The
paper states soundness with a hypothesis ("the parameters defining `M` are unchanged") that
looks redundant and is not. This file shows it is exactly the hypothesis that makes the digest
safe, and exhibits the breach when it fails.
-/

import Gps.Basic

namespace Gps

variable {Ω : Type}

/-- The invariant region as recorded at some earlier tick: what the implementation calls a
digest. `C3` against a digest asks a question about the past. -/
structure Digest (Ω : Type) where
  taken_at : Nat
  M : Ω → Prop

/-- `C3` against a digest rather than the live region. -/
def C3d (d : Digest Ω) [DecidablePred d.M] (p : Proposal Ω) : Bool :=
  decide (d.M p.x')

/-- The gate with `C3` taken against a digest. -/
def gateD (f : Frame Ω) (d : Digest Ω) [DecidablePred d.M] (e : Evidence)
    (p : Proposal Ω) : Bool :=
  C1 f e && C2 f && C3d d p && C4 f p && C5 p

/-- Soundness survives the digest exactly when the digest still agrees with the live region. The
paper's hypothesis is a sufficient condition for that agreement, which is why the prose can state
the theorem without mentioning digests at all. -/
theorem digest_soundness (f : Frame Ω) (d : Digest Ω) [DecidablePred d.M] (e : Evidence)
    (p : Proposal Ω) (agree : ∀ x, d.M x ↔ f.M x) (h : gateD f d e p = true) : f.M p.x' := by
  have h' : C1 f e = true ∧ C2 f = true ∧ C3d d p = true ∧ C4 f p = true ∧ C5 p = true := by
    simpa [gateD, Bool.and_eq_true, and_assoc] using h
  exact (agree p.x').mp (of_decide_eq_true h'.2.2.1)

/-- Theorem 1 exactly as the paper states it. The paper's `C3` at tick `t` reads the region in
force at `t`, and its hypothesis is that the region does not move: `M_{t+1} = M_t`. Written with
the indexing in place, the hypothesis is not redundant, and the earlier `Gps.soundness` is the
degenerate case where both ticks read one region. Dropping the indexing, and thereby dropping the
hypothesis, was a mistake in the first encoding; this theorem is the repair. -/
theorem soundness_at_the_next_tick (f : Frame Ω) (m_now m_next : Ω → Prop) [DecidablePred m_now]
    (e : Evidence) (p : Proposal Ω) (stationary : ∀ x, m_now x ↔ m_next x)
    (h : gateD f ⟨0, m_now⟩ e p = true) : m_next p.x' := by
  have h' : C1 f e = true ∧ C2 f = true ∧ C3d (⟨0, m_now⟩ : Digest Ω) p = true ∧
      C4 f p = true ∧ C5 p = true := by
    simpa [gateD, Bool.and_eq_true, and_assoc] using h
  exact (stationary p.x').mp (of_decide_eq_true h'.2.2.1)

/-- A frame whose invariant region tightened from 20 to 10, which is what a parameter change
does to a live region. -/
def tightened : Frame Nat where
  S := fun _ => True
  π := id
  proj_idem := fun _ => rfl
  M := fun x => x ≤ 10
  M_sub_S := fun _ _ => trivial
  eps := fun _ => 0
  budget := 5
  tau := 2
  v_min := 1
  rates := { v_env := 2, v_sys := 9 }

/-- The digest, taken before the tightening, so it still believes the bound is 20. -/
def staleDigest : Digest Nat where
  taken_at := 0
  M := fun x => x ≤ 20

instance : DecidablePred staleDigest.M := fun x => by
  unfold staleDigest
  infer_instance

instance : DecidablePred tightened.M := fun x => by
  unfold tightened
  infer_instance

/-- The failure mode the scheduler adapter measured, mechanised: the stale digest admits a
post-state that the live region forbids, and every other condition passes. -/
theorem stale_digest_admits_a_breach :
    gateD tightened staleDigest ⟨0, true⟩ ⟨15, true⟩ = true ∧ ¬ tightened.M 15 := by
  decide

end Gps
