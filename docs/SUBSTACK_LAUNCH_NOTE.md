# Draft: launch note

*Draft — written with AI assistance (OpenHands) for review and rewriting in your
own voice before publishing. Numbers below are reproducible from the repository;
nothing here is a projection.*

---

## Gated Predicate Spaces, now with a working gate

I published a paper arguing that a predicate is not a description of the world
but a **gate on what a system is allowed to commit**. This week the gate runs as
code.

The repository is open source, offline, and depends on nothing but Python and a
SMT solver:

**github.com/&lt;you&gt;/gated-predicate-spaces**

```bash
pip install -r requirements.txt
python -m pytest tests -q              # 118 tests
python benchmarks/run_comparison.py    # baseline vs gated
python examples/tool_agent_demo.py     # LLM tool gating, no API key
```

### What is in the box

- **The gate.** Five conditions — temporal alignment, velocity matching,
  manifold preservation, bounded simulation cost, probe permission — compiled to
  Z3 and checked before every state transition.
- **The epsilon sandbox.** Every action is simulated on a shadow copy, verified
  against the post-conditions, then committed or rolled back. The flash-loan
  structure from §6 of the paper, made atomic.
- **The four UNSAT operators.** Delay, inversion, absorption, avoidance. When
  the gate says no, the loop does not halt and does not retry blindly; it routes.
- **A tool-call wrapper.** `@gated_tool` puts the same gate between a language
  model's tool call and its side effect, and returns structured steering
  feedback the model can act on — a smaller step, a deferral, a re-plan.

### The result that matters

240 ticks, identical adversarial telemetry, identical starting state:

| | un-gated | gated |
|---|---:|---:|
| cycles spent inside a ruined state | 17 | **0** |
| deadlock / infinite-loop cycles | 15 | **0** |
| ε per valid commit | 1.97 | **1.28** |
| valid commits | 155 | 142 |

Across 20 seeds and five horizons (60 to 1,600 ticks, 100 runs): **zero
violations, zero deadlocks** for the gated agent, in every run.

The un-gated baseline is not a straw man. It is given a perfect oracle for the
outer envelope and pays no verification cost — it simply has no concept of a
protected floor, no freshness check, no cost bound, and no routing. It still
ends every run in ruin.

### The four invariants I did not expect

The 1,600-tick runs exposed four failure modes that are invisible at 240 ticks,
and each is now a named, enforced invariant rather than a comment:

1. **Rolling replenishment budget.** A lifetime cost cap turns long runs into
   certain bankruptcy. The budget is a rolling window.
2. **Gain-capped inversion.** Counter-effort against a persistent lure is a
   positive feedback loop. The displacement is capped.
3. **Safe-envelope intersection.** Steering that projects onto the *active*
   boundary drifts into protected floors. It projects onto the intersection.
4. **Minimum routing floor.** Capacity that decays while idle makes deferral
   self-reinforcing. Capacity is a high-water mark with a floor.

These are the parts I would have gotten wrong without running the loop long
enough to watch it fail.

### What this is not

It is not evidence for the psychological or economic reading of the theory. It
is not a safety proof for any deployment. The environment is synthetic. What it
demonstrates is narrower and, I think, more useful: **the mechanism is total.**
Every state has a verdict, every verdict has a response, and the loop terminates
without ever writing outside the envelope it claims to protect.

### Read it

- Specification: `docs/Gated_Predicate_Spaces_Specification.pdf`
- Benchmark: `benchmarks/run_comparison.py --ticks 1600`
- The four operators: `gps/unsat_router.py`

If you want to break it, the fuzz tests in `tests/test_completeness.py` are the
place to start. Open an issue with the seed.

---

*Draft notes for you: add repository link, your name/handle, a note on what
prompted the tool-call wrapper, and decide whether to include the 100-run table
inline or link it. Suggested title alternatives: "The gate is the predicate",
"A predicate is a permission", "Shipping the gate".*
