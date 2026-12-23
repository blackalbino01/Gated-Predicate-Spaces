"""The paper quotes `examples/one_decision.py` verbatim (the Worked example section).

An example that is not executed rots, and one quoted in a paper rots into a false claim.
So the output printed in the paper is asserted here, line by line.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "one_decision.py"


def output() -> str:
    result = subprocess.run(
        [sys.executable, str(EXAMPLE)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_the_example_runs():
    assert "ADMIT" in output()


def test_the_paper_output_block_is_exact():
    """These six lines appear verbatim in the Worked example section."""
    lines = output().splitlines()
    assert "evidence  age=1.0  v_env=1.377  v_sys=2.5" in lines
    assert "budget    eps_cap=4.0" in lines
    assert "keeps the invariant        ADMIT   failed=-            cost=1.00" in lines
    assert "ends underwater            REFUSE  failed=C3           cost=1.00" in lines
    assert "                           routed to ActiveAvoidance" in lines
    assert "probe over budget          REFUSE  failed=C4           cost=8.00" in lines
    assert "                           routed to CausalInversion" in lines


def test_the_two_refusals_route_to_different_operators():
    """The paper's claim that the operator is chosen by the failure set, not the caller."""
    out = output()
    assert "routed to ActiveAvoidance" in out
    assert "routed to CausalInversion" in out
