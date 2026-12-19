"""Check an observed filesystem against the capacity law, deductively.

The law is `obligation <= capacity`. This observes what the filesystem reports and asks
what follows from it. Two invariants are supplied by hand: a naive identity that a program
assumes when it calls `shutil.disk_usage()`, and a corrected one that accounts for the
root reservation.

The last row is the interesting one: it leaves the reservation unobserved, and the checker
reports what the rest of the row can and cannot establish.

The clock is read here, at the edge. `gps/observation.py` never reads one.

    python examples/observe_capacity.py
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

try:
    from gps.observation import Observation, check
except ModuleNotFoundError:  # running from a checkout without `pip install -e .`
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from gps.observation import Observation, check

ROOT = Path(__file__).resolve().parents[1]

SCHEMA = {"total": "Int", "used": "Int", "free": "Int", "reserved": "Int"}

INVARIANTS = {
    # What a program assumes when it calls shutil.disk_usage().
    "naive": lambda v: v["used"] + v["free"] == v["total"],
    # What is actually true: the reservation is capacity that exists and is not available.
    "corrected": lambda v: v["used"] + v["free"] + v["reserved"] == v["total"],
}


def sample(at: int) -> Observation:
    st = os.statvfs(ROOT)
    block = st.f_frsize
    return Observation(
        at=at,
        values={
            "total": st.f_blocks * block,
            "used": (st.f_blocks - st.f_bfree) * block,
            "free": st.f_bavail * block,
            "reserved": (st.f_bfree - st.f_bavail) * block,
        },
    )


def unobserved_reservation(obs: Observation) -> Observation:
    values = dict(obs.values)
    values["reserved"] = None
    return Observation(at=obs.at, values=values)


def main() -> int:
    full = [sample(t) for t in range(3)]
    partial = [unobserved_reservation(sample(3))]

    print("observed capacity, complete rows")
    print("=" * 66)
    for obs, verdict in zip(full, check(full, INVARIANTS, SCHEMA), strict=True):
        gap = obs.values["total"] - (obs.values["used"] + obs.values["free"])
        print(f"  t={obs.at}  {verdict.outcome.value:<13} "
              f"naive={verdict.detail['naive'].value:<13} "
              f"corrected={verdict.detail['corrected'].value:<13} gap={gap}")

    print()
    print("observed capacity, reservation NOT observed")
    print("=" * 66)
    for verdict in check(partial, INVARIANTS, SCHEMA):
        print(f"  t={verdict.at}  {verdict.outcome.value:<13} "
              f"naive={verdict.detail['naive'].value:<13} "
              f"corrected={verdict.detail['corrected'].value:<13}")

    print()
    print("  Complete rows: the naive identity is refuted, the corrected one holds.")
    print("  Drop the reservation and the naive identity is still refuted, but the")
    print("  corrected one becomes undetermined: the gap is visible, its cause is not.")
    print("  What you may conclude is bounded by what you observed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
