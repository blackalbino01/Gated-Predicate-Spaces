"""A snapshot's identity, so C1 can be decided rather than assumed.

$C_1$ refuses an act whose snapshot is stale, and the implementation reads staleness as an age
bound: evidence is fresh while ``a <= tau``. Age is a proxy. The world can move inside the bound --
a version bumps, a lock is taken, a balance is spent -- and the gate cannot tell that from a
snapshot that is merely old. When it has no evidence at all the router defaults to
``TemporalDelay``, treating an unnamed failure as staleness it cannot rule out.

An anchor replaces the proxy with the thing itself. A decision carries the digest of the fields it
was computed from; at commit the world's digest is taken again. If they differ the snapshot is
stale and $C_1$ holds on evidence; if they match, $C_1$'s staleness clause is discharged by the
comparison rather than by assumption. The digest covers exactly the fields the decision read, and
an unobserved field is part of it: ``None`` is a fact about what was seen, not an absence of one.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass

from .observation import Observation, Value


def digest(values: Mapping[str, Value | None]) -> str:
    """A stable identity for a row of facts.

    Canonical JSON over sorted names, so two observations of the same world agree whatever order
    the caller built them in, and ``True`` is not ``1``.
    """
    canonical = json.dumps(
        {name: values[name] for name in sorted(values)},
        separators=(",", ":"),
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass(frozen=True)
class SnapshotAnchor:
    """The world a decision was computed from, reduced to an identity."""

    at: int
    digest: str

    @classmethod
    def of(cls, observation: Observation) -> SnapshotAnchor:
        return cls(at=observation.at, digest=digest(observation.values))

    def describes(self, observation: Observation) -> bool:
        """True when the observation is the world this anchor was taken from."""
        return self.digest == digest(observation.values)


class AnchorGuard:
    """Admit a commit only against the world the decision read.

    Counts what it decides so a run can be reported rather than asserted: an admitted commit is
    one whose snapshot still described the world, a refused one is $C_1$ with evidence.
    """

    def __init__(self) -> None:
        self._admitted = 0
        self._refused = 0

    @property
    def admitted(self) -> int:
        return self._admitted

    @property
    def refused(self) -> int:
        return self._refused

    def decide(self, anchor: SnapshotAnchor, world: Observation) -> bool:
        if anchor.describes(world):
            self._admitted += 1
            return True
        self._refused += 1
        return False
