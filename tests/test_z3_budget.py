"""z3's resource limit as a C4 oracle. Predictions in `docs/prereg/z3_budget.md`."""

from __future__ import annotations

from gps.oracles.z3_budget import easy, gate_on, measure, pigeonhole, probe


def test_a_budget_below_the_threshold_yields_unknown():
    """P1: the limit bites, and the answer is unknown rather than a wrong answer."""
    verdict, spent = measure(pigeonhole(7), 5_000)
    assert verdict == "unknown"
    assert spent == 6_005, "an exhausted probe overshoots the budget and says so"


def test_a_budget_above_the_threshold_decides():
    """P1: with room, the same instance is decided."""
    verdict, spent = measure(pigeonhole(7), 100_000)
    assert verdict == "unsat"
    assert spent == 45_133


def test_the_probe_is_reproducible():
    """P1: same instance, same budget, same verdict and same cost."""
    assert measure(pigeonhole(7), 20_000) == measure(pigeonhole(7), 20_000) == ("unknown", 21_005)


def test_the_cost_statistic_is_cumulative_not_per_solve():
    """A trap worth pinning: `rlimit count` sums every solve in the process.

    Reading it directly overstates a probe by everything that ran before it. This is why
    `measure` subtracts the previous reading.
    """
    _, first = probe(pigeonhole(7), 100_000)
    _, second = probe(pigeonhole(7), 100_000)
    assert second > first, "the statistic accumulates"
    assert second - first == 45_133, "and the difference is the cost of one probe"


def test_the_gate_refuses_an_unknown():
    """P2: unknown is not sat. A gate that admits it has no C4 at all."""
    admissible, failed = gate_on("unknown", 6_005, eps_cap=10_000)
    assert admissible is False
    assert "C3" in failed


def test_the_gate_refuses_a_decidable_probe_it_cannot_afford():
    """C4 in isolation: the act is decidable, and still refused for cost."""
    admissible, failed = gate_on("unsat", 45_133, eps_cap=30_000)
    assert admissible is False
    assert failed == ("C4",)

    admissible, failed = gate_on("unsat", 45_133, eps_cap=50_000)
    assert admissible is True
    assert failed == ()


def test_cost_is_not_a_function_of_input_size():
    """P3: 49 variables are unaffordable where 200 and 1000 are decided."""
    assert measure(pigeonhole(7), 5_000)[0] == "unknown", "49 variables, budget gone"
    assert measure(easy(200), 5_000)[0] == "sat", "200 variables, decided"
    assert measure(easy(1000), 20_000)[0] == "sat", "1000 variables, decided"
