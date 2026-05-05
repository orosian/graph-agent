"""Event models for GraphAgent."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import uuid


# Event types following the Observer pattern
EVENT_TYPES = [
    "execution_started",
    "execution_paused",
    "execution_resumed",
    "execution_terminated",
    "graph_completed",
    "graph_failed",
    "node_started",
    "node_completed",
    "node_failed",
    "node_retried",      # 新增
    "edge_routed",
    "state_updated",     # 新增
]


@dataclass
class ExecutionEvent:
    """
    Represents an execution event.

    Published by the executor and consumed by observers (like PushGateway).
    """

    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    execution_id: str = field(default="")
    event_type: str = field(default="")
    timestamp: datetime = field(default_factory=datetime.utcnow)
    node_id: str | None = field(default=None)
    data: dict[str, Any] = field(default_factory=dict)
    error: str | None = field(default=None)

    def to_dict(self) -> dict[str, Any]:
        """Convert event to dictionary."""
        return {
            "event_id": self.event_id,
            "execution_id": self.execution_id,
            "event_type": self.event_type,
            "timestamp": self.timestamp.isoformat(),
            "node_id": self.node_id,
            "data": self.data,
            "error": self.error,
        }
