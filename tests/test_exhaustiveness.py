"""Is the OS's failure vocabulary covered by the five conditions?

The claim under test is mechanical: every constant in `errno` lands in exactly one
bucket, and the buckets are the five conditions plus two named exclusions. A residue
would be a sixth condition or a broken claim. The first run of this file found one
(`ENOBUFS`, listed in the capacity family but missing from `C3`), which is the
argument for doing it this way rather than in prose.
"""

from __future__ import annotations

import errno

import pytest

from gps.analysis.errno_map import (
    BUCKETS,
    CAPACITY,
    CONDITIONS,
    EXCLUSIONS,
    all_constants,
    duplicated,
    residue,
    unknown_to_platform,
)


def test_nothing_is_unclassified():
    assert residue() == frozenset()


def test_nothing_is_double_counted():
    assert duplicated() == frozenset()


def test_the_table_does_not_name_constants_this_platform_lacks():
    assert unknown_to_platform() == frozenset()


def test_capacity_is_a_subset_of_the_boundary_condition():
    """Every capacity error is a boundary violation, and the law is `obligation ≤ capacity`."""
    assert CAPACITY <= BUCKETS["C3"]


def test_every_bucket_is_used():
    for bucket, names in BUCKETS.items():
        assert names, f"{bucket} is empty — the classification is not doing work"


def test_the_boundary_condition_dominates():
    """Most of what an OS refuses is a boundary, not a rate or a budget."""
    assert len(BUCKETS["C3"]) == max(len(v) for v in BUCKETS.values())
    assert len(BUCKETS["C3"]) / len(all_constants()) > 0.45


def test_c4_is_almost_absent():
    """The finding: the OS budgets actions (C3) but almost never budgets deliberation.

    Exactly one constant out of 133 is a deliberation-budget failure. Four conditions
    are found in nature; `C4` has to be installed. That is why a bound on `ε` is a
    design decision rather than an observation.
    """
    assert len(BUCKETS["C4"]) == 1
    assert len(BUCKETS["C4"]) / len(all_constants()) < 0.01


def test_both_exclusions_are_populated():
    """The exclusions are principled, not a dumping ground."""
    assert len(BUCKETS["PRECONDITION"]) >= 10
    assert len(BUCKETS["WORLD_FAULT"]) >= 3


def test_every_condition_has_a_witness():
    for condition in CONDITIONS:
        assert BUCKETS[condition], f"{condition} has no errno witness"


def test_obsolete_constants_are_listed_not_hidden():
    """Constants with no defined modern semantics are named, so the residue is honest."""
    assert len(BUCKETS["OBSOLETE"]) > 0
    assert set(EXCLUSIONS) == {"PRECONDITION", "WORLD_FAULT", "OBSOLETE"}


@pytest.mark.parametrize("name", sorted(CAPACITY))
def test_capacity_members_are_real_constants(name):
    assert isinstance(getattr(errno, name), int)
