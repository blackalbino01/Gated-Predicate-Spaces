"""The decision log: durable, ordered, and tamper-evident.

A record of refusals is worth what it costs to forge one. These tests write to a real file,
edit it, reorder it, truncate it, and check that the chain notices.
"""

from __future__ import annotations

import json

import pytest

from gps.adapters.base import SchemaLoop
from gps.adapters.scheduler import SchedulerAdapter
from gps.decision_log import GENESIS, DecisionLog


def _log_with_three(tmp_path) -> tuple[DecisionLog, object]:
    path = tmp_path / "decisions.jsonl"
    log = DecisionLog(path)
    log.record(tick=0, admitted=True, cost=1.0, frame_epoch=0)
    log.record(tick=1, admitted=False, conditions=("C3",), mode="active_avoidance",
               cost=2.0, frame_epoch=0)
    log.record(tick=2, admitted=True, cost=1.0, frame_epoch=1)
    return log, path


def test_the_chain_links_and_verifies(tmp_path):
    log, _ = _log_with_three(tmp_path)
    assert len(log) == 3
    assert log[0].prev == GENESIS
    assert log[1].prev == log[0].digest
    assert log[2].prev == log[1].digest
    assert log.verify()
    assert log.counts() == (2, 1)


def test_a_record_survives_the_file(tmp_path):
    log, path = _log_with_three(tmp_path)
    reloaded = DecisionLog(path)
    assert [rec.as_dict() for rec in reloaded] == [rec.as_dict() for rec in log]
    assert reloaded.verify()


def test_an_edited_record_fails_verification(tmp_path):
    _, path = _log_with_three(tmp_path)
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    rows[1]["conditions"] = []          # the refusal is made to look like a clean refusal
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    assert not DecisionLog(path).verify(), "an edited record must not verify"


def test_reordering_fails_verification(tmp_path):
    _, path = _log_with_three(tmp_path)
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join([lines[0], lines[2], lines[1]]) + "\n", encoding="utf-8")

    assert not DecisionLog(path).verify(), "order is part of the record"


def test_a_truncated_tail_needs_the_anchor(tmp_path):
    log, path = _log_with_three(tmp_path)
    head = log.head
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(lines[:2]) + "\n", encoding="utf-8")

    truncated = DecisionLog(path)
    assert truncated.verify(), "nothing in the file contradicts a shorter record"
    assert not truncated.verify(anchor=head), "the anchor is what catches a lost tail"


def test_the_loop_records_every_tick_with_its_epoch():
    log = DecisionLog()
    report = SchemaLoop(SchedulerAdapter(seed=1), log=log).run(ticks=12)

    assert len(log) == 12
    assert [rec.tick for rec in log] == list(range(12))
    assert log.verify()
    admitted, refused = log.counts()
    assert (admitted, refused) == (report.commits, report.refusals)
    epochs = [rec.frame_epoch for rec in log]
    assert epochs == sorted(epochs), "the epoch never runs backwards"
    # The recorded epoch is absolute: it counts changes since the first observation.
    # frame_moves counts only the changes after the first commit, which is the subset that
    # can be attributed to a standing state, so the two differ by at most the moves that
    # happened before anything was committed.
    assert epochs[-1] >= report.frame_moves
    refusals = [rec for rec in log if not rec.admitted]
    assert all(rec.mode is not None and rec.conditions for rec in refusals)
    assert all(rec.mode is None and not rec.conditions for rec in log if rec.admitted)
