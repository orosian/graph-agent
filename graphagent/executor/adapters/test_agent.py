"""Test Agent adapter for executing test commands."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from graphagent.core.exceptions import AdapterError
from graphagent.executor.adapter import ExecutorAdapter
from graphagent.executor.context import ExecutionContext


class TestAgentAdapter(ExecutorAdapter):
    """
    Adapter that executes test commands and parses results.

    Supports:
    - pytest: Parses pytest output for pass/fail
    - npm: Parses npm test output
    - bash: Generic bash commands with exit code
    """

    def __init__(self, timeout: int = 300):
        """
        Initialize the TestAgentAdapter.

        Args:
            timeout: Maximum seconds to wait for test execution.
        """
        self.timeout = timeout

    async def execute(
        self,
        node_id: str,
        executor_type: str,
        inputs: dict[str, Any],
        context: ExecutionContext | None = None,
    ) -> dict[str, Any]:
        """Execute a test command and parse results.

        Args:
            node_id: ID of the node being executed.
            executor_type: Type of executor (must be 'test_agent').
            inputs: Dict containing:
                - command: The test command to run
                - test_type: 'pytest', 'npm', 'bash' (default 'bash')
            context: Optional execution context.

        Returns:
            Dict with status, result, and test_passed boolean.
        """
        if executor_type != "test_agent":
            raise AdapterError(
                f"TestAgentAdapter only handles 'test_agent', got '{executor_type}'"
            )

        command = inputs.get("command")
        if not command:
            raise AdapterError(f"Node '{node_id}' requires a command for test execution")

        test_type = inputs.get("test_type", "bash")

        try:
            process = await asyncio.create_subprocess_exec(
                "/bin/bash",
                "-c",
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            try:
                stdout, stderr = await asyncio.wait_for(
                    process.communicate(),
                    timeout=self.timeout
                )
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                return {
                    "status": "failed",
                    "node_id": node_id,
                    "error": f"Test timed out after {self.timeout}s",
                    "test_passed": False,
                }

            stdout_text = stdout.decode().strip()
            stderr_text = stderr.decode().strip()
            combined_output = stdout_text + "\n" + stderr_text

            if process.returncode == 0:
                # Parse output to determine test results
                parsed = self._parse_test_output(combined_output, test_type)
                return {
                    "status": "completed",
                    "node_id": node_id,
                    "result": combined_output,
                    "test_passed": parsed["test_passed"],
                    "passed_count": parsed.get("passed_count", 0),
                    "failed_count": parsed.get("failed_count", 0),
                    "details": parsed,
                }
            else:
                # Command failed
                parsed = self._parse_test_output(combined_output, test_type)
                return {
                    "status": "failed",
                    "node_id": node_id,
                    "result": combined_output,
                    "test_passed": False,
                    "passed_count": parsed.get("passed_count", 0),
                    "failed_count": parsed.get("failed_count", 0),
                    "details": parsed,
                }

        except FileNotFoundError:
            raise AdapterError(
                f"Test command failed for node '{node_id}': bash not found"
            )
        except Exception as e:
            raise AdapterError(f"Test execution failed for node '{node_id}': {e}") from e

    def _parse_test_output(self, output: str, test_type: str) -> dict[str, Any]:
        """Parse test output based on test type.

        Args:
            output: Raw test command output.
            test_type: Type of test ('pytest', 'npm', 'bash').

        Returns:
            Dict with test_passed, passed_count, failed_count.
        """
        if test_type == "pytest":
            return self._parse_pytest_output(output)
        elif test_type == "npm":
            return self._parse_npm_output(output)
        else:
            return self._parse_bash_output(output)

    def _parse_pytest_output(self, output: str) -> dict[str, Any]:
        """Parse pytest output.

        Args:
            output: pytest stdout/stderr.

        Returns:
            Dict with test_passed, passed_count, failed_count.
        """
        # Match patterns like "5 passed in 1.23s" or "2 failed, 3 passed"
        # Pattern 1: "X passed"
        passed_match = re.search(r'(\d+) passed', output)
        # Pattern 2: "X failed"
        failed_match = re.search(r'(\d+) failed', output)
        # Pattern 3: "X passed, Y failed"
        combined_match = re.search(r'(\d+) passed.*?(\d+) failed', output)

        passed_count = 0
        failed_count = 0

        if combined_match:
            passed_count = int(combined_match.group(1))
            failed_count = int(combined_match.group(2))
        else:
            if passed_match:
                passed_count = int(passed_match.group(1))
            if failed_match:
                failed_count = int(failed_match.group(1))

        # Check for no tests collected
        if "no tests ran" in output.lower() or "collected 0 items" in output:
            return {
                "test_passed": True,
                "passed_count": 0,
                "failed_count": 0,
                "message": "No tests collected",
            }

        # pytest returns 0 for all passing, non-zero otherwise
        test_passed = failed_count == 0

        return {
            "test_passed": test_passed,
            "passed_count": passed_count,
            "failed_count": failed_count,
        }

    def _parse_npm_output(self, output: str) -> dict[str, Any]:
        """Parse npm test output.

        Args:
            output: npm test stdout/stderr.

        Returns:
            Dict with test_passed, passed_count, failed_count.
        """
        # npm test typically exits 0 on success
        if "npm not found" in output.lower():
            return {
                "test_passed": True,  # Graceful handling
                "passed_count": 0,
                "failed_count": 0,
                "message": "npm not available",
            }

        # Look for common npm test output patterns
        passed_match = re.search(r'(\d+) pass', output)
        failed_match = re.search(r'(\d+) fail', output)

        passed_count = int(passed_match.group(1)) if passed_match else 0
        failed_count = int(failed_match.group(1)) if failed_match else 0

        return {
            "test_passed": failed_count == 0,
            "passed_count": passed_count,
            "failed_count": failed_count,
        }

    def _parse_bash_output(self, output: str) -> dict[str, Any]:
        """Parse generic bash output.

        For bash commands, we rely on exit code, not output parsing.

        Args:
            output: Command stdout/stderr.

        Returns:
            Dict with test_passed (based on exit code handling).
        """
        # For bash, we can't determine pass/fail from output alone
        # The caller should check the 'status' field
        return {
            "test_passed": True,  # Will be overridden by status in execute()
            "passed_count": 0,
            "failed_count": 0,
            "message": "Bash command executed",
        }

    async def validate(self, executor_type: str) -> bool:
        """Check if this adapter handles the given executor type.

        Args:
            executor_type: The executor type to validate.

        Returns:
            True if this adapter handles the type.
        """
        return executor_type == "test_agent"
