"""LangGraph-based execution engine for GraphAgent.

Unified execution engine using LangGraph StateGraph with:
- Adapter pattern for node execution
- Middleware decorators (retry, logging)
- LangGraph callbacks for event publishing
- Interrupt support for approval/clarification workflows
"""

from __future__ import annotations

import asyncio
import functools
import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable

from langchain_core.callbacks import BaseCallbackHandler
# INTERRUPT is accessed via the internal constants or via types.Interrupt
# We don't import it directly as it's an internal constant
from langgraph.graph import StateGraph

from graphagent.compiler.compiler import WorkflowState
from graphagent.core.exceptions import ExecutionError, GraphNotFoundError
from graphagent.core.models import (
    AtomicNode,
    DynamicNode,
    Edge,
    ExecutionStatus,
    Graph,
    SubgraphNode,
)
from graphagent.events.bus import EventBus
from graphagent.events.models import ExecutionEvent
from graphagent.executor.adapter import ExecutorAdapter
from graphagent.executor.context import ExecutionContext

if TYPE_CHECKING:
    from graphagent.interaction.manager import InteractionManager

logger = logging.getLogger(__name__)


# =============================================================================
# Middleware Decorators
# =============================================================================


def with_retry(max_attempts: int = 3, delay: float = 1.0) -> Callable:
    """
    Retry decorator for node execution.

    Args:
        max_attempts: Maximum number of retry attempts.
        delay: Initial delay between retries in seconds.

    Returns:
        Decorator function.
    """

    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            last_exception = None
            for attempt in range(max_attempts):
                try:
                    return await func(*args, **kwargs)
                except Exception as e:
                    last_exception = e
                    if attempt == max_attempts - 1:
                        raise
                    await asyncio.sleep(delay * (2**attempt))
            if last_exception:
                raise last_exception

        return wrapper

    return decorator


# =============================================================================
# LangGraph Callbacks
# =============================================================================


