"""Pydantic models for GraphAgent core entities."""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator


class NodeType(str, Enum):
    """Enumeration of available node types."""

    ATOMIC = "atomic"
    DYNAMIC = "dynamic"
    SUBGRAPH = "subgraph"


class EdgeCondition(BaseModel):
    """Condition for conditional edge routing."""

    field: str = Field(..., description="State field to evaluate")
    operator: str = Field(..., description="Comparison operator (eq, ne, gt, lt, in, not_in)")
    value: Any = Field(..., description="Value to compare against")
    target: str = Field(..., description="Target node ID if condition is met")

    @field_validator("operator")
    @classmethod
    def validate_operator(cls, v: str) -> str:
        """Validate the operator is supported."""
        valid_operators = {"eq", "ne", "gt", "lt", "gte", "lte", "in", "not_in"}
        if v not in valid_operators:
            raise ValueError(f"Operator must be one of {valid_operators}")
        return v


class Node(BaseModel, ABC):
    """Abstract base class for all node types."""

    id: str = Field(..., description="Unique identifier for the node")
    name: str = Field(..., description="Human-readable name of the node")
    node_type: NodeType = Field(..., description="Type of the node")
    description: str | None = Field(None, description="Optional description")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Additional metadata")

    @abstractmethod
    def validate_config(self) -> None:
        """Validate the node configuration."""
        pass


class AtomicNode(Node):
    """Atomic node that executes a single agent call."""

    node_type: NodeType = Field(default=NodeType.ATOMIC)
    executor: str = Field(default="direct", description="Executor adapter to use")
    prompt: str | None = Field(None, description="Prompt template for the node")
    input_mapping: dict[str, str] = Field(
        default_factory=dict, description="Mapping from state keys to node inputs"
    )
    output_mapping: dict[str, str] = Field(
        default_factory=dict, description="Mapping from node outputs to state keys"
    )

    def validate_config(self) -> None:
        """Validate atomic node configuration."""
        if not self.id or not self.id.strip():
            raise ValueError("Node ID cannot be empty")


class DynamicNode(Node):
    """Dynamic node that generates LLM-generated subgraph."""

    node_type: NodeType = Field(default=NodeType.DYNAMIC)
    prompt: str = Field(..., description="Prompt for subgraph generation")
    max_nodes: int = Field(default=10, ge=1, le=100, description="Maximum nodes in generated subgraph")
    llm_config: dict[str, Any] = Field(default_factory=dict, description="LLM configuration")

    def validate_config(self) -> None:
        """Validate dynamic node configuration."""
        if not self.prompt or not self.prompt.strip():
            raise ValueError("Dynamic node requires a non-empty prompt")


class SubgraphNode(Node):
    """Subgraph node that references another Graph."""

    node_type: NodeType = Field(default=NodeType.SUBGRAPH)
    graph_id: str = Field(..., description="ID of the referenced graph")
    input_mapping: dict[str, str] = Field(
        default_factory=dict, description="Mapping from parent state to subgraph inputs"
    )
    output_mapping: dict[str, str] = Field(
        default_factory=dict, description="Mapping from subgraph outputs to parent state"
    )

    def validate_config(self) -> None:
        """Validate subgraph node configuration."""
        if not self.graph_id or not self.graph_id.strip():
            raise ValueError("Subgraph node requires a valid graph_id")


class Edge(BaseModel):
    """Represents a directed edge between nodes in the graph."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()), description="Unique edge ID")
    source: str = Field(..., description="Source node ID")
    target: str = Field(..., description="Target node ID")
    condition: EdgeCondition | None = Field(None, description="Optional routing condition")
    priority: int = Field(default=0, description="Edge priority for conditional routing")

    @field_validator("condition")
    @classmethod
    def validate_condition_target(cls, v: EdgeCondition | None, info) -> EdgeCondition | None:
        """Ensure condition target is not the same as source."""
        if v is not None and v.target == info.data.get("source"):
            raise ValueError("Condition target cannot be the same as source node")
        return v


class Graph(BaseModel):
    """Represents a graph structure with nodes and edges."""

    id: str = Field(..., description="Unique identifier for the graph")
    name: str = Field(..., description="Human-readable name of the graph")
    description: str | None = Field(None, description="Optional description")
    version: str = Field(default="1.0", description="Graph version")
    entry_node: str = Field(..., description="ID of the entry node")
    nodes: list[AtomicNode | DynamicNode | SubgraphNode] = Field(
        ..., description="List of nodes in the graph"
    )
    edges: list[Edge] = Field(default_factory=list, description="List of edges in the graph")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Additional metadata")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def get_node(self, node_id: str) -> AtomicNode | DynamicNode | SubgraphNode | None:
        """Get a node by its ID."""
        for node in self.nodes:
            if node.id == node_id:
                return node
        return None

    def get_outgoing_edges(self, node_id: str) -> list[Edge]:
        """Get all outgoing edges from a node."""
        return [edge for edge in self.edges if edge.source == node_id]

    def get_incoming_edges(self, node_id: str) -> list[Edge]:
        """Get all incoming edges to a node."""
        return [edge for edge in self.edges if edge.target == node_id]


class ExecutionStatus(str, Enum):
    """Enumeration of execution statuses."""

    PENDING = "pending"
    RUNNING = "running"

    # 交互状态
    WAITING_CLARIFICATION = "waiting_clarification"
    WAITING_APPROVAL = "waiting_approval"
    WAITING_RESPONSE = "waiting_response"

    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    TERMINATED = "terminated"


class ExecutionEvent(BaseModel):
    """Represents an execution event."""

    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    execution_id: str = Field(..., description="ID of the execution")
    event_type: str = Field(..., description="Type of the event")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    node_id: str | None = Field(None, description="Related node ID if applicable")
    data: dict[str, Any] = Field(default_factory=dict, description="Event payload")
    error: str | None = Field(None, description="Error message if applicable")

    model_config = ConfigDict(
        json_encoders={
            datetime: lambda v: v.isoformat(),
        }
    )
