"""An unnamed failure is routed as a coupling failure, and that is a stated limitation.

The router is total: it never raises, and an input it does not recognise takes ``DEFAULT_MODE``,
which is the operator ``C1`` selects. So a model-versus-system mismatch -- the signal a residue
event produces, arriving as a disagreement rather than as a failed condition -- is deferred exactly
as a stale link would be. That is indistinguishable, downstream, from waiting for a signal that
cannot arrive.

The paper states this in Limitations. These assertions hold it: if the default becomes a refusal,
or stops coinciding with ``C1``, the sentence has to be rewritten rather than left standing.
"""

from __future__ import annotations

from gps.unsat_router import DEFAULT_MODE, ROUTING_TABLE, RoutingMode, FeedforwardRouter


def test_unnamed_failure_takes_the_default():
    assert FeedforwardRouter.select(["mismatch"]) is DEFAULT_MODE
    assert FeedforwardRouter.select(["not-a-condition"]) is DEFAULT_MODE
    assert FeedforwardRouter.select([]) is DEFAULT_MODE


def test_the_default_is_what_c1_selects():
    for condition, mode in ROUTING_TABLE:
        if condition == "C1":
            assert mode is DEFAULT_MODE
            break
    else:
        raise AssertionError("C1 is not in the routing table")


def test_a_named_condition_overrides_an_unnamed_one():
    assert FeedforwardRouter.select(["C3", "mismatch"]) is RoutingMode.ACTIVE_AVOIDANCE


def test_the_router_never_refuses():
    """Totality is the property; an unnamed failure is deferred, not rejected."""
    for failed in ([], ["mismatch"], ["zzz"], ["C1"], ["C2", "zzz"]):
        assert isinstance(FeedforwardRouter.select(failed), RoutingMode)
