"""The hypothesis the five conditions are conditioned on.

Each condition is a predicate on a proposal, evaluated before the act. None of them can
express whether the region the act is checked against is still the region when a state
committed under it is examined later. That is a property of the interval between ticks, not
of any proposal, so it is not a sixth condition: a sixth condition would be a predicate on
the same object the other five take, and this takes a different object.

The claim is therefore conditional, and this module is the second half of its hypothesis:

    five conditions hold of p, and the frame is stable between the commit of p and the
    next audit  =>  the standing state is still in M

Both halves are checkable. The loop checks the first by evaluating the gate; it checks the
second by comparing the parameters ``M`` is evaluated against from one tick to the next, and
attributing a breach that appears after such a move to the move rather than to the gate.

That attribution matters. Without it a breach is one number, and the paper can only say the
invariant held or did not. With it, a breach is either an admitted proposal that should have
been refused, or a region that moved under a state no act touched, and the two are counted
separately.
"""

from __future__ import annotations

from collections.abc import Mapping

FrameDigest = tuple[tuple[str, str], ...]


def digest(parameters: Mapping[str, object]) -> FrameDigest:
    """A comparable snapshot of the parameters an invariant is evaluated against."""
    return tuple(sorted((name, repr(value)) for name, value in parameters.items()))