class EventCallback(BaseCallbackHandler):
    """
    LangGraph callback handler that publishes events to the EventBus.

    Bridges LangGraph execution events to the GraphAgent EventBus for
    external observers (like PushGateway, logging, metrics).
    """

    def __init__(self, event_bus: EventBus, execution_id: str):
        """
        Initialize the event callback handler.

        Args:
            event_bus: The event bus to publish events to.
            execution_id: ID of the current execution.
        """
        self.event_bus = event_bus
        self.execution_id = execution_id

    async def on_node_start(
        self, node_name: str, state: dict[str, Any], **kwargs: Any
    ) -> None:
        """Called when a node starts execution."""
        await self._publish_event(
            "node_started",
            node_id=node_name,
        )

    async def on_node_end(
        self, node_name: str, state: dict[str, Any], **kwargs: Any
    ) -> None:
        """Called when a node finishes execution."""
        await self._publish_event(
            "node_completed",
            node_id=node_name,
        )

    async def on_node_error(
        self, node_name: str, error: Exception, state: dict[str, Any], **kwargs: Any
    ) -> None:
        """Called when a node raises an error."""
        await self._publish_event(
            "node_failed",
            node_id=node_name,
            error=str(error),
        )

    async def _publish_event(
        self,
        event_type: str,
        node_id: str | None = None,
        data: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        """Publish an event to the event bus."""
        event = ExecutionEvent(
            execution_id=self.execution_id,
            event_type=event_type,
            node_id=node_id,
            data=data or {},
            error=error,
        )
        await self.event_bus.publish(event)


class LoggingCallback(BaseCallbackHandler):
    """
    LangGraph callback handler for structured logging.

    Provides detailed logging of node execution lifecycle events.
    """

    def __init__(self, logger: logging.Logger | None = None):
        self.logger = logger or logging.getLogger("graphagent.execution")

    async def on_node_start(
        self, node_name: str, state: dict[str, Any], **kwargs: Any
    ) -> None:
        self.logger.info(f"Node '{node_name}' starting")

    async def on_node_end(
        self, node_name: str, state: dict[str, Any], **kwargs: Any
    ) -> None:
        self.logger.info(f"Node '{node_name}' completed")

    async def on_node_error(
        self, node_name: str, error: Exception, state: dict[str, Any], **kwargs: Any
    ) -> None:
        self.logger.error(f"Node '{node_name}' failed: {error}")

    async def on_graph_start(
        self, state: dict[str, Any], **kwargs: Any
    ) -> None:
        self.logger.debug("Graph execution started")

    async def on_graph_end(
        self, state: dict[str, Any], **kwargs: Any
    ) -> None:
        self.logger.debug("Graph execution ended")


# =============================================================================
# LangGraph Executor
# =============================================================================


class LangGraphExecutor:
    """
    LangGraph-based execution engine for GraphAgent.

    This executor compiles a Graph into a LangGraph StateGraph and executes it.
    It provides:
    - Adapter pattern for node execution (via ExecutorAdapter)
    - Middleware decorators for cross-cutting concerns (retry, logging)
    - LangGraph callbacks for event publishing
    - Interrupt support for approval/clarification workflows
    - Pause/resume/terminate control

    The executor maintains backward compatibility with the original GraphExecutor
    API (execute, pause, resume, get_status).
    """

    def __init__(
        self,
        executor_adapter: ExecutorAdapter,
        event_bus: EventBus | None = None,
        interaction_manager: InteractionManager | None = None,
    ):
        """
        Initialize the LangGraph executor.

        Args:
            executor_adapter: Adapter for executing node logic.
            event_bus: Optional event bus for publishing events.
            interaction_manager: Optional interaction manager for pause/resume interactions.
        """
        self.executor_adapter = executor_adapter
        self.event_bus = event_bus or EventBus()
        self.interaction_manager = interaction_manager

        # Execution tracking
        self._executions: dict[str, ExecutionContext] = {}
        self._graphs: dict[str, tuple[Graph, Any]] = {}  # execution_id -> (graph, compiled)

        # Middleware
        self._middleware: list[Callable] = []

    def add_middleware(self, middleware: Callable) -> None:
        """
        Add middleware to the execution pipeline.

        Args:
            middleware: Callable that takes (node_id, state, context) and returns modified state.
        """
        self._middleware.append(middleware)

    def compile(self, graph: Graph) -> Any:
        """
        Compile a Graph into a LangGraph StateGraph.

        Args:
            graph: The graph to compile.

        Returns:
            Compiled LangGraph.
        """
        workflow = StateGraph(WorkflowState)

        # Add all nodes
        for node in graph.nodes:
            self._add_node(workflow, node, graph)

        # Add edges
        self._add_edges(workflow, graph)

        # Set entry and finish points
        workflow.set_entry_point(graph.entry_node)

        return workflow.compile()

    def _add_node(
        self,
        workflow: StateGraph,
        node: AtomicNode | DynamicNode | SubgraphNode,
        graph: Graph,
    ) -> None:
        """Add a node to the workflow."""
        node_id = node.id

        if isinstance(node, AtomicNode):

            @with_retry(max_attempts=3, delay=1.0)
            async def atomic_node_fn(
                state: WorkflowState,
            ) -> dict[str, Any]:
                return await self._execute_atomic_node(node, state)

            workflow.add_node(node_id, atomic_node_fn)

        elif isinstance(node, DynamicNode):

            @with_retry(max_attempts=3, delay=1.0)
            async def dynamic_node_fn(
                state: WorkflowState,
            ) -> dict[str, Any]:
                return await self._execute_dynamic_node(node, state)

            workflow.add_node(node_id, dynamic_node_fn)

        elif isinstance(node, SubgraphNode):

            @with_retry(max_attempts=3, delay=1.0)
            async def subgraph_node_fn(
                state: WorkflowState,
            ) -> dict[str, Any]:
                return await self._execute_subgraph_node(node, state)

            workflow.add_node(node_id, subgraph_node_fn)

    async def _execute_atomic_node(
        self, node: AtomicNode, state: WorkflowState
    ) -> dict[str, Any]:
        """Execute an atomic node using the executor adapter."""
        # Get context from state
        context = self._get_context_from_state(state)
        node_id = node.id

        # Apply middleware chain
        current_state = dict(state)
        for middleware in self._middleware:
            current_state = await middleware(node_id, current_state, context)

        # Check for interrupt (approval needed)
        interrupt_result = await self._check_and_handle_interrupt(node, current_state, context)
        if interrupt_result is not None:
            return interrupt_result

        # Extract inputs based on mapping
        inputs = {}
        for state_key, node_input in node.input_mapping.items():
            if state_key in current_state:
                inputs[node_input] = current_state[state_key]

        # Add node-specific prompt if available
        if node.prompt:
            inputs["prompt"] = node.prompt

        # Also include full state as context
        inputs["_state"] = current_state

        # Execute via adapter
        result = await self.executor_adapter.execute(
            node_id=node_id,
            executor_type=node.executor,
            inputs=inputs,
            context=context,
        )

        # Apply output mapping
        output = {}
        for node_output, state_key in node.output_mapping.items():
            if node_output in result:
                output[state_key] = result[node_output]

        # Update context history
        context.history.append(
            {
                "node_id": node_id,
                "result": result,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )
        context.node_results[node_id] = result

        return {
            "node_results": {node_id: result},
            "metadata": output,
            "history": context.history,
        }

    async def _execute_dynamic_node(
        self, node: DynamicNode, state: WorkflowState
    ) -> dict[str, Any]:
        """Execute a dynamic node that generates a subgraph at runtime."""
        context = self._get_context_from_state(state)
        node_id = node.id

        logger.info(f"Executing dynamic node: {node_id}")

        try:
            # Prepare inputs for LLM subgraph generation
            llm_inputs = {
                "prompt": node.prompt,
                "state": dict(state),
                "max_nodes": node.max_nodes,
                **node.llm_config,
            }

            # Call LLM via executor adapter to generate subgraph
            generation_result = await self.executor_adapter.execute(
                node_id=node_id,
                executor_type="llm",
                inputs=llm_inputs,
                context=context,
            )

            # Parse generated graph from LLM response
            generated_graph_data = generation_result.get("generated_graph") or generation_result.get(
                "result", {}
            )

            if isinstance(generated_graph_data, str):
                from graphagent.compiler.loader import GraphLoader

                generated_graph = GraphLoader.loads(generated_graph_data)
            elif isinstance(generated_graph_data, dict):
                from graphagent.core.models import Graph

                generated_graph = Graph.model_validate(generated_graph_data)
            else:
                raise ExecutionError(
                    f"Dynamic node '{node_id}' failed to generate valid subgraph",
                    execution_id=context.execution_id,
                    node_id=node_id,
                )

            logger.info(
                f"Dynamic node '{node_id}' generated subgraph: {generated_graph.id} "
                f"with {len(generated_graph.nodes)} nodes"
            )

            # Compile and execute the generated subgraph
            compiled_subgraph = self.compile(generated_graph)
            subgraph_result = await compiled_subgraph.ainvoke(
                dict(state),
                config={"recursion_limit": node.max_nodes * 2},
            )

            subgraph_node_results = subgraph_result.get("node_results", {})
            subgraph_metadata = {
                k: v for k, v in subgraph_result.items()
                if k not in ("node_results", "execution_id", "graph_id")
            }

            context.history.append(
                {
                    "node_id": node_id,
                    "result": {"status": "completed", "generated_graph_id": generated_graph.id},
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )
            context.node_results[node_id] = {
                "status": "completed",
                "generated_graph_id": generated_graph.id,
                "subgraph_results": subgraph_node_results,
            }

            return {
                "node_results": {node_id: context.node_results[node_id]},
                "metadata": subgraph_metadata,
                "history": context.history,
            }

        except Exception as e:
            logger.error(f"Dynamic node '{node_id}' failed: {e}")
            context.history.append(
                {
                    "node_id": node_id,
                    "result": {"status": "failed", "error": str(e)},
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )
            context.node_results[node_id] = {"status": "failed", "error": str(e)}
            return {
                "node_results": {node_id: context.node_results[node_id]},
                "metadata": {"error": str(e)},
                "history": context.history,
            }

    async def _execute_subgraph_node(
        self, node: SubgraphNode, state: WorkflowState
    ) -> dict[str, Any]:
        """Execute a subgraph node that references another graph."""
        from graphagent.registry.store import GraphRegistry

        context = self._get_context_from_state(state)
        node_id = node.id

        logger.info(f"Executing subgraph node: {node_id}, graph_id: {node.graph_id}")

        # Note: We need registry access. In LangGraph context, we'll use
        # the registry from the original graph's metadata if available.
        registry = state.get("_registry")
        if registry is None:
            error_msg = f"Subgraph node '{node_id}' requires a GraphRegistry"
            logger.error(error_msg)
            context.history.append(
                {
                    "node_id": node_id,
                    "result": {"status": "failed", "error": error_msg},
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )
            context.node_results[node_id] = {"status": "failed", "error": error_msg}
            return {
                "node_results": {node_id: context.node_results[node_id]},
                "metadata": {"error": error_msg},
                "history": context.history,
            }

        try:
            # Load the subgraph from registry
            subgraph = registry.load(node.graph_id)
            logger.info(
                f"Loaded subgraph '{node.graph_id}' with {len(subgraph.nodes)} nodes"
            )

            # Map parent state to subgraph inputs
            subgraph_inputs = {}
            for state_key, subgraph_input_key in node.input_mapping.items():
                if state_key in state:
                    subgraph_inputs[subgraph_input_key] = state[state_key]

            for state_key, value in state.items():
                if state_key not in subgraph_inputs:
                    subgraph_inputs[state_key] = value

            # Compile and execute the subgraph
            compiled_subgraph = self.compile(subgraph)
            subgraph_result = await compiled_subgraph.ainvoke(
                subgraph_inputs,
                config={"recursion_limit": 100},
            )

            # Map subgraph outputs back
            output_updates = {}
            for subgraph_output_key, state_key in node.output_mapping.items():
                if subgraph_output_key in subgraph_result:
                    output_updates[state_key] = subgraph_result[subgraph_output_key]

            subgraph_node_results = subgraph_result.get("node_results", {})

            logger.info(
                f"Subgraph node '{node_id}' completed successfully, "
                f"produced results for {len(subgraph_node_results)} nodes"
            )

            context.history.append(
                {
                    "node_id": node_id,
                    "result": {"status": "completed", "graph_id": node.graph_id},
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )
            context.node_results[node_id] = {
                "status": "completed",
                "graph_id": node.graph_id,
                "subgraph_results": subgraph_node_results,
            }

            return {
                "node_results": {node_id: context.node_results[node_id]},
                "metadata": output_updates,
                "history": context.history,
            }

        except Exception as e:
            logger.error(f"Subgraph node '{node_id}' failed: {e}")
            context.history.append(
                {
                    "node_id": node_id,
                    "result": {"status": "failed", "error": str(e)},
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )
            context.node_results[node_id] = {"status": "failed", "error": str(e)}
            return {
                "node_results": {node_id: context.node_results[node_id]},
                "metadata": {"error": str(e)},
                "history": context.history,
            }

    def _get_context_from_state(self, state: WorkflowState) -> ExecutionContext:
        """Get or create ExecutionContext from workflow state."""
        execution_id = state.get("execution_id", "")
        context = self._executions.get(execution_id)
        if context is None:
            context = ExecutionContext(
                execution_id=execution_id,
                graph_id=state.get("graph_id", ""),
                status=ExecutionStatus.RUNNING,
                state=dict(state),
            )
            self._executions[execution_id] = context
        return context

    async def _check_and_handle_interrupt(
        self,
        node: AtomicNode | DynamicNode | SubgraphNode,
        state: dict[str, Any],
        context: ExecutionContext,
    ) -> dict[str, Any] | None:
        """
        Check if a node requires interaction (approval/clarification).

        Args:
            node: The node to check.
            state: Current execution state.
            context: Execution context.

        Returns:
            Dict to update state with if interrupted, None to continue execution.
        """
        if self.interaction_manager is None:
            return None

        # Check node metadata for interaction requirement
        metadata = getattr(node, "metadata", {}) or {}

        if not self._check_interaction_needed(node, state):
            return None

        # Interaction is needed - request approval
        context.status = ExecutionStatus.WAITING_APPROVAL
        response = await self._request_node_interaction(node, state, context)
        context.status = ExecutionStatus.RUNNING

        if not response.approved:
            # Node was rejected
            context.history.append(
                {
                    "node_id": node.id,
                    "result": {"status": "skipped", "reason": response.comment},
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )
            context.node_results[node.id] = {"status": "skipped", "reason": response.comment}
            # Return interrupt signal - this will cause LangGraph to stop
            return {
                "node_results": {node.id: context.node_results[node.id]},
                "metadata": {"_interrupt": True, "reason": response.comment},
                "history": context.history,
            }

        # Approval granted, continue execution
        return None

    def _check_interaction_needed(
        self,
        node: AtomicNode | DynamicNode | SubgraphNode,
        state: dict[str, Any],
    ) -> bool:
        """Check if a node requires interaction."""
        metadata = getattr(node, "metadata", {}) or {}

        # Check if node explicitly requires approval
        if metadata.get("require_approval", False):
            return True

        # Check for high-risk operations
        high_risk_actions = metadata.get("high_risk_actions", [])
        if high_risk_actions:
            return True

        # Check for interactive flag
        if metadata.get("interactive", False):
            return True

        # Check for dangerous operations in node ID
        dangerous_operations = ["delete", "terminate", "kill", "drop", "truncate"]
        node_id_lower = node.id.lower()
        if any(op in node_id_lower for op in dangerous_operations):
            return True

        return False

    async def _request_node_interaction(
        self,
        node: AtomicNode | DynamicNode | SubgraphNode,
        state: dict[str, Any],
        context: ExecutionContext,
    ):
        """Request interaction for a node before execution."""
        from graphagent.interaction.models import InteractionType

        metadata = getattr(node, "metadata", {}) or {}
        high_risk = metadata.get("high_risk_actions", [])

        if high_risk:
            interaction_type = InteractionType.PERMISSION_REQUEST
            content = (
                f"Node '{node.id}' requests the following high-risk operations:\n"
                + "\n".join(f"- {action}" for action in high_risk)
            )
        else:
            interaction_type = InteractionType.CONFIRMATION_REQUEST
            content = (
                f"Node '{node.id}' requests execution.\n"
                f"Description: {getattr(node, 'description', 'None') or 'None'}"
            )

        interaction_context = {
            "node_id": node.id,
            "node_name": getattr(node, "name", node.id),
            "node_type": getattr(node, "node_type", None),
            "current_state": state,
            "metadata": metadata,
        }

        # Publish interaction started event
        await self._publish_event(
            context.execution_id,
            "interaction_started",
            node_id=node.id,
            data={
                "interaction_type": interaction_type.value,
                "content": content,
            },
        )

        # Request interaction
        response = await self.interaction_manager.request_interaction(
            execution_id=context.execution_id,
            node_id=node.id,
            request_type=interaction_type,
            content=content,
            context=interaction_context,
            priority=metadata.get("priority", "normal"),
        )

        # Publish interaction completed event
        await self._publish_event(
            context.execution_id,
            "interaction_completed",
            node_id=node.id,
            data={
                "approved": response.approved,
                "handled_by": response.handled_by,
            },
        )

        return response

    def _add_edges(self, workflow: StateGraph, graph: Graph) -> None:
        """Add edges to the workflow, handling conditional routing."""
        for edge in graph.edges:
            if edge.condition is None:
                # Unconditional edge
                workflow.add_edge(edge.source, edge.target)
            else:
                # Conditional edge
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

    async def _publish_event(
        self,
        execution_id: str,
        event_type: str,
        node_id: str | None = None,
        data: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        """Publish an event to the event bus."""
        event = ExecutionEvent(
            execution_id=execution_id,
            event_type=event_type,
            node_id=node_id,
            data=data or {},
            error=error,
        )
        await self.event_bus.publish(event)

    # =========================================================================
    # Public API (backward compatible with GraphExecutor)
    # =========================================================================

    async def execute(
        self,
        graph: Graph,
        initial_state: dict[str, Any] | None = None,
        execution_id: str | None = None,
    ) -> str:
        """
        Start async execution of a graph.

        Args:
            graph: The graph to execute.
            initial_state: Optional initial state values.
            execution_id: Optional execution ID (generated if not provided).

        Returns:
            Execution ID for tracking.
        """
        # Create execution context
        context = ExecutionContext(
            execution_id=execution_id or "",
            graph_id=graph.id,
            status=ExecutionStatus.RUNNING,
            state=initial_state or {},
            started_at=datetime.now(timezone.utc),
        )

        if not context.execution_id:
            context.execution_id = f"{graph.id}-{context.execution_id}"

        # Store context
        self._executions[context.execution_id] = context

        # Publish start event
        await self._publish_event(
            context.execution_id,
            "execution_started",
            data={"graph_id": graph.id, "initial_state": initial_state},
        )

        # Compile the graph
        compiled = self.compile(graph)

        # Store for later access
        self._graphs[context.execution_id] = (graph, compiled)

        # Prepare initial state for LangGraph
        langgraph_state: WorkflowState = {
            "execution_id": context.execution_id,
            "graph_id": graph.id,
            "current_node": graph.entry_node,
            "node_results": {},
            "history": [],
            "error": None,
            "metadata": {},
        }

        # Merge initial state
        if initial_state:
            langgraph_state.update(initial_state)

        # Add registry if available in metadata
        if hasattr(graph, "metadata") and graph.metadata.get("_registry"):
            langgraph_state["_registry"] = graph.metadata["_registry"]

        # Execute in background
        asyncio.create_task(
            self._run_graph(context.execution_id, compiled, langgraph_state)
        )

        return context.execution_id

    async def _run_graph(
        self,
        execution_id: str,
        compiled_graph: Any,
        initial_state: WorkflowState,
    ) -> None:
        """Run the compiled graph asynchronously."""
        context = self._executions.get(execution_id)
        if context is None:
            return

        callbacks = [
            EventCallback(self.event_bus, execution_id),
            LoggingCallback(),
        ]

        try:
            result = await compiled_graph.ainvoke(
                initial_state,
                config={"callbacks": callbacks},
            )

            # Update context with final state
            if result.get("error"):
                context.status = ExecutionStatus.FAILED
                context.error = result["error"]
            else:
                context.status = ExecutionStatus.COMPLETED

            await self._publish_event(
                execution_id,
                "graph_completed" if context.status == ExecutionStatus.COMPLETED else "graph_failed",
                data={"history": context.history, "node_results": context.node_results},
                error=context.error,
            )

        except Exception as e:
            context.status = ExecutionStatus.FAILED
            context.error = str(e)
            await self._publish_event(
                execution_id,
                "graph_failed",
                error=str(e),
            )

        finally:
            context.completed_at = datetime.now(timezone.utc)
            self._graphs.pop(execution_id, None)

    async def get_status(self, execution_id: str) -> ExecutionContext | None:
        """
        Get the current status of an execution.

        Args:
            execution_id: ID of the execution to query.

        Returns:
            ExecutionContext if found, None otherwise.
        """
        return self._executions.get(execution_id)

    async def pause(self, execution_id: str) -> bool:
        """
        Pause a running execution.

        Note: LangGraph doesn't support true pause/resume in the same way
        as the custom engine. This is a best-effort implementation.

        Args:
            execution_id: ID of the execution to pause.

        Returns:
            True if paused, False if not found or not running.
        """
        context = self._executions.get(execution_id)
        if context and context.can_pause:
            context.status = ExecutionStatus.PAUSED
            await self._publish_event(
                execution_id,
                "execution_paused",
                data={"node_id": context.current_node},
            )
            return True
        return False

    async def resume(self, execution_id: str) -> bool:
        """
        Resume a paused execution.

        Note: For LangGraph, resume will restart execution from the beginning.
        The execution context maintains history so results are preserved.

        Args:
            execution_id: ID of the execution to resume.

        Returns:
            True if resumed, False if not found or not paused.
        """
        context = self._executions.get(execution_id)
        if context and context.can_resume:
            context.status = ExecutionStatus.RUNNING
            await self._publish_event(
                execution_id,
                "execution_resumed",
                data={"node_id": context.current_node},
            )
            return True
        return False

    async def terminate(self, execution_id: str) -> bool:
        """
        Terminate a running or paused execution.

        Args:
            execution_id: ID of the execution to terminate.

        Returns:
            True if terminated, False if not found.
        """
        context = self._executions.get(execution_id)
        if context and not context.is_terminal:
            context.status = ExecutionStatus.TERMINATED
            context.completed_at = datetime.now(timezone.utc)

            await self._publish_event(
                execution_id,
                "execution_terminated",
                data={"node_id": context.current_node},
            )

            # Clean up
            self._graphs.pop(execution_id, None)
            return True
        return False
