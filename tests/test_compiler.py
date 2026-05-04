"""Tests for graph compiler."""

import pytest
from unittest.mock import AsyncMock, MagicMock

from graphagent.core.models import AtomicNode, DynamicNode, Edge, EdgeCondition, Graph, NodeType
from graphagent.core.exceptions import CompilationError, GraphValidationError
from graphagent.compiler.loader import GraphLoader
from graphagent.compiler.validator import GraphValidator, ValidationResult
from graphagent.compiler.compiler import GraphCompiler
from graphagent.executor.adapter import DirectExecutor
from graphagent.executor.context import ExecutionContext


class TestGraphLoader:
    """Test GraphLoader class."""

    def test_loads_yaml_content(self):
        """Test loading graph from YAML string."""
        yaml_content = """
id: test_graph
name: Test Graph
entry_node: node1
nodes:
  - id: node1
    name: Node 1
    type: atomic
    prompt: test prompt
"""
        graph = GraphLoader.loads(yaml_content)
        assert graph.id == "test_graph"
        assert graph.name == "Test Graph"
        assert len(graph.nodes) == 1

    def test_loads_json_content(self):
        """Test loading graph from JSON string."""
        json_content = """
{
  "id": "test_graph",
  "name": "Test Graph",
  "entry_node": "node1",
  "nodes": [
    {
      "id": "node1",
      "name": "Node 1",
      "node_type": "atomic",
      "prompt": "test prompt"
    }
  ]
}
"""
        graph = GraphLoader.loads(json_content, format="json")
        assert graph.id == "test_graph"
        assert graph.name == "Test Graph"

    def test_dumps_graph_to_yaml(self):
        """Test serializing graph to YAML."""
        node = AtomicNode(id="n1", name="Node 1", prompt="test")
        graph = Graph(
            id="test",
            name="Test",
            entry_node="n1",
            nodes=[node],
        )

        yaml_output = GraphLoader.dumps(graph, format="yaml")
        assert "test" in yaml_output
        assert "n1" in yaml_output


class TestGraphValidator:
    """Test GraphValidator class."""

    def test_validate_valid_graph(self):
        """Test validating a valid graph."""
        node1 = AtomicNode(id="n1", name="Node 1", prompt="test")
        node2 = AtomicNode(id="n2", name="Node 2", prompt="test")
        edge = Edge(source="n1", target="n2")

        graph = Graph(
            id="test",
            name="Test",
            entry_node="n1",
            nodes=[node1, node2],
            edges=[edge],
        )

        validator = GraphValidator()
        result = validator.validate(graph)
        assert result.is_valid
        assert len(result.errors) == 0

    def test_validate_missing_entry_node(self):
        """Test validation fails when entry node doesn't exist."""
        node = AtomicNode(id="n1", name="Node 1", prompt="test")
        graph = Graph(
            id="test",
            name="Test",
            entry_node="nonexistent",
            nodes=[node],
        )

        validator = GraphValidator()
        result = validator.validate(graph)
        assert not result.is_valid
        assert any("Entry node" in err for err in result.errors)

    def test_validate_duplicate_node_ids(self):
        """Test validation fails with duplicate node IDs."""
        node1 = AtomicNode(id="n1", name="Node 1", prompt="test")
        node2 = AtomicNode(id="n1", name="Node 2", prompt="test")  # Duplicate ID

        graph = Graph(
            id="test",
            name="Test",
            entry_node="n1",
            nodes=[node1, node2],
        )

        validator = GraphValidator()
        result = validator.validate(graph)
        assert not result.is_valid
        assert any("Duplicate" in err for err in result.errors)

    def test_validate_invalid_edge_reference(self):
        """Test validation fails when edge references nonexistent node."""
        node = AtomicNode(id="n1", name="Node 1", prompt="test")
        edge = Edge(source="n1", target="nonexistent")

        graph = Graph(
            id="test",
            name="Test",
            entry_node="n1",
            nodes=[node],
            edges=[edge],
        )

        validator = GraphValidator()
        result = validator.validate(graph)
        assert not result.is_valid
        assert any("non-existent" in err for err in result.errors)

    def test_validate_invalid_condition_target(self):
        """Test validation fails when condition targets nonexistent node."""
        node = AtomicNode(id="n1", name="Node 1", prompt="test")
        condition = EdgeCondition(
            field="status",
            operator="eq",
            value="success",
            target="nonexistent",
        )
        edge = Edge(source="n1", target="n1", condition=condition)

        graph = Graph(
            id="test",
            name="Test",
            entry_node="n1",
            nodes=[node],
            edges=[edge],
        )

        validator = GraphValidator()
        result = validator.validate(graph)
        assert not result.is_valid

    def test_validate_raise_if_invalid(self):
        """Test validate_and_raise raises exception."""
        node = AtomicNode(id="n1", name="Node 1", prompt="test")
        graph = Graph(
            id="test",
            name="Test",
            entry_node="nonexistent",
            nodes=[node],
        )

        validator = GraphValidator()
        with pytest.raises(GraphValidationError):
            validator.validate_and_raise(graph)


class TestGraphCompiler:
    """Test GraphCompiler class."""

    @pytest.fixture
    def executor_adapter(self):
        """Create a mock executor adapter."""
        adapter = MagicMock(spec=DirectExecutor)
        adapter.execute = AsyncMock(return_value={"status": "success"})
        return adapter

    @pytest.fixture
    def simple_graph(self):
        """Create a simple graph for testing."""
        node = AtomicNode(
            id="n1",
            name="Node 1",
            prompt="test prompt",
        )
        return Graph(
            id="test",
            name="Test",
            entry_node="n1",
            nodes=[node],
        )

    def test_compile_simple_graph(self, executor_adapter, simple_graph):
        """Test compiling a simple graph."""
        compiler = GraphCompiler(executor_adapter)
        workflow = compiler.compile(simple_graph)
        assert workflow is not None

    def test_compile_graph_with_edges(self, executor_adapter):
        """Test compiling a graph with edges."""
        node1 = AtomicNode(id="n1", name="Node 1", prompt="test")
        node2 = AtomicNode(id="n2", name="Node 2", prompt="test")
        edge = Edge(source="n1", target="n2")

        graph = Graph(
            id="test",
            name="Test",
            entry_node="n1",
            nodes=[node1, node2],
            edges=[edge],
        )

        compiler = GraphCompiler(executor_adapter)
        workflow = compiler.compile(graph)
        assert workflow is not None

    def test_compile_graph_with_conditional_edge(self, executor_adapter):
        """Test compiling a graph with conditional edges."""
        node1 = AtomicNode(id="n1", name="Node 1", prompt="test")
        node2 = AtomicNode(id="n2", name="Node 2", prompt="test")
        condition = EdgeCondition(
            field="status",
            operator="eq",
            value="success",
            target="n2",
        )
        edge = Edge(source="n1", target="n1", condition=condition)

        graph = Graph(
            id="test",
            name="Test",
            entry_node="n1",
            nodes=[node1, node2],
            edges=[edge],
        )

        compiler = GraphCompiler(executor_adapter)
        workflow = compiler.compile(graph)
        assert workflow is not None
