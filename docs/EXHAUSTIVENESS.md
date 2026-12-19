# Are five conditions enough?

This is the question the paper cannot answer by assertion. It is answered here by
enumeration.

## Method

`errno` is an externally maintained vocabulary of the ways an operation can fail:
133 constants on this platform, written by the people who built the OS, with no
knowledge of this framework. If the five conditions are exhaustive over admissibility,
every one of those 133 lands in exactly one bucket. If one does not, that is a sixth
condition or a broken claim.

The classification lives in `gps/analysis/errno_map.py` and is checked by
`tests/test_exhaustiveness.py`. Run it:

```
python -m gps.analysis.errno_map
```

## Result

| bucket | count | share | meaning |
|---|---|---|---|
| `C3` boundary | 69 | 51.9% | the transition leaves the invariant region |
| `C1` staleness | 23 | 17.3% | the snapshot or the link is no longer valid |
| `C2` rate | 7 | 5.3% | the system cannot proceed at the world's rate |
| `C5` interruption | 4 | 3.0% | the operation was interrupted or cannot be undone |
| **`C4` deliberation** | **1** | **0.8%** | **the check itself is unaffordable** |
| `PRECONDITION` | 14 | 10.5% | malformed request — prior to the gate |
| `WORLD_FAULT` | 4 | 3.0% | the substrate misbehaved — outside the decision |
| `OBSOLETE` | 11 | 8.3% | no defined modern semantics |
| **residue** | **0** | | |

Of the 69 boundary errors, **17 are capacity errors** — `ENOSPC`, `ENOMEM`, `EDQUOT`,
`EMFILE`, `EFBIG`, `ENOBUFS`, `EOVERFLOW`, and ten more. That is 12.8% of the entire
vocabulary, and every one is literally `obligation > capacity`. The universal form of
`M` is not a hypothesis imposed on the data; it is the largest recognisable family in
the OS's own list.

## The finding that matters

**`C4` is almost absent from nature.** One constant out of 133 — `ETIMEDOUT` — is a
failure to afford *deliberation*. Every other budget in the list is a budget on
*acting*: bytes, descriptors, locks, disk. The OS bounds what you may do; it does not
bound what it costs you to find out whether you may.

That is the empirical form of something the paper argues philosophically. Four of the
five conditions are **found**: real systems already have freshness, rate, boundary and
atomicity checks, because a system without them does not survive. `C4` is **installed**.
A bound on `ε` is a design decision, and it is the only one of the five that has to be
chosen rather than discovered.

It also explains why the third essay is about *imposing* a bound. There is nothing in
the environment to copy from.

## The two exclusions, and why they are not cheating

`PRECONDITION` (14 constants) — `EINVAL`, `EFAULT`, `EBADF`, `ENOSYS`. These say the
request was malformed. The gate quantifies over well-formed proposals; a malformed one
is not a proposal, so it never reaches the five conditions. This is a typing
precondition, not an admissibility condition.

`WORLD_FAULT` (4 constants) — `EIO`, `EUCLEAN`, `EREMOTEIO`, `ERFKILL`. These say the
substrate lied. No decision procedure can be correct about a world that does not
behave as declared; the framework's answer is the residue argument — a frame cannot
see what it cut away — not a sixth condition.

`OBSOLETE` (11 constants) — `EL2HLT`, `ENOANO`, `EADV` and friends. These survive in
headers with no defined modern semantics. They are listed rather than dropped, because
silently excluding the awkward cases is how an exhaustiveness argument becomes a story.

## What would refute this

One constant that is a genuine admissibility failure, in the modern vocabulary, and
fits none of the five. The residue count is the number to watch, and it is zero.

The weaker point, stated plainly: `errno` is a taxonomy of *operation failure*, not of
all possible failure. It cannot prove that no sixth condition exists anywhere — only
that a large, independent, practically-motivated vocabulary is fully covered by five.
That is stronger than an argument and weaker than a proof, and it is described as such.
