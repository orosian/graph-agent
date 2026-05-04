"""Lead agent for intent analysis and graph orchestration."""

from __future__ import annotations

import logging
from typing import Any

from graphagent.core.exceptions import GraphNotFoundError
from graphagent.core.models import Graph
from graphagent.executor.context import ExecutionContext
from graphagent.executor.engine import GraphExecutor
from graphagent.registry.store import GraphRegistry

logger = logging.getLogger(__name__)


class LeadAgent:
    """
    Lead agent for intent analysis and graph execution.

    Analyzes user input to determine the appropriate graph to use,
    generates graphs dynamically if needed, and orchestrates execution.
    """

    def __init__(
        self,
        registry: GraphRegistry,
        executor: GraphExecutor,
        graph_generator: Any = None,  # GraphGenerator
    ):
        """
        Initialize the lead agent.

        Args:
            registry: Graph registry for finding/loading graphs.
            executor: Graph executor for running graphs.
            graph_generator: Optional generator for creating graphs from descriptions.
        """
        self.registry = registry
        self.executor = executor
        self.graph_generator = graph_generator

    async def analyze_and_execute(
        self,
        user_input: str,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Analyze user input and execute appropriate graph.

        This is the main entry point for the lead agent.
        It:
        1. Analyzes intent from user input
        2. Finds or generates appropriate graph
        3. Executes the graph
        4. Returns results

        Args:
            user_input: Natural language input from user.
            context: Optional context for execution.

        Returns:
            Dictionary with execution results and metadata.
        """
        logger.info(f"Analyzing user input: {user_input[:100]}...")

        # Determine intent (simplified - could use LLM)
        intent = self._analyze_intent(user_input)

        # Find or generate graph
        graph = await self._find_or_generate_graph(intent, user_input)

        if graph is None:
            return {
                "status": "error",
                "message": "Could not find or generate appropriate graph",
            }

        # Execute graph
        execution_id = await self.executor.execute(
            graph=graph,
            initial_state={
                "user_input": user_input,
                "intent": intent,
                **(context or {}),
            },
        )

        # Get initial status
        exec_context = await self.executor.get_status(execution_id)

        return {
            "status": "started",
            "execution_id": execution_id,
            "graph_id": graph.id,
            "graph_name": graph.name,
            "intent": intent,
        }

    def _analyze_intent(self, user_input: str) -> str:
        """
        Analyze user input to determine intent.

        Args:
            user_input: Raw user input.

        Returns:
            Detected intent string.
        """
        user_lower = user_input.lower()

        if any(kw in user_lower for kw in ["code", "implement", "debug", "refactor", "function"]):
            return "code_development"
        elif any(kw in user_lower for kw in ["research", "analyze", "investigate", "search"]):
            return "research"
        elif any(kw in user_lower for kw in ["test", "testing", "unit test"]):
            return "testing"
        elif any(kw in user_lower for kw in ["deploy", "release", "publish"]):
            return "deployment"
        elif any(kw in user_lower for kw in ["review", "evaluate", "assess"]):
            return "review"
        else:
            return "general"

    async def _find_or_generate_graph(
        self,
        intent: str,
        user_input: str,
    ) -> Graph | None:
        """
        Find an existing graph or generate a new one.

        Args:
            intent: Detected intent.
            user_input: Original user input.

        Returns:
            Graph to execute, or None if none found/generated.
        """
        # Try to find graph by intent mapping
        intent_to_graph = {
            "code_development": "code_dev",
            "research": "research",
            "testing": "testing",
            "deployment": "deployment",
            "review": "review",
        }

        graph_name = intent_to_graph.get(intent, "general")

        # Try to find in registry
        try:
            graph = self.registry.find(name=graph_name)
            if graph:
                logger.info(f"Found existing graph: {graph.id}")
                return graph
        except GraphNotFoundError:
            pass

        # Generate new graph if generator is available
        if self.graph_generator:
            try:
                logger.info(f"Generating new graph for intent: {intent}")
                graph = await self.graph_generator.generate(user_input, intent=intent)
                if graph:
                    # Save to registry
                    self.registry.save(graph)
                    return graph
            except Exception as e:
                logger.error(f"Graph generation failed: {e}")

        # Try generic fallback
        try:
            return self.registry.find(name="general")
        except GraphNotFoundError:
            pass

        return None

    async def get_execution_result(
        self,
        execution_id: str,
        wait: bool = True,
        timeout: float = 60.0,
    ) -> dict[str, Any]:
        """
        Get execution result, optionally waiting for completion.

        Args:
            execution_id: ID of the execution.
            wait: Whether to wait for completion.
            timeout: Maximum time to wait in seconds.

        Returns:
            Execution result dictionary.
        """
        import asyncio

        start_time = asyncio.get_event_loop().time()

        while True:
            context = await self.executor.get_status(execution_id)

            if context is None:
                return {"status": "error", "message": "Execution not found"}

            if context.is_terminal:
                return {
                    "status": context.status.value,
                    "execution_id": execution_id,
                    "result": context.node_results,
                    "history": context.history,
                    "error": context.error,
                }

            if not wait:
                return {
                    "status": context.status.value,
                    "execution_id": execution_id,
                    "current_node": context.current_node,
                }

            # Check timeout
            elapsed = asyncio.get_event_loop().time() - start_time
            if elapsed >= timeout:
                return {
                    "status": "timeout",
                    "execution_id": execution_id,
                    "current_node": context.current_node,
                }

            await asyncio.sleep(0.5)
