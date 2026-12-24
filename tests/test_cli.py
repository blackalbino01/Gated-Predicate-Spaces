"""The CLI, called as a function so each command's exit status can be asserted."""

from __future__ import annotations

import json

from gps.cli import main
from gps.decision_log import DecisionLog


def test_domains_lists_the_four_adapters(capsys):
    assert main(["domains"]) == 0
    out = capsys.readouterr().out
    for name in ("flash_loan", "scheduler", "tcp_congestion", "tool_agent"):
        assert name in out


def test_decide_prints_one_row_per_tick(capsys):
    assert main(["decide", "scheduler", "-n", "6"]) == 0
    out = capsys.readouterr().out
    rows = [line for line in out.splitlines() if line[:4].strip().isdigit()]
    assert len(rows) == 6
    assert "6 ticks" in out


def test_decide_writes_a_log_that_verifies(tmp_path):
    path = tmp_path / "run.jsonl"
    assert main(["decide", "tool_agent", "-n", "10", "--log", str(path)]) == 0
    log = DecisionLog(path)
    assert len(log) == 10
    assert log.verify()


def test_frame_audit_passes_for_the_shipped_adapters(capsys):
    assert main(["frame", "--all"]) == 0
    out = capsys.readouterr().out
    assert out.count("ok") >= 4
    assert "UNDECLARED" not in out


def test_vocabulary_exit_status_follows_the_partition(tmp_path, capsys):
    good = tmp_path / "good.json"
    good.write_text(json.dumps([
        {"code": "ENOSPC", "bucket": "C3", "reason": "capacity"},
        {"code": "E2BIG", "bucket": "precondition", "reason": "request shape"},
    ]), encoding="utf-8")
    assert main(["vocabulary", str(good)]) == 0
    assert "partition holds" in capsys.readouterr().out

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([{"code": "ENEW", "bucket": "residue", "reason": "no reading"}]), encoding="utf-8")
    assert main(["vocabulary", str(bad)]) == 1
    assert "does not hold" in capsys.readouterr().out


def test_an_unknown_domain_is_a_usage_error(capsys):
    assert main(["decide", "nonesuch", "-n", "1"]) == 2
    assert "unknown domain" in capsys.readouterr().err
