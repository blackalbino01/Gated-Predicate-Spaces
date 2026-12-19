"""Cross-domain adapters: one gate, one ladder, three unrelated domains.

The cognitive instantiation of the paper (``gps.engine``) is the reference case.
The adapters here are additional instantiations of the same schema, chosen so
that their state spaces share no structure: a real-valued capital ledger, an
integer admission queue, and a mixed Int/Bool tool-call budget.
"""

from .base import DomainAdapter, DomainReport, Evidence, Proposal, SchemaGate, SchemaLoop
from .flash_loan import FlashLoanAdapter
from .scheduler import SchedulerAdapter
from .tcp_congestion import TcpCongestionAdapter
from .tool_agent import ToolAgentAdapter

ADAPTERS: tuple[type[DomainAdapter], ...] = (
    FlashLoanAdapter,
    SchedulerAdapter,
    TcpCongestionAdapter,
    ToolAgentAdapter,
)

__all__ = [
    "ADAPTERS",
    "DomainAdapter",
    "DomainReport",
    "Evidence",
    "FlashLoanAdapter",
    "Proposal",
    "SchemaGate",
    "SchemaLoop",
    "SchedulerAdapter",
    "TcpCongestionAdapter",
    "ToolAgentAdapter",
]
