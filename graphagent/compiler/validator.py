"""Graph validator for structural validation."""

from __future__ import annotations

from graphagent.core.models import Edge, Graph, NodeType
from graphagent.core.exceptions import GraphValidationError


class ValidationResult:
    """Result of graph validation."""

    def __init__(self):
        self.errors: list[str] = []
        self.warnings: list[str] = []

    @property
    def is_valid(self) -> bool:
        """Check if validation passed."""
        return len(self.errors) == 0

    def add_error(self, message: str) -> None:
        """Add a validation error."""
        self.errors.append(message)

    def add_warning(self, message: str) -> None:
        """Add a validation warning."""
        self.warnings.append(message)

    def raise_if_invalid(self) -> None:
        """Raise exception if validation failed."""
        if not self.is_valid:
            raise GraphValidationError(
                f"Graph validation failed with {len(self.errors)} error(s)",
                errors=self.errors,
            )


class GraphValidator:
    """
    Validates graph structure and integrity.

    Checks:
    - entry_node_exists: Entry node is defined
    - node_id_unique: All node IDs are unique
    - edge_reference_valid: All edges reference valid nodes
    - no_dead_nodes: No unreachable nodes (except entry)
    """

    def validate(self, graph: Graph) -> ValidationResult:
        """
        Validate a graph structure.

        Args:
            graph: The graph to validate.

        Returns:
            ValidationResult with any errors or warnings.
        """
        result = ValidationResult()

        self._validate_entry_node_exists(graph, result)
        self._validate_node_id_unique(graph, result)
        self._validate_edge_reference_valid(graph, result)
        self._validate_no_dead_nodes(graph, result)

        return result

    def _validate_entry_node_exists(self, graph: Graph, result: ValidationResult) -> None:
        """Check that entry_node references an existing node."""
        entry_ids = {node.id for node in graph.nodes}
        if graph.entry_node not in entry_ids:
            result.add_error(
                f"Entry node '{graph.entry_node}' does not exist in graph nodes"
            )

    def _validate_node_id_unique(self, graph: Graph, result: ValidationResult) -> None:
        """Check that all node IDs are unique."""
        node_ids = [node.id for node in graph.nodes]
        seen: set[str] = set()
        for node_id in node_ids:
            if node_id in seen:
                result.add_error(f"Duplicate node ID: '{node_id}'")
            seen.add(node_id)

    def _validate_edge_reference_valid(self, graph: Graph, result: ValidationResult) -> None:
        """Check that all edges reference valid nodes."""
        node_ids = {node.id for node in graph.nodes}

        for edge in graph.edges:
            if edge.source not in node_ids:
                result.add_error(
                    f"Edge '{edge.id}' references non-existent source node '{edge.source}'"
                )
            if edge.target not in node_ids:
                result.add_error(
                    f"Edge '{edge.id}' references non-existent target node '{edge.target}'"
                )

            # Validate condition target if present
            if edge.condition and edge.condition.target not in node_ids:
                result.add_error(
                    f"Edge '{edge.id}' condition targets non-existent node '{edge.condition.target}'"
                )

    def _validate_no_dead_nodes(self, graph: Graph, result: ValidationResult) -> None:
        """
        Check for unreachable nodes (excluding nodes only reachable via conditional edges).

        A dead node is one that cannot be reached from the entry node.
        """
        # Build adjacency list
        adjacency: dict[str, list[str]] = {node.id: [] for node in graph.nodes}

        for edge in graph.edges:
            if edge.source in adjacency:
                adjacency[edge.source].append(edge.target)

        # BFS from entry node
        reachable: set[str] = set()
        queue = [graph.entry_node]

        while queue:
            current = queue.pop(0)
            if current in reachable:
                continue
            reachable.add(current)
            queue.extend(adjacency.get(current, []))

        # Check for unreachable nodes
        all_nodes = {node.id for node in graph.nodes}
        unreachable = all_nodes - reachable

        for node_id in unreachable:
            node = graph.get_node(node_id)
            result.add_warning(
                f"Node '{node_id}' ({node.name if node else 'unknown'}) is unreachable from entry node"
            )

    def validate_and_raise(self, graph: Graph) -> None:
        """
        Validate and raise exception if invalid.

        Args:
            graph: The graph to validate.

        Raises:
            GraphValidationError: If validation fails.
        """
        result = self.validate(graph)
        result.raise_if_invalid()
