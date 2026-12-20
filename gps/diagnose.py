"""Find the frame inputs an adapter has not declared.

The loop can only count a move for a quantity the adapter reports in ``parameters()``. An
adapter whose invariant reads a quantity the environment changes, and which does not report it,
has its stability hypothesis checked vacuously: the loop sees a still frame while the region
moves beneath the standing state. No test that only asserts the invariant holds will notice,
because the invariant does hold; what is missing is the measurement of what it was evaluated
against.

This was true of the tool agent, where the schema flag drifted every tick and the loop reported
zero moves. The audit below is what would have found it, so it is part of the framework rather
than a note in a commit message.
"""

from __future__ import annotations

from dataclasses import dataclass

import z3

from .adapters.base import DomainAdapter


@dataclass(frozen=True)
class FrameAudit:
    """What the invariant reads, what the environment moves, and what nobody declared."""

    domain: str
    read: tuple[str, ...]
    changed: tuple[str, ...]
    declared: tuple[str, ...]
    benign: tuple[str, ...]
    undeclared: tuple[str, ...]
    over_declared: tuple[str, ...]

    @property
    def ok(self) -> bool:
        """True when every quantity the environment moves and the invariant reads is declared."""
        return not self.undeclared


def _referenced(expr: z3.ExprRef) -> set[str]:
    """The uninterpreted constants an expression mentions, by name."""
    names: set[str] = set()
    stack = [expr]
    while stack:
        node = stack.pop()
        if z3.is_const(node) and node.decl().kind() == z3.Z3_OP_UNINTERPRETED:
            names.add(node.decl().name())
        stack.extend(node.children())
    return names


def audit_frame(adapter: DomainAdapter, ticks: int = 120) -> FrameAudit:
    """Run the adapter's observations and report its frame contract.

    ``observe`` is called ``ticks`` times with no commit in between, so every field that
    changes is a quantity the environment moves without an act. A field that the invariant
    reads and that changes, but is neither declared in ``parameters()`` nor listed as benign,
    is a stability check that cannot fire.
    """
    read = _referenced(adapter.invariants(adapter.constants()))
    declared = set(adapter.parameters())
    benign = set(adapter.benign_parameters())

    seen: dict[str, set[str]] = {}
    for tick in range(ticks):
        for name, value in adapter.observe(tick).values.items():
            seen.setdefault(name, set()).add(repr(value))
    changed = {name for name, values in seen.items() if len(values) > 1}

    return FrameAudit(
        domain=adapter.name,
        read=tuple(sorted(read)),
        changed=tuple(sorted(changed)),
        declared=tuple(sorted(declared)),
        benign=tuple(sorted(benign)),
        undeclared=tuple(sorted((read & changed) - declared - benign)),
        over_declared=tuple(sorted(declared - read)),
    )


def format_audit(audit: FrameAudit) -> str:
    """One block of text per adapter, in the form a report or a terminal wants."""
    lines = [
        f"{audit.domain}",
        f"  read by the invariant   {', '.join(audit.read) or '-'}",
        f"  moved by observation    {', '.join(audit.changed) or '-'}",
        f"  declared as parameters  {', '.join(audit.declared) or '-'}",
        f"  declared benign         {', '.join(audit.benign) or '-'}",
    ]
    if audit.undeclared:
        lines.append(f"  UNDECLARED              {', '.join(audit.undeclared)}")
    if audit.over_declared:
        lines.append(f"  declared but unread     {', '.join(audit.over_declared)}")
    lines.append("  ok" if audit.ok else "  a stability check cannot fire")
    return "\n".join(lines)
