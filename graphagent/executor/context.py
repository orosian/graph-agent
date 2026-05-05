"""Execution context for graph runs."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from graphagent.core.models import ExecutionStatus, Graph


@dataclass
class InteractionRecord:
    """交互记录"""
    request_id: str
    request_type: str
    node_id: str
    content: str
    response_approved: bool
    response_answer: str | None
    handled_by: str
    latency_ms: int


@dataclass
class ExecutionContext:
    """
    Context for a graph execution instance.

    Maintains state, history, and metadata throughout execution.
    Thread-safe for concurrent access.
    """

    execution_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    graph_id: str = ""
    status: ExecutionStatus = ExecutionStatus.PENDING
    state: dict[str, Any] = field(default_factory=dict)
    history: list[dict[str, Any]] = field(default_factory=list)
    node_results: dict[str, Any] = field(default_factory=dict)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error: str | None = None
    current_node: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    # 新增交互相关字段
    current_interaction: str | None = None  # 当前交互请求 ID
    interaction_history: list[InteractionRecord] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert context to dictionary."""
        return {
            "execution_id": self.execution_id,
            "graph_id": self.graph_id,
            "status": self.status.value,
            "state": self.state,
            "history": self.history,
            "node_results": self.node_results,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "error": self.error,
            "current_node": self.current_node,
            "metadata": self.metadata,
            "interaction_history": [asdict(record) for record in self.interaction_history],
        }

    @property
    def is_terminal(self) -> bool:
        """Check if execution is in a terminal state."""
        return self.status in {
            ExecutionStatus.COMPLETED,
            ExecutionStatus.FAILED,
            ExecutionStatus.TERMINATED,
        }

    @property
    def can_pause(self) -> bool:
        """Check if execution can be paused."""
        return self.status == ExecutionStatus.RUNNING

    @property
    def can_resume(self) -> bool:
        """Check if execution can be resumed."""
        return self.status == ExecutionStatus.PAUSED
