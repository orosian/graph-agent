"""Graph compiler to LangGraph StateGraph."""

from __future__ import annotations

from typing import Any, Callable, TypedDict

from langgraph.graph import StateGraph

from graphagent.core.exceptions import CompilationError, NodeNotFoundError
from graphagent.core.models import AtomicNode, DynamicNode, Edge, Graph, NodeType, SubgraphNode
from graphagent.executor.adapter import ExecutorAdapter
from graphagent.executor.context import ExecutionContext


# Type for workflow state
class WorkflowState(TypedDict, total=False):
    """Unified state passed through the workflow."""

    execution_id: str
    graph_id: str
    current_node: str | None
    node_results: dict[str, Any]
    history: list[dict[str, Any]]
    error: str | None
    metadata: dict[str, Any]


class GraphCompiler:
    """
    Compiles a Graph into a LangGraph StateGraph.

    Uses the Adapter pattern for executor implementations.
    Supports conditional edges for routing.
    """

    def __init__(self, executor_adapter: ExecutorAdapter):
        """
        Initialize the compiler.

        Args:
            executor_adapter: Adapter for executing node logic.
        """
        self.executor_adapter = executor_adapter

    def compile(self, graph: Graph) -> StateGraph:
        """
        Compile a Graph into a LangGraph StateGraph.

        Args:
            graph: The graph to compile.

        Returns:
            Compiled LangGraph StateGraph.

        Raises:
            CompilationError: If compilation fails.
        """
        try:
            # Create the state graph
            workflow = StateGraph(WorkflowState)

            # Add all nodes
            for node in graph.nodes:
                self._add_node(workflow, node, graph)

            # Add edges
            self._add_edges(workflow, graph)

            # Set entry and finish points
            workflow.set_entry_point(graph.entry_node)

            # Compile and return
            return workflow.compile()
        except Exception as e:
            raise CompilationError(f"Failed to compile graph '{graph.id}': {e}") from e

    def _add_node(
        self, workflow: StateGraph, node: AtomicNode | DynamicNode | SubgraphNode, graph: Graph
    ) -> None:
        """Add a node to the workflow."""
        node_id = node.id

        if isinstance(node, AtomicNode):
            # Create a node function that uses the executor adapter
            async def atomic_node_fn(
                state: WorkflowState, context: ExecutionContext
            ) -> dict[str, Any]:
                return await self._execute_atomic_node(node, state, context)

            workflow.add_node(node_id, atomic_node_fn)

        elif isinstance(node, DynamicNode):
            # Dynamic node - generates subgraph at runtime
            async def dynamic_node_fn(
                state: WorkflowState, context: ExecutionContext
            ) -> dict[str, Any]:
                return await self._execute_dynamic_node(node, state, context)

            workflow.add_node(node_id, dynamic_node_fn)

        elif isinstance(node, SubgraphNode):
            # Subgraph node - references another graph
            async def subgraph_node_fn(
                state: WorkflowState, context: ExecutionContext
            ) -> dict[str, Any]:
                return await self._execute_subgraph_node(node, state, context)

            workflow.add_node(node_id, subgraph_node_fn)

    async def _execute_atomic_node(
        self, node: AtomicNode, state: WorkflowState, context: ExecutionContext
    ) -> dict[str, Any]:
        """Execute an atomic node using the executor adapter."""
        # Extract inputs based on mapping
        inputs = {}
        for state_key, node_input in node.input_mapping.items():
            if state_key in state:
                inputs[node_input] = state[state_key]

        # Add node-specific prompt if available
        if node.prompt:
            inputs["prompt"] = node.prompt

        # Execute via adapter
        result = await self.executor_adapter.execute(
            node_id=node.id,
            executor_type=node.executor,
            inputs=inputs,
            context=context,
        )

        # Apply output mapping
        output = {}
        for node_output, state_key in node.output_mapping.items():
            if node_output in result:
                output[state_key] = result[node_output]

        return {
            "node_results": {node.id: result},
            "metadata": output,
        }

    async def _execute_dynamic_node(
        self, node: DynamicNode, state: WorkflowState, context: ExecutionContext
    ) -> dict[str, Any]:
        """Execute a dynamic node that generates a subgraph."""
        # Dynamic nodes generate subgraph based on prompt and current state
        # This is a placeholder - actual implementation would call LLM to generate
        return {
            "node_results": {node.id: {"status": "dynamic_node_placeholder"}},
            "metadata": {},
        }

    async def _execute_subgraph_node(
        self, node: SubgraphNode, state: WorkflowState, context: ExecutionContext
    ) -> dict[str, Any]:
        """Execute a subgraph node that references another graph."""
        # Subgraph nodes would trigger execution of another graph
        # This is a placeholder - actual implementation would invoke sub-graph
        return {
            "node_results": {node.id: {"status": "subgraph_node_placeholder", "graph_id": node.graph_id}},
            "metadata": {},
        }

    def _add_edges(self, workflow: StateGraph, graph: Graph) -> None:
        """Add edges to the workflow, handling conditional routing."""
        for edge in graph.edges:
            if edge.condition is None:
                # Unconditional edge
                workflow.add_edge(edge.source, edge.target)
            else:
                # Conditional edge - create a conditional function
                condition_fn = self._create_condition_function(edge)
                workflow.add_conditional_edges(
                    edge.source,
                    condition_fn,
                    {edge.condition.target: edge.target},
                )

    def _create_condition_function(self, edge: Edge) -> Callable[[WorkflowState], str]:
        """Create a condition function for conditional edge routing."""

        def condition(state: WorkflowState) -> str:
            if edge.condition is None:
                return edge.target

            cond = edge.condition
            field_value = state.get(cond.field)

            # Evaluate condition
            if cond.operator == "eq":
                result = field_value == cond.value
            elif cond.operator == "ne":
                result = field_value != cond.value
            elif cond.operator == "gt":
                result = field_value > cond.value
            elif cond.operator == "lt":
                result = field_value < cond.value
            elif cond.operator == "gte":
                result = field_value >= cond.value
            elif cond.operator == "lte":
                result = field_value <= cond.value
            elif cond.operator == "in":
                result = field_value in cond.value
            elif cond.operator == "not_in":
                result = field_value not in cond.value
            else:
                result = False

            return cond.target if result else edge.target

        return condition
