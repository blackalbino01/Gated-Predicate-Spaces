"""Check an observed filesystem against the capacity law, deductively.

The law is `obligation <= capacity`. This observes what the filesystem reports and asks
whether the row can satisfy the law. Nothing is inferred from the samples; the invariants
are supplied below.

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


INVARIANTS = {
    # What a program assumes when it calls shutil.disk_usage().
    "naive_identity": lambda v: v["used"] + v["free"] == v["total"],
    # What is actually true: the reservation is capacity that exists and is not available.
    "capacity_identity": lambda v: v["used"] + v["free"] + v["reserved"] == v["total"],
    "used_within_total": lambda v: v["used"] <= v["total"],
    "free_nonnegative": lambda v: v["free"] >= 0,
}


def main() -> int:
    observations = []
    for tick in range(5):
        observations.append(sample(tick))
        if tick < 4:
            time.sleep(0.05)

    verdicts = check(observations, INVARIANTS)

    print("observed capacity, five samples of the real filesystem")
    print("=" * 64)
    for obs, verdict in zip(observations, verdicts, strict=True):
        state = "ADMISSIBLE" if verdict.admissible else "VIOLATES " + ",".join(verdict.failed)
        gap = obs.values["total"] - (obs.values["used"] + obs.values["free"])
        print(f"  t={obs.at}  {state:<28} gap={gap:>12} B  reserved={obs.values['reserved']:>12} B")

    naive_failed = sum(1 for v in verdicts if "naive_identity" in v.failed)
    corrected_failed = sum(1 for v in verdicts if "capacity_identity" in v.failed)
    print()
    print(f"  naive identity violated in      {naive_failed}/{len(verdicts)} samples")
    print(f"  corrected identity violated in  {corrected_failed}/{len(verdicts)} samples")
    print()
    print("  The gap is exactly the reservation. Capacity that exists is not capacity")
    print("  that is available, so a law stated against the first is false about the")
    print("  second — and the row shows which one the observer is entitled to use.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
