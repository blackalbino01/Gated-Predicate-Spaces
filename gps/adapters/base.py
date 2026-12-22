"""Domain adapters: the schema instantiated over different sorts.

Section 2 of the specification states that the framework is a schema: it takes a
state space ``S``, a proposal relation ``T``, an invariant family ``M``, a cost
functional ``ε`` and a budget ``ε_max`` as parameters, and constrains how they
relate. This module is that claim in code.

Four of the five conditions have a domain-independent *form*:

    C1  coupled ∧ age ≤ τ                 freshness
    C2  v_sys ≥ v_env ∧ v_sys ≥ v_floor   rate matching
    C4  ε ≤ ε_max ∧ ε > 0                 affordability
    C5  atomic                            reversibility

Only ``C3`` needs the domain's semantics, because ``M`` *is* the domain. So an
adapter supplies sorts, one invariant predicate, a price, an atomicity flag and
four runtime hooks; the gate, the ladder and the loop are shared and unmodified.
If that split survives contact with three unrelated domains, the schema reading
of the paper is doing real work rather than describing one case.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

import threading

import z3
from pydantic import BaseModel, ConfigDict

from ..decision_log import DecisionLog
from ..models import GateResult, RoutingMode
from ..stability import FrameClock
from ..unsat_router import FeedforwardRouter, validated_order

CONDITIONS: tuple[str, ...] = ("C1", "C2", "C3", "C4", "C5")

_SORTS: dict[str, tuple[type, object]] = {
    "Real": (z3.Real, z3.RealVal),
    "Int": (z3.Int, z3.IntVal),
    "Bool": (z3.Bool, z3.BoolVal),
}


@dataclass(frozen=True)
class Evidence:
    """What the gate sees at one instant, in the adapter's own units."""

    values: Mapping[str, float | int | bool]
    v_env: float
    v_sys: float
    age: float
    coupled: bool = True


@dataclass(frozen=True)
class Proposal:
    """A candidate transition, priced before it is taken."""

    post: Mapping[str, float | int | bool]
    price: float
    atomic: bool
    note: str = ""


class DomainReport(BaseModel):
    """Per-domain outcome of running the shared loop."""

    model_config = ConfigDict(frozen=True)

    domain: str
    ticks: int
    commits: int
    refusals: int
    epsilon_spent: float
    violations: tuple[str, ...]
    modes: dict[str, int]
    frame_moves: int = 0
    frame_moves_into_violation: int = 0

    @property
    def epsilon_per_commit(self) -> float:
        return self.epsilon_spent / self.commits if self.commits else 0.0

    @property
    def modes_used(self) -> int:
        return sum(1 for n in self.modes.values() if n > 0)


class DomainAdapter(ABC):
    """A domain, reduced to what the schema needs from it."""

    name: str = "domain"
    schema: Mapping[str, str] = {}
    tau_stale: float = 2.0
    v_floor: float = 1.0
    eps_cap: float = 12.0

    # ---------------------------------------------------------------- C3 only
    @abstractmethod
    def invariants(self, post: Mapping[str, z3.ExprRef]) -> z3.BoolRef:
        """The invariant family ``M`` as a predicate over the proposed post-state."""

    # ------------------------------------------------------------- runtime
    @abstractmethod
    def observe(self, t: int) -> Evidence:
        """Sample the domain at tick ``t``; must be deterministic."""

    @abstractmethod
    def propose(self, ev: Evidence) -> Proposal:
        """The proposal relation ``T``: one candidate transition, priced."""

    @abstractmethod
    def commit(self, p: Proposal) -> None:
        """Make the transition permanent."""

    @abstractmethod
    def operate(self, mode: RoutingMode, ev: Evidence) -> str:
        """Instantiate operator ``T_k`` in this domain; return a short label."""

    @abstractmethod
    def audit(self) -> tuple[str, ...]:
        """Check ``M`` on the committed state concretely; name any violation."""

    def parameters(self) -> dict[str, object]:
        """The values ``M`` is evaluated against, for the frame-stability check.

        Empty by default: an invariant over constants only cannot move. An adapter whose
        invariant reads a quantity the environment can change must report it here, and the
        loop will count a change between ticks as a frame move.
        """
        return {}

    def benign_parameters(self) -> frozenset[str]:
        """Quantities the environment moves and the invariant reads, which cannot falsify it.

        Declaring a parameter makes every change to it a counted frame move. Some quantities
        move constantly and only in the safe direction, and counting them would drown the moves
        that matter. Naming them here keeps ``gps.diagnose`` honest: they are reported as
        benign rather than as undeclared.
        """
        return frozenset()

    # -------------------------------------------------------------- plumbing
    def constants(self) -> dict[str, z3.ExprRef]:
        return {field: _SORTS[sort][0](field) for field, sort in self.schema.items()}

    def bind(
        self,
        solver: z3.Solver,
        consts: Mapping[str, z3.ExprRef],
        values: Mapping[str, float | int | bool],
    ) -> None:
        for field, const in consts.items():
            sort = self.schema[field]
            value = values[field]
            if sort == "Bool":
                solver.add(const == z3.BoolVal(bool(value)))
            elif sort == "Int":
                solver.add(const == z3.IntVal(int(value)))
            else:
                solver.add(const == z3.RealVal(float(value)))


