"""Tests for graph registry."""

import pytest
import tempfile
import shutil
from pathlib import Path

from graphagent.core.models import AtomicNode, Graph
from graphagent.core.exceptions import GraphNotFoundError, RegistryError
from graphagent.registry.store import GraphRegistry


class TestGraphRegistry:
    """Test GraphRegistry class."""

    @pytest.fixture
    def temp_dir(self):
        """Create a temporary directory for testing."""
        temp_path = tempfile.mkdtemp()
        yield Path(temp_path)
        shutil.rmtree(temp_path)

    @pytest.fixture
    def registry(self, temp_dir):
        """Create a registry with temporary storage."""
        return GraphRegistry(storage_dir=temp_dir)

    @pytest.fixture
    def sample_graph(self):
        """Create a sample graph for testing."""
        node = AtomicNode(
            id="test_node",
            name="Test Node",
            prompt="Test prompt",
        )
        return Graph(
            id="test_graph",
            name="Test Graph",
            description="A test graph",
            entry_node="test_node",
            nodes=[node],
        )

    def test_registry_initialization(self, temp_dir):
        """Test registry initializes correctly."""
        registry = GraphRegistry(storage_dir=temp_dir)
        assert registry.storage_dir == temp_dir
        assert temp_dir.exists()

    def test_save_and_load_graph(self, registry, sample_graph):
        """Test saving and loading a graph."""
        # Save
        saved = registry.save(sample_graph)
        assert saved.id == sample_graph.id
        assert saved.name == sample_graph.name

        # Load
        loaded = registry.load(sample_graph.id)
        assert loaded.id == sample_graph.id
        assert loaded.name == sample_graph.name
        assert len(loaded.nodes) == 1

    def test_load_nonexistent_graph(self, registry):
        """Test loading a nonexistent graph raises error."""
        with pytest.raises(GraphNotFoundError):
            registry.load("nonexistent_id")

    def test_find_by_name(self, registry, sample_graph):
        """Test finding a graph by name."""
        registry.save(sample_graph)
        found = registry.find(name=sample_graph.name)
        assert found is not None
        assert found.id == sample_graph.id

    def test_find_by_id(self, registry, sample_graph):
        """Test finding a graph by ID."""
        registry.save(sample_graph)
        found = registry.find(graph_id=sample_graph.id)
        assert found is not None
        assert found.name == sample_graph.name

    def test_list_graphs(self, registry, sample_graph):
        """Test listing all graphs."""
        registry.save(sample_graph)
        graphs = registry.list()
        assert len(graphs) >= 1
        assert any(g.id == sample_graph.id for g in graphs)

    def test_delete_graph(self, registry, sample_graph):
        """Test deleting a graph."""
        registry.save(sample_graph)
        assert registry.load(sample_graph.id) is not None

        deleted = registry.delete(sample_graph.id)
        assert deleted is True

        with pytest.raises(GraphNotFoundError):
            registry.load(sample_graph.id)

    def test_delete_nonexistent_graph(self, registry):
        """Test deleting a nonexistent graph returns False."""
        result = registry.delete("nonexistent_id")
        assert result is False

    def test_update_existing_graph(self, registry, sample_graph):
        """Test updating an existing graph."""
        registry.save(sample_graph)

        # Modify and save again
        sample_graph.description = "Updated description"
        saved = registry.save(sample_graph)

        loaded = registry.load(sample_graph.id)
        assert loaded.description == "Updated description"

    def test_graph_persistence(self, temp_dir, sample_graph):
        """Test that graphs persist across registry instances."""
        # Create first registry, save graph
        registry1 = GraphRegistry(storage_dir=temp_dir)
        registry1.save(sample_graph)

        # Create second registry, load graph
        registry2 = GraphRegistry(storage_dir=temp_dir)
        loaded = registry2.load(sample_graph.id)
        assert loaded.id == sample_graph.id
