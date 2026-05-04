"""Executor adapter protocol and implementations."""

from __future__ import annotations

import asyncio
import subprocess
from abc import ABC, abstractmethod
from typing import Any, Callable, Coroutine

from graphagent.core.exceptions import AdapterError
from graphagent.executor.context import ExecutionContext


class ExecutorAdapter(ABC):
    """
    Abstract base class for executor adapters.

    Implements the Adapter pattern for different execution backends.
    """

    @abstractmethod
    async def execute(
        self,
        node_id: str,
        executor_type: str,
        inputs: dict[str, Any],
        context: ExecutionContext,
    ) -> dict[str, Any]:
        """
        Execute a node with the given inputs.

        Args:
            node_id: ID of the node being executed.
            executor_type: Type of executor to use.
            inputs: Input parameters for execution.
            context: Current execution context.

        Returns:
            Execution results as a dictionary.
        """
        pass

    @abstractmethod
    async def validate(self, executor_type: str) -> bool:
        """
        Validate that an executor type is available.

        Args:
            executor_type: Type of executor to validate.

        Returns:
            True if valid, False otherwise.
        """
        pass


class DirectExecutor(ExecutorAdapter):
    """
    Direct executor adapter for sync/async callables.

    Wraps callable functions for direct execution.
    """

    def __init__(self):
        """Initialize the direct executor."""
        self._executors: dict[str, Callable] = {}
        self._register_default_executors()

    def _register_default_executors(self) -> None:
        """Register default built-in executors."""

        async def default_executor(
            node_id: str, inputs: dict[str, Any], context: ExecutionContext
        ) -> dict[str, Any]:
            """Default executor that echoes inputs."""
            await asyncio.sleep(0)  # Yield to event loop
            return {
                "status": "completed",
                "node_id": node_id,
                "result": inputs.get("prompt", "No prompt provided"),
            }

        self._executors["direct"] = default_executor
        self._executors["default"] = default_executor

    def register_executor(self, name: str, executor: Callable) -> None:
        """
        Register a custom executor callable.

        Args:
            name: Name to register the executor under.
            executor: Callable that takes (node_id, inputs, context).
        """
        self._executors[name] = executor

    async def execute(
        self,
        node_id: str,
        executor_type: str,
        inputs: dict[str, Any],
        context: ExecutionContext,
    ) -> dict[str, Any]:
        """Execute using a registered callable."""
        if executor_type not in self._executors:
            # Try to use default
            if "default" in self._executors:
                executor_type = "default"
            else:
                raise AdapterError(f"Unknown executor type: {executor_type}")

        executor = self._executors[executor_type]

        try:
            # Check if executor is async or sync
            if asyncio.iscoroutinefunction(executor):
                return await executor(node_id, inputs, context)
            else:
                # Run sync executor in thread pool
                loop = asyncio.get_event_loop()
                return await loop.run_in_executor(None, lambda: executor(node_id, inputs, context))
        except Exception as e:
            raise AdapterError(f"Executor failed for node '{node_id}': {e}") from e

    async def validate(self, executor_type: str) -> bool:
        """Check if executor type is registered."""
        return executor_type in self._executors


class ClaudeCodeExecutor(ExecutorAdapter):
    """
    Executor adapter for Claude Code CLI.

    Executes nodes via subprocess calls to Claude Code.
    """

    def __init__(self, claude_code_path: str = "claude-code"):
        """
        Initialize the Claude Code executor.

        Args:
            claude_code_path: Path to Claude Code CLI executable.
        """
        self.claude_code_path = claude_code_path

    async def execute(
        self,
        node_id: str,
        executor_type: str,
        inputs: dict[str, Any],
        context: ExecutionContext,
    ) -> dict[str, Any]:
        """Execute via Claude Code CLI subprocess."""
        if executor_type != "claude-code":
            raise AdapterError(f"ClaudeCodeExecutor only supports 'claude-code', got '{executor_type}'")

        prompt = inputs.get("prompt", "")
        if not prompt:
            raise AdapterError(f"Node '{node_id}' requires a prompt for Claude Code execution")

        try:
            # Run Claude Code in subprocess
            process = await asyncio.create_subprocess_exec(
                self.claude_code_path,
                "--print",
                "--prompt",
                prompt,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            stdout, stderr = await process.communicate()

            if process.returncode != 0:
                raise AdapterError(
                    f"Claude Code failed for node '{node_id}': {stderr.decode()}"
                )

            return {
                "status": "completed",
                "node_id": node_id,
                "result": stdout.decode().strip(),
            }
        except FileNotFoundError:
            raise AdapterError(
                f"Claude Code not found at '{self.claude_code_path}'. "
                "Please install Claude Code CLI."
            )
        except Exception as e:
            raise AdapterError(f"Claude Code execution failed for node '{node_id}': {e}") from e

    async def validate(self, executor_type: str) -> bool:
        """Check if Claude Code is available."""
        if executor_type != "claude-code":
            return False

        try:
            process = await asyncio.create_subprocess_exec(
                self.claude_code_path,
                "--version",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await process.communicate()
            return process.returncode == 0
        except FileNotFoundError:
            return False
