"""An append-only, tamper-evident record of gate decisions.

A refusal is only auditable if it can be read back later: which conditions failed, which
operator the router chose, and how far the frame had moved since the last commit. The last of
those is what makes a breach attributable after the fact rather than re-derived, because the
epoch belongs to the run and not to the final state.

Each entry carries a hash of the entry before it, so an edited, reordered or spliced record
fails ``verify``. A deleted tail is invisible from the file alone; pass the last digest you
committed to as ``anchor`` and it is not.

``frame_epoch`` is absolute: the number of frame changes observed since the run began. It is one
more than ``DomainReport.frame_moves`` when a change happened before the first commit, because a
move cannot be attributed to a standing state that does not exist yet.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Sequence

GENESIS = "0" * 16


@dataclass(frozen=True)
class Decision:
    """One tick's verdict, with the frame epoch it was reached under."""

    tick: int
    admitted: bool
    conditions: tuple[str, ...]
    mode: str | None
    frame_epoch: int
    cost: float
    prev: str
    digest: str

    def as_dict(self) -> dict[str, object]:
        return {
            "tick": self.tick,
            "admitted": self.admitted,
            "conditions": list(self.conditions),
            "mode": self.mode,
            "frame_epoch": self.frame_epoch,
            "cost": self.cost,
            "prev": self.prev,
            "digest": self.digest,
        }

    def body(self) -> dict[str, object]:
        """The fields the digest covers, which are all of them except the two hashes."""
        return {k: v for k, v in self.as_dict().items() if k not in ("prev", "digest")}


def _digest(prev: str, body: dict[str, object]) -> str:
    payload = json.dumps({"prev": prev, **body}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def _parse(row: dict[str, object]) -> Decision:
    return Decision(
        tick=int(row["tick"]),
        admitted=bool(row["admitted"]),
        conditions=tuple(row["conditions"]),
        mode=row["mode"],
        frame_epoch=int(row["frame_epoch"]),
        cost=float(row["cost"]),
        prev=str(row["prev"]),
        digest=str(row["digest"]),
    )


class DecisionLog:
    """A sequence of decisions, optionally backed by a JSON Lines file.

    Passing a path makes the log durable: each record is appended as it is made, and an
    existing file is read back on construction. Without a path the log is in memory, which is
    what the loop uses when nobody asked for a record.
    """

    def __init__(self, path: str | Path | None = None) -> None:
        self._path = Path(path) if path is not None else None
        self._records: list[Decision] = []
        if self._path is not None and self._path.exists():
            for line in self._path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self._records.append(_parse(json.loads(line)))

    def __len__(self) -> int:
        return len(self._records)

    def __iter__(self) -> Iterator[Decision]:
        return iter(self._records)

    def __getitem__(self, index: int) -> Decision:
        return self._records[index]

    @property
    def head(self) -> str:
        """The digest of the last record, or the genesis value when empty."""
        return self._records[-1].digest if self._records else GENESIS

    def record(
        self,
        *,
        tick: int,
        admitted: bool,
        conditions: Sequence[str] = (),
        mode: str | None = None,
        frame_epoch: int = 0,
        cost: float = 0.0,
    ) -> Decision:
        body = {
            "tick": int(tick),
            "admitted": bool(admitted),
            "conditions": sorted(conditions),
            "mode": mode,
            "frame_epoch": int(frame_epoch),
            "cost": round(float(cost), 6),
        }
        prev = self.head
        rec = Decision(prev=prev, digest=_digest(prev, body), **body)
        self._records.append(rec)
        if self._path is not None:
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(rec.as_dict(), sort_keys=True) + "\n")
        return rec

    def verify(self, anchor: str | None = None) -> bool:
        """True if every entry still hashes onto the one before it.

        ``anchor`` is the digest you recorded elsewhere after the last append. Without it, a
        record that was truncated at the end still verifies, because nothing in the file
        contradicts it.
        """
        prev = anchor if anchor is not None else GENESIS
        for rec in self._records:
            if rec.prev != prev or rec.digest != _digest(prev, rec.body()):
                return False
            prev = rec.digest
        return True

    def counts(self) -> tuple[int, int]:
        """Admitted and refused decisions, in that order."""
        admitted = sum(1 for rec in self._records if rec.admitted)
        return admitted, len(self._records) - admitted
