"""Tests for core models."""

import pytest
from datetime import datetime

from graphagent.core.models import (
    AtomicNode,
    DynamicNode,
    Edge,
    EdgeCondition,
    ExecutionStatus,
    Graph,
    NodeType,
    SubgraphNode,
)
from graphagent.events.models import ExecutionEvent
from graphagent.core.exceptions import GraphValidationError


class TestNodeTypes:
    """Test node type models."""

    def test_atomic_node_creation(self):
        """Test creating an atomic node."""
        node = AtomicNode(
            id="test_node",
            name="Test Node",
            prompt="Test prompt",
        )
        assert node.id == "test_node"
        assert node.name == "Test Node"
        assert node.node_type == NodeType.ATOMIC
        assert node.executor == "direct"
        assert node.prompt == "Test prompt"

    def test_atomic_node_validation(self):
        """Test atomic node validation."""
        node = AtomicNode(
            id="test",
            name="Test",
        )
        node.validate_config()  # Should not raise

    def test_dynamic_node_creation(self):
        """Test creating a dynamic node."""
        node = DynamicNode(
            id="dynamic_node",
            name="Dynamic Node",
            prompt="Generate a subgraph",
            max_nodes=5,
        )
        assert node.id == "dynamic_node"
        assert node.node_type == NodeType.DYNAMIC
        assert node.max_nodes == 5

    def test_dynamic_node_validation_empty_prompt(self):
        """Test dynamic node validation with empty prompt."""
        node = DynamicNode(
            id="test",
            name="Test",
            prompt="",
        )
        with pytest.raises(ValueError):
            node.validate_config()

    def test_subgraph_node_creation(self):
        """Test creating a subgraph node."""
        node = SubgraphNode(
            id="subgraph_node",
            name="Subgraph Node",
            graph_id="my_graph",
        )
        assert node.id == "subgraph_node"
        assert node.node_type == NodeType.SUBGRAPH
        assert node.graph_id == "my_graph"

    def test_subgraph_node_validation_no_graph_id(self):
        """Test subgraph node validation without graph_id."""
        node = SubgraphNode(
            id="test",
            name="Test",
            graph_id="",
        )
        with pytest.raises(ValueError):
            node.validate_config()


class TestEdge:
    """Test edge model."""

    def test_edge_creation(self):
        """Test creating an edge."""
        edge = Edge(
            source="node1",
            target="node2",
        )
        assert edge.source == "node1"
        assert edge.target == "node2"
        assert edge.condition is None

    def test_edge_with_condition(self):
        """Test creating an edge with condition."""
        condition = EdgeCondition(
            field="status",
            operator="eq",
            value="success",
            target="node3",
        )
        edge = Edge(
            source="node1",
            target="node2",
            condition=condition,
        )
        assert edge.condition.field == "status"
        assert edge.condition.operator == "eq"

    def test_edge_condition_invalid_operator(self):
        """Test edge condition with invalid operator."""
        with pytest.raises(ValueError):
            EdgeCondition(
                field="status",
                operator="invalid",
                value="test",
                target="node3",
            )


class TestGraph:
    """Test graph model."""

    def test_graph_creation(self):
        """Test creating a graph."""
        node = AtomicNode(id="n1", name="Node 1", prompt="test")
        graph = Graph(
            id="test_graph",
            name="Test Graph",
            entry_node="n1",
            nodes=[node],
        )
        assert graph.id == "test_graph"
        assert len(graph.nodes) == 1
        assert graph.entry_node == "n1"

    def test_graph_get_node(self):
        """Test getting a node by ID."""
        node1 = AtomicNode(id="n1", name="Node 1", prompt="test")
        node2 = AtomicNode(id="n2", name="Node 2", prompt="test2")
        graph = Graph(
            id="test_graph",
            name="Test Graph",
            entry_node="n1",
            nodes=[node1, node2],
        )

        found = graph.get_node("n1")
        assert found is not None
        assert found.id == "n1"

        not_found = graph.get_node("nonexistent")
        assert not_found is None

    def test_graph_get_outgoing_edges(self):
        """Test getting outgoing edges from a node."""
        node1 = AtomicNode(id="n1", name="Node 1", prompt="test")
        node2 = AtomicNode(id="n2", name="Node 2", prompt="test")
        edge = Edge(source="n1", target="n2")

        graph = Graph(
            id="test_graph",
            name="Test Graph",
            entry_node="n1",
            nodes=[node1, node2],
            edges=[edge],
        )

        outgoing = graph.get_outgoing_edges("n1")
        assert len(outgoing) == 1
        assert outgoing[0].target == "n2"

    def test_graph_get_incoming_edges(self):
        """Test getting incoming edges to a node."""
        node1 = AtomicNode(id="n1", name="Node 1", prompt="test")
        node2 = AtomicNode(id="n2", name="Node 2", prompt="test")
        edge = Edge(source="n1", target="n2")

        graph = Graph(
            id="test_graph",
            name="Test Graph",
            entry_node="n1",
            nodes=[node1, node2],
            edges=[edge],
        )

        incoming = graph.get_incoming_edges("n2")
        assert len(incoming) == 1
        assert incoming[0].source == "n1"


class TestExecutionEvent:
    """Test execution event model."""

    def test_execution_event_creation(self):
        """Test creating an execution event."""
        event = ExecutionEvent(
            execution_id="exec1",
            event_type="node_started",
            node_id="node1",
        )
        assert event.execution_id == "exec1"
        assert event.event_type == "node_started"
        assert event.node_id == "node1"
        assert event.event_id is not None

    def test_execution_event_to_dict(self):
        """Test converting event to dictionary (dataclass uses asdict)."""
        from dataclasses import asdict
        event = ExecutionEvent(
            execution_id="exec1",
            event_type="node_completed",
            node_id="node1",
            data={"result": "success"},
        )
        d = asdict(event)
        assert d["execution_id"] == "exec1"
        assert d["event_type"] == "node_completed"
        assert d["data"]["result"] == "success"


class TestExecutionStatus:
    """Test execution status enum."""

    def test_execution_status_values(self):
        """Test execution status values."""
        assert ExecutionStatus.PENDING.value == "pending"
        assert ExecutionStatus.RUNNING.value == "running"
        assert ExecutionStatus.COMPLETED.value == "completed"
        assert ExecutionStatus.FAILED.value == "failed"
