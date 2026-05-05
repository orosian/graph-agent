"""Graph registry with file-based storage."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from graphagent.core.exceptions import GraphNotFoundError, RegistryError
from graphagent.core.models import Graph


class GraphRegistry:
    """
    File-based graph registry with in-memory indexing.

    Manages storage and retrieval of graphs using YAML files.
    Maintains name_index and type_index for efficient lookups.
    """

    def __init__(self, storage_dir: str | Path = "graphs"):
        """
        Initialize the graph registry.

        Args:
            storage_dir: Directory path for storing graph YAML files.
        """
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)

        # In-memory indexes
        self._name_index: dict[str, str] = {}  # name -> graph_id
        self._type_index: dict[str, list[str]] = {}  # node_type -> [graph_ids]
        self._graphs: dict[str, Graph] = {}  # graph_id -> Graph (cached)

        # Load existing graphs on startup
        self._load_index()

    def _load_index(self) -> None:
        """Load and index all graphs from storage directory."""
        if not self.storage_dir.exists():
            return

        for graph_file in self.storage_dir.glob("*.yaml"):
            try:
                graph = self._load_graph_file(graph_file)
                self._graphs[graph.id] = graph
                self._name_index[graph.name] = graph.id
                self._update_type_index(graph)
            except Exception:
                # Skip invalid graph files during index load
                continue

    def _load_graph_file(self, file_path: Path) -> Graph:
        """Load a graph from a YAML file."""
        with open(file_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return Graph.model_validate(data)

    def _update_type_index(self, graph: Graph) -> None:
        """Update the type index with a graph's node types."""
        node_types = {node.node_type.value for node in graph.nodes}
        for node_type in node_types:
            if node_type not in self._type_index:
                self._type_index[node_type] = []
            if graph.id not in self._type_index[node_type]:
                self._type_index[node_type].append(graph.id)

    def _get_file_path(self, graph_id: str) -> Path:
        """Get the file path for a graph ID."""
        return self.storage_dir / f"{graph_id}.yaml"

    def save(self, graph: Graph) -> Graph:
        """
        Save a graph to the registry.

        Args:
            graph: The graph to save.

        Returns:
            The saved graph.

        Raises:
            RegistryError: If save operation fails.
        """
        try:
            # Update timestamps
            graph.updated_at = datetime.now(timezone.utc)

            # Save to file
            file_path = self._get_file_path(graph.id)
            with open(file_path, "w", encoding="utf-8") as f:
                yaml.dump(
                    graph.model_dump(mode="json"),
                    f,
                    default_flow_style=False,
                    sort_keys=False,
                )

            # Update indexes
            self._graphs[graph.id] = graph
            self._name_index[graph.name] = graph.id
            self._update_type_index(graph)

            return graph
        except Exception as e:
            raise RegistryError(f"Failed to save graph: {e}") from e

    def load(self, graph_id: str) -> Graph:
        """
        Load a graph from the registry.

        Args:
            graph_id: The ID of the graph to load.

        Returns:
            The loaded graph.

        Raises:
            GraphNotFoundError: If graph is not found.
        """
        # Check cache first
        if graph_id in self._graphs:
            return self._graphs[graph_id]

        # Try to load from file
        file_path = self._get_file_path(graph_id)
        if not file_path.exists():
            raise GraphNotFoundError(graph_id)

        try:
            graph = self._load_graph_file(file_path)
            self._graphs[graph.id] = graph
            return graph
        except Exception as e:
            raise GraphNotFoundError(graph_id) from e

    def find(self, name: str | None = None, graph_id: str | None = None) -> Graph | None:
        """
        Find a graph by name or ID.

        Args:
            name: Graph name to search for.
            graph_id: Graph ID to search for.

        Returns:
            The graph if found, None otherwise.
        """
        if graph_id:
            if graph_id in self._graphs:
                return self._graphs[graph_id]
            # Try loading from file
            try:
                return self.load(graph_id)
            except GraphNotFoundError:
                pass

        if name and name in self._name_index:
            return self.load(self._name_index[name])

        return None

    def list(self, node_type: str | None = None) -> list[Graph]:
        """
        List all graphs, optionally filtered by node type.

        Args:
            node_type: Optional node type filter.

        Returns:
            List of graphs.
        """
        if node_type:
            graph_ids = self._type_index.get(node_type, [])
            return [self.load(gid) for gid in graph_ids]

        # Load all graphs from storage
        graphs = []
        for graph_file in self.storage_dir.glob("*.yaml"):
            try:
                graph = self._load_graph_file(graph_file)
                graphs.append(graph)
            except Exception:
                continue
        return graphs

    # Keyword mapping for template matching
    _KEYWORD_MAP: dict[str, list[str]] = {
        "software_development": ["开发", "develop", "实现", "implement", "功能", "feature", "编码", "code"],
        "research": ["研究", "research", "分析", "analyze", "调研", "investigate", "报告", "report"],
        "code_review": ["审查", "review", "代码审查", "code review", "评审", "audit"],
    }

    def match_template(self, user_input: str) -> Graph | None:
        """
        Match user input to the most appropriate graph template.

        Uses keyword matching: each template has a set of keywords,
        and the template with the most keyword hits wins.

        Args:
            user_input: User's natural language input.

        Returns:
            The best-matching Graph, or None if no match.
        """
        if not user_input:
            return None

        input_lower = user_input.lower()

        best_match: str | None = None
        best_score = 0

        for template_id, keywords in self._KEYWORD_MAP.items():
            score = sum(1 for kw in keywords if kw in input_lower)
            if score > best_score:
                best_score = score
                best_match = template_id

        if best_match is None:
            return None

        try:
            return self.load(best_match)
        except GraphNotFoundError:
            return None

    def delete(self, graph_id: str) -> bool:
        """
        Delete a graph from the registry.

        Args:
            graph_id: The ID of the graph to delete.

        Returns:
            True if deleted, False if not found.
        """
        file_path = self._get_file_path(graph_id)

        if not file_path.exists():
            return False

        # Get graph for index cleanup
        try:
            graph = self.load(graph_id)
        except GraphNotFoundError:
            return False

        # Remove from indexes
        self._graphs.pop(graph_id, None)
        self._name_index.pop(graph.name, None)

        # Update type index
        node_types = {node.node_type.value for node in graph.nodes}
        for node_type in node_types:
            if node_type in self._type_index:
                self._type_index[node_type] = [
                    gid for gid in self._type_index[node_type] if gid != graph_id
                ]

        # Delete file
        file_path.unlink()
        return True
