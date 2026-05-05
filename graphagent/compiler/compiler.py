"""Graph compiler to LangGraph StateGraph."""

from __future__ import annotations

import logging
from typing import Any, Callable, TypedDict

from langgraph.graph import StateGraph

from graphagent.core.exceptions import CompilationError, NodeNotFoundError
from graphagent.core.models import AtomicNode, DynamicNode, Edge, Graph, NodeType, SubgraphNode
from graphagent.executor.adapter import ExecutorAdapter
from graphagent.executor.context import ExecutionContext

logger = logging.getLogger(__name__)

# Optional registry import with graceful fallback
try:
    from graphagent.registry.store import GraphRegistry
except ImportError:
    GraphRegistry = None  # type: ignore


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

    def __init__(
        self,
        executor_adapter: ExecutorAdapter,
        registry: GraphRegistry | None = None,
    ):
        """
        Initialize the compiler.

        Args:
            executor_adapter: Adapter for executing node logic.
            registry: Optional registry for loading subgraphs.
        """
        self.executor_adapter = executor_adapter
        self.registry = registry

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
        """
        Execute a dynamic node that generates a subgraph at runtime.

        The dynamic node uses its prompt template and current state to generate
        a subgraph via LLM, then compiles and executes that subgraph.

        Args:
            node: The dynamic node to execute.
            state: Current workflow state.
            context: Execution context.

        Returns:
            Dictionary with node_results and metadata.
        """
        logger.info(f"Executing dynamic node: {node.id}")

        try:
            # Prepare inputs for LLM subgraph generation
            # Include state context and the node's prompt template
            llm_inputs = {
                "prompt": node.prompt,
                "state": dict(state),
                "max_nodes": node.max_nodes,
                **node.llm_config,
            }

            # Call LLM via executor adapter to generate subgraph YAML/JSON
            generation_result = await self.executor_adapter.execute(
                node_id=node.id,
                executor_type="llm",  # Use LLM executor for graph generation
                inputs=llm_inputs,
                context=context,
            )

            # Parse generated graph from LLM response
            generated_graph_data = generation_result.get("generated_graph")
            if not generated_graph_data:
                # Fallback: try to parse 'result' as graph YAML
                generated_graph_data = generation_result.get("result", {})

            if isinstance(generated_graph_data, str):
                # Treat as YAML string, parse it
                from graphagent.compiler.loader import GraphLoader
                generated_graph = GraphLoader.loads(generated_graph_data)
            elif isinstance(generated_graph_data, dict):
                # Treat as dict, validate and use
                generated_graph = Graph.model_validate(generated_graph_data)
            else:
                raise CompilationError(
                    f"Dynamic node '{node.id}' failed to generate valid subgraph"
                )

            logger.info(
                f"Dynamic node '{node.id}' generated subgraph: {generated_graph.id} "
                f"with {len(generated_graph.nodes)} nodes"
            )

            # Compile the generated subgraph
            compiled_subgraph = self.compile(generated_graph)

            # Prepare initial state for subgraph execution
            subgraph_initial_state = dict(state)

            # Execute the compiled subgraph
            # Note: In LangGraph, we invoke the compiled graph with initial state
            subgraph_result = await compiled_subgraph.ainvoke(
                subgraph_initial_state,
                config={"recursion_limit": node.max_nodes * 2},
            )

            # Extract results from subgraph execution
            subgraph_node_results = subgraph_result.get("node_results", {})
            subgraph_metadata = {
                k: v for k, v in subgraph_result.items()
                if k not in ("node_results", "execution_id", "graph_id")
            }

            return {
                "node_results": {
                    node.id: {
                        "status": "completed",
                        "generated_graph_id": generated_graph.id,
                        "subgraph_results": subgraph_node_results,
                    }
                },
                "metadata": subgraph_metadata,
            }

        except Exception as e:
            logger.error(f"Dynamic node '{node.id}' failed: {e}")
            return {
                "node_results": {
                    node.id: {"status": "failed", "error": str(e)}
                },
                "metadata": {"error": str(e)},
            }

    async def _execute_subgraph_node(
        self, node: SubgraphNode, state: WorkflowState, context: ExecutionContext
    ) -> dict[str, Any]:
        """
        Execute a subgraph node that references another graph.

        Loads the referenced graph from the registry, maps parent state to
        subgraph inputs, executes the subgraph, and maps outputs back.

        Args:
            node: The subgraph node to execute.
            state: Current workflow state.
            context: Execution context.

        Returns:
            Dictionary with node_results and metadata.
        """
        logger.info(f"Executing subgraph node: {node.id}, graph_id: {node.graph_id}")

        # Check if registry is available
        if self.registry is None:
            error_msg = (
                f"Subgraph node '{node.id}' requires a GraphRegistry but none was provided"
            )
            logger.error(error_msg)
            return {
                "node_results": {node.id: {"status": "failed", "error": error_msg}},
                "metadata": {"error": error_msg},
            }

        try:
            # Step 1: Load the subgraph from registry
            subgraph = self.registry.load(node.graph_id)
            logger.info(
                f"Loaded subgraph '{node.graph_id}' with {len(subgraph.nodes)} nodes"
            )

            # Step 2: Map parent state to subgraph inputs via input_mapping
            subgraph_inputs = {}
            for state_key, subgraph_input_key in node.input_mapping.items():
                if state_key in state:
                    subgraph_inputs[subgraph_input_key] = state[state_key]

            # Also include any node_results from parent graph that might be needed
            for state_key, value in state.items():
                if state_key not in subgraph_inputs:
                    subgraph_inputs[state_key] = value

            # Step 3: Compile the subgraph
            compiled_subgraph = self.compile(subgraph)

            # Step 4: Execute the subgraph with mapped inputs
            subgraph_result = await compiled_subgraph.ainvoke(
                subgraph_inputs,
                config={"recursion_limit": 100},
            )

            # Step 5: Map subgraph outputs back to parent state via output_mapping
            output_updates = {}
            for subgraph_output_key, state_key in node.output_mapping.items():
                if subgraph_output_key in subgraph_result:
                    output_updates[state_key] = subgraph_result[subgraph_output_key]

            # Also preserve key subgraph results
            subgraph_node_results = subgraph_result.get("node_results", {})

            logger.info(
                f"Subgraph node '{node.id}' completed successfully, "
                f"produced results for {len(subgraph_node_results)} nodes"
            )

            return {
                "node_results": {
                    node.id: {
                        "status": "completed",
                        "graph_id": node.graph_id,
                        "subgraph_results": subgraph_node_results,
                    }
                },
                "metadata": output_updates,
            }

        except Exception as e:
            logger.error(f"Subgraph node '{node.id}' failed: {e}")
            return {
                "node_results": {
                    node.id: {"status": "failed", "error": str(e)}
                },
                "metadata": {"error": str(e)},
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

    async def compile_from_prompt(
        self,
        prompt: str,
        context: dict[str, Any] | None = None,
        draft: bool = False,
    ) -> Graph:
        """Generate a Graph from natural language prompt.

        This is a simple template-based generator. For production,
        this should use an LLM to generate the graph structure.

        Args:
            prompt: Natural language description of the task.
            context: Additional context for graph generation.
            draft: If True, generate a draft graph for review.

        Returns:
            Generated Graph instance.
        """
        import uuid

        from graphagent.core.models import AtomicNode, Edge, Graph

        context = context or {}

        # Simple template-based graph generation
        graph_id = str(uuid.uuid4())
        node_id = f"task_{graph_id[:8]}"

        # Create execution node
        node = AtomicNode(
            id=node_id,
            name="Task Execution",
            prompt=prompt,
            metadata={"draft": draft, "source": "prompt"},
        )

        # Create end node
        end_id = f"end_{graph_id[:8]}"
        end_node = AtomicNode(
            id=end_id,
            name="End",
            prompt="Mark task as completed",
        )

        # Create graph
        graph = Graph(
            id=graph_id,
            name=f"Generated: {prompt[:30]}...",
            description=f"Auto-generated from prompt: {prompt}",
            nodes=[node, end_node],
            edges=[
                Edge(
                    id=f"flow_{node_id}_{end_id}",
                    source=node_id,
                    target=end_id,
                )
            ],
            entry_node=node_id,
            metadata={"draft": draft, "source": "prompt"},
        )

        return graph
