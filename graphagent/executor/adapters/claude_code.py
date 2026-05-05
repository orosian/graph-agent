"""Claude Code adapter for executing nodes via Claude CLI subprocess."""

from __future__ import annotations

import asyncio
from typing import Any

from graphagent.core.exceptions import AdapterError
from graphagent.executor.adapter import ExecutorAdapter
from graphagent.executor.context import ExecutionContext


class ClaudeCodeAdapter(ExecutorAdapter):
    """
    Adapter that executes nodes by calling Claude Code CLI via subprocess.

    Uses `claude --print` for non-interactive execution.
    """

    def __init__(self, claude_path: str = "claude"):
        self.claude_path = claude_path

    async def execute(
        self,
        node_id: str,
        executor_type: str,
        inputs: dict[str, Any],
        context: ExecutionContext,
    ) -> dict[str, Any]:
        """Execute a node via Claude Code CLI.

        Builds a prompt from inputs and runs `claude --print <prompt>`.
        Returns the CLI stdout as the result.
        """
        if executor_type != "claude_code":
            raise AdapterError(
                f"ClaudeCodeAdapter only handles 'claude_code', got '{executor_type}'"
            )

        prompt = inputs.get("prompt", "")
        if not prompt:
            raise AdapterError(f"Node '{node_id}' requires a prompt for Claude Code execution")

        try:
            process = await asyncio.create_subprocess_exec(
                self.claude_path,
                "--print",
                prompt,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await process.communicate()

            if process.returncode != 0:
                return {
                    "status": "failed",
                    "node_id": node_id,
                    "error": stderr.decode().strip(),
                    "result": None,
                }

            return {
                "status": "completed",
                "node_id": node_id,
                "result": stdout.decode().strip(),
            }
        except FileNotFoundError:
            raise AdapterError(
                f"Claude Code CLI not found at '{self.claude_path}'. "
                "Please install Claude Code."
            )
        except Exception as e:
            raise AdapterError(f"Claude Code execution failed for node '{node_id}': {e}") from e

    async def validate(self, executor_type: str) -> bool:
        """Check if Claude Code CLI is available."""
        if executor_type != "claude_code":
            return False

        try:
            process = await asyncio.create_subprocess_exec(
                self.claude_path,
                "--version",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await process.communicate()
            return process.returncode == 0
        except FileNotFoundError:
            return False
