"""Graph executor engine for async execution."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from graphagent.core.exceptions import ExecutionError, GraphNotFoundError
from graphagent.core.models import ExecutionStatus, Graph
from graphagent.events.bus import EventBus
from graphagent.events.models import ExecutionEvent
from graphagent.executor.adapter import ExecutorAdapter
from graphagent.executor.context import ExecutionContext

logger = logging.getLogger(__name__)


class GraphExecutor:
    """
    Async graph execution engine.

    Implements the Observer pattern via EventBus for execution events.
    Supports pause/resume/terminate operations.
    Uses middleware chain pattern for the executor pipeline.
    """

    def __init__(
        self,
        executor_adapter: ExecutorAdapter,
        event_bus: EventBus | None = None,
    ):
        """
        Initialize the graph executor.

        Args:
            executor_adapter: Adapter for executing node logic.
            event_bus: Optional event bus for publishing events.
        """
        self.executor_adapter = executor_adapter
        self.event_bus = event_bus or EventBus()

        # Execution tracking
        self._executions: dict[str, ExecutionContext] = {}
        self._tasks: dict[str, asyncio.Task] = {}

        # Middleware chain
        self._middleware: list[Callable] = []

    def add_middleware(self, middleware: Callable) -> None:
        """
        Add middleware to the execution pipeline.

        Middleware functions are called in order before node execution.

        Args:
            middleware: Callable that takes (node_id, state, context) and returns modified state.
        """
        self._middleware.append(middleware)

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
            started_at=datetime.utcnow(),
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

        # Start execution task
        task = asyncio.create_task(self._execute_graph(graph, context))
        self._tasks[context.execution_id] = task

        return context.execution_id

    async def _execute_graph(self, graph: Graph, context: ExecutionContext) -> None:
        """Internal graph execution loop."""
        try:
            current_node_id = graph.entry_node
            context.current_node = current_node_id

            while current_node_id and not context.is_terminal:
                # Check for pause
                if context.status == ExecutionStatus.PAUSED:
                    await asyncio.sleep(0.1)
                    continue

                # Publish node started event
                await self._publish_event(
                    context.execution_id,
                    "node_started",
                    node_id=current_node_id,
                )

                try:
                    # Execute node via adapter
                    node = graph.get_node(current_node_id)
                    if node is None:
                        raise ExecutionError(
                            f"Node '{current_node_id}' not found",
                            execution_id=context.execution_id,
                            node_id=current_node_id,
                        )

                    # Apply middleware chain
                    state = context.state.copy()
                    for middleware in self._middleware:
                        state = await middleware(current_node_id, state, context)

                    # Execute via adapter
                    result = await self.executor_adapter.execute(
                        node_id=current_node_id,
                        executor_type=getattr(node, "executor", "direct"),
                        inputs={"prompt": getattr(node, "prompt", None), **state},
                        context=context,
                    )

                    # Update context
                    context.node_results[current_node_id] = result
                    context.history.append({
                        "node_id": current_node_id,
                        "result": result,
                        "timestamp": datetime.utcnow().isoformat(),
                    })

                    # Publish node completed event
                    await self._publish_event(
                        context.execution_id,
                        "node_completed",
                        node_id=current_node_id,
                        data={"result": result},
                    )

                    # Determine next node
                    current_node_id = await self._get_next_node(graph, current_node_id, context)

                except Exception as e:
                    # Publish node failed event
                    await self._publish_event(
                        context.execution_id,
                        "node_failed",
                        node_id=current_node_id,
                        error=str(e),
                    )
                    context.status = ExecutionStatus.FAILED
                    context.error = str(e)
                    break

            # Mark completion
            if context.status == ExecutionStatus.RUNNING:
                context.status = ExecutionStatus.COMPLETED
                await self._publish_event(
                    context.execution_id,
                    "graph_completed",
                    data={"history": context.history},
                )

        except Exception as e:
            context.status = ExecutionStatus.FAILED
            context.error = str(e)
            await self._publish_event(
                context.execution_id,
                "graph_failed",
                error=str(e),
            )

        finally:
            context.completed_at = datetime.utcnow()
            self._tasks.pop(context.execution_id, None)

    async def _get_next_node(
        self, graph: Graph, current_node_id: str, context: ExecutionContext
    ) -> str | None:
        """Determine the next node to execute based on edges and conditions."""
        outgoing_edges = graph.get_outgoing_edges(current_node_id)

        if not outgoing_edges:
            return None

        # For unconditional edges, return the target
        unconditional = [e for e in outgoing_edges if e.condition is None]
        if unconditional:
            return unconditional[0].target

        # Evaluate conditional edges
        for edge in sorted(outgoing_edges, key=lambda e: -e.priority):
            if edge.condition is None:
                continue

            cond = edge.condition
            field_value = context.state.get(cond.field)

            # Evaluate condition
            result = False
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

            if result:
                # Publish edge routed event
                await self._publish_event(
                    context.execution_id,
                    "edge_routed",
                    node_id=current_node_id,
                    data={"target": edge.target, "condition": cond.field},
                )
                return edge.target

        # Default to first edge if no conditions met
        return outgoing_edges[0].target if outgoing_edges else None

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
            context.completed_at = datetime.utcnow()

            # Cancel the task if running
            task = self._tasks.get(execution_id)
            if task and not task.done():
                task.cancel()

            await self._publish_event(
                execution_id,
                "execution_terminated",
                data={"node_id": context.current_node},
            )
            return True
        return False

    async def _publish_event(
        self,
        execution_id: str,
        event_type: str,
        node_id: str | None = None,
        data: dict | None = None,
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


# Type for middleware
from typing import Callable
