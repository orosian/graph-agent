"""Custom exceptions for GraphAgent."""


class GraphAgentError(Exception):
    """Base exception for all GraphAgent errors."""

    pass


class GraphNotFoundError(GraphAgentError):
    """Raised when a graph is not found in the registry."""

    def __init__(self, graph_id: str):
        self.graph_id = graph_id
        super().__init__(f"Graph with ID '{graph_id}' not found")


class NodeNotFoundError(GraphAgentError):
    """Raised when a node is not found in a graph."""

    def __init__(self, node_id: str, graph_id: str | None = None):
        self.node_id = node_id
        self.graph_id = graph_id
        if graph_id:
            super().__init__(f"Node with ID '{node_id}' not found in graph '{graph_id}'")
        else:
            super().__init__(f"Node with ID '{node_id}' not found")


class GraphValidationError(GraphAgentError):
    """Raised when graph validation fails."""

    def __init__(self, message: str, errors: list[str] | None = None):
        self.errors = errors or []
        super().__init__(message)


class ExecutionError(GraphAgentError):
    """Raised when graph execution fails."""

    def __init__(self, message: str, execution_id: str | None = None, node_id: str | None = None):
        self.execution_id = execution_id
        self.node_id = node_id
        super().__init__(message)


class RegistryError(GraphAgentError):
    """Raised when registry operations fail."""

    pass


class CompilationError(GraphAgentError):
    """Raised when graph compilation fails."""

    pass


class AdapterError(GraphAgentError):
    """Raised when executor adapter operations fail."""

    pass
