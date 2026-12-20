"""Audit a failure vocabulary against the eight categories.

The paper's partition claim is that every failure in a vocabulary falls under one of the five
conditions or one of three exclusions, with a stated reason and nothing left over. That claim
is about a vocabulary, so it can be checked for any vocabulary, not only the two this work
happened to choose. The tables stay where the data lives; what belongs here is the audit.

An entry names a bucket and a reason. The audit answers three questions a partition claim has
to survive: is anything unclassified, does every exclusion carry a reason, and which entries
fit more than one bucket. The last is not a defect. A code that reads as two buckets is an
adjudication, and the point of recording it is that the reading is a decision rather than a
discovery.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

CONDITIONS = ("C1", "C2", "C3", "C4", "C5")
EXCLUSIONS = ("precondition", "substrate", "obsolete")
RESIDUE = "residue"
CATEGORIES = CONDITIONS + EXCLUSIONS


@dataclass(frozen=True)
class Entry:
    """One failure, its bucket, and why.

    ``also`` lists the other categories that read plausibly. An entry with a non-empty
    ``also`` is adjudicated: the partition still holds, but the placement was a judgement.
    """

    code: str
    bucket: str | None
    reason: str = ""
    also: tuple[str, ...] = ()


@dataclass(frozen=True)
class PartitionReport:
    """What the audit found. ``ok`` is the whole claim, in one field."""

    total: int
    counts: dict[str, int]
    residue: tuple[str, ...]
    unclassified: tuple[str, ...]
    unexplained: tuple[str, ...]
    adjudicated: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.residue and not self.unclassified and not self.unexplained

    def share(self, category: str) -> float:
        """Fraction of the vocabulary in one category."""
        return self.counts.get(category, 0) / self.total if self.total else 0.0


def audit(entries: Iterable[Entry], *, require_reason: bool = True) -> PartitionReport:
    """Classify a vocabulary and report everything the claim needs to be true.

    Raises ``ValueError`` for a bucket that is not one of the eight, because a typo silently
    read as residue would make the audit agree with itself for the wrong reason.
    """
    rows: Sequence[Entry] = tuple(entries)
    counts = {category: 0 for category in CATEGORIES}
    counts[RESIDUE] = 0

    residue: list[str] = []
    unclassified: list[str] = []
    unexplained: list[str] = []
    adjudicated: list[str] = []

    for row in rows:
        for other in (*row.also, row.bucket or ""):
            if other and other not in CATEGORIES and other != RESIDUE:
                raise ValueError(f"{row.code}: {other!r} is not a category")

        if row.bucket is None:
            unclassified.append(row.code)
            continue
        counts[row.bucket] += 1
        if row.bucket == RESIDUE:
            residue.append(row.code)
            continue
        if require_reason and not row.reason.strip():
            unexplained.append(row.code)
        if row.also:
            adjudicated.append(row.code)

    return PartitionReport(
        total=len(rows),
        counts=counts,
        residue=tuple(residue),
        unclassified=tuple(unclassified),
        unexplained=tuple(unexplained),
        adjudicated=tuple(adjudicated),
    )
