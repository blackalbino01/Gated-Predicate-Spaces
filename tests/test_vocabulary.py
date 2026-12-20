"""Auditing a partition: the three ways a totality claim can fail.

The claim is that every failure lands in one of eight categories with a stated reason. These
tests check that the audit notices when one does not, and that a typo cannot be mistaken for a
residue.
"""

from __future__ import annotations

import pytest

from gps.vocabulary import CATEGORIES, Entry, audit


def _vocabulary() -> list[Entry]:
    return [
        Entry("ENOSPC", "C3", "obligation exceeds capacity"),
        Entry("EAGAIN", "C2", "rate, and also readable as staleness", ("C1",)),
        Entry("E2BIG", "precondition", "the request cannot be typed"),
        Entry("EWOULDBLOCK", "obsolete", "an alias with no modern semantics"),
    ]


def test_a_total_partition_holds():
    report = audit(_vocabulary())
    assert report.ok
    assert report.total == 4
    assert report.residue == () and report.unclassified == () and report.unexplained == ()
    assert sum(report.counts.values()) == report.total
    assert report.share("C3") == 0.25
    assert report.share("C4") == 0.0


def test_residue_is_reported_rather_than_hidden():
    report = audit([*_vocabulary(), Entry("ENEWTHING", "residue", "no reading found")])
    assert not report.ok
    assert report.residue == ("ENEWTHING",)
    assert report.counts["residue"] == 1


def test_an_unclassified_entry_is_a_gap_not_a_typo():
    report = audit([*_vocabulary(), Entry("EMYSTERY", None)])
    assert not report.ok
    assert report.unclassified == ("EMYSTERY",)
    assert report.residue == (), "not classifying is not the same as classifying as residue"


def test_a_bucket_that_does_not_exist_raises():
    with pytest.raises(ValueError):
        audit([Entry("ETYPO", "C9", "a bucket nobody defined")])
    with pytest.raises(ValueError):
        audit([Entry("ETYPO", "C3", "fine", ("C7",))])


def test_an_exclusion_without_a_reason_fails_the_audit():
    rows = [Entry("E2BIG", "precondition", "")]
    report = audit(rows)
    assert report.unexplained == ("E2BIG",)
    assert not report.ok
    assert audit(rows, require_reason=False).ok, "the requirement is a policy, not a fact"


def test_adjudications_are_recorded():
    report = audit(_vocabulary())
    assert report.adjudicated == ("EAGAIN",)
    assert set(report.counts) == set(CATEGORIES) | {"residue"}