_DECIDING = threading.Lock()


class SchemaGate:
    """``C1 ∧ … ∧ C5`` over whatever sorts the adapter declares.

    One implementation for every domain: the four structural conditions are
    built here, and ``C3`` is delegated to the adapter. The verdict carries the
    full failure set, which is what the ladder consumes.
    """

    def __init__(self, adapter: DomainAdapter) -> None:
        self._adapter = adapter

    def evaluate(self, ev: Evidence, p: Proposal) -> GateResult:
        if not _DECIDING.acquire(blocking=False):
            raise RuntimeError(
                "SchemaGate refuses to decide concurrently: z3's default context is process-global "
                "and not thread-safe, and two decisions at once corrupt the solver or abort the "
                "interpreter rather than failing cleanly. Shard by process."
            )
        try:
            return self._decide(ev, p)
        finally:
            _DECIDING.release()

    def _decide(self, ev: Evidence, p: Proposal) -> GateResult:
        a = self._adapter
        solver = z3.Solver()
        solver.set("timeout", 5_000)
        consts = a.constants()
        a.bind(solver, consts, p.post)

        c1, c2, c3, c4, c5 = (z3.Bool(name) for name in CONDITIONS)
        literals = [c1, c2, c3, c4, c5]

        solver.add(
            c1
            == z3.And(
                z3.BoolVal(ev.coupled),
                z3.RealVal(float(ev.age)) <= z3.RealVal(a.tau_stale),
            )
        )
        solver.add(
            c2
            == z3.And(
                z3.RealVal(float(ev.v_sys)) >= z3.RealVal(float(ev.v_env)),
                z3.RealVal(float(ev.v_sys)) >= z3.RealVal(a.v_floor),
            )
        )
        solver.add(c3 == a.invariants(consts))
        solver.add(
            c4
            == z3.And(
                z3.RealVal(float(p.price)) <= z3.RealVal(a.eps_cap),
                z3.RealVal(float(p.price)) > z3.RealVal(0.0),
            )
        )
        solver.add(c5 == z3.BoolVal(p.atomic))

        verdict = solver.check(*literals)
        if verdict == z3.sat:
            return GateResult(
                sat=True,
                conditions={name: True for name in CONDITIONS},
                epsilon=p.price,
            )

        core = tuple(sorted(str(b) for b in solver.unsat_core()))
        return GateResult(
            sat=False,
            conditions={
                name: solver.check(literal) == z3.sat
                for name, literal in zip(CONDITIONS, literals)
            },
            unsat_core=core,
            epsilon=p.price,
            unknown=verdict == z3.unknown,
        )


class SchemaLoop:
    """One loop, every domain: observe, propose, gate, commit or route."""

    def __init__(
        self,
        adapter: DomainAdapter,
        log: DecisionLog | None = None,
        order: Iterable[str] | None = None,
    ) -> None:
        self._adapter = adapter
        self._gate = SchemaGate(adapter)
        self._log = log
        self._order = validated_order(order)

    def run(self, ticks: int = 120) -> DomainReport:
        a = self._adapter
        commits = refusals = 0
        spent = 0.0
        violations: list[str] = []
        modes: dict[str, int] = {mode.value: 0 for mode in RoutingMode}
        clock = FrameClock()
        standing: int | None = None
        frame_moves = 0
        moves_into_violation = 0

        for t in range(ticks):
            ev = a.observe(t)
            now = clock.observe(a.parameters())
            moved = standing is not None and now != standing
            proposal = a.propose(ev)
            result = self._gate.evaluate(ev, proposal)
            mode: RoutingMode | None = None
            if result.sat:
                a.commit(proposal)
                commits += 1
                spent += proposal.price
                standing = clock.observe(a.parameters())
            else:
                refusals += 1
                mode = FeedforwardRouter.select(result.failed, self._order)
                a.operate(mode, ev)
                modes[mode.value] += 1
            if self._log is not None:
                self._log.record(
                    tick=t,
                    admitted=result.sat,
                    conditions=result.failed,
                    mode=None if mode is None else mode.value,
                    frame_epoch=now,
                    cost=proposal.price,
                )
            audited = a.audit()
            if moved:
                frame_moves += 1
                if audited and not result.sat:
                    moves_into_violation += 1
            violations.extend(audited)

        return DomainReport(
            domain=a.name,
            ticks=ticks,
            commits=commits,
            refusals=refusals,
            epsilon_spent=round(spent, 4),
            violations=tuple(violations),
            modes=modes,
            frame_moves=frame_moves,
            frame_moves_into_violation=moves_into_violation,
        )
