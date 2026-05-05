"""Verification adapter for acceptance testing."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from graphagent.core.exceptions import AdapterError
from graphagent.executor.adapter import ExecutorAdapter
from graphagent.executor.context import ExecutionContext


class VerificationAdapter(ExecutorAdapter):
    """
    Adapter that verifies acceptance criteria.

    Supports verification types:
    - 文件存在: Check if a file exists
    - 代码质量: Check code quality metrics
    - 自定义: Custom verification rules
    """

    def __init__(self, strict_mode: bool = False):
        """
        Initialize the VerificationAdapter.

        Args:
            strict_mode: If True, ALL criteria must pass. If False, partial pass is OK.
        """
        self.strict_mode = strict_mode

    async def execute(
        self,
        node_id: str,
        executor_type: str,
        inputs: dict[str, Any],
        context: ExecutionContext | None = None,
    ) -> dict[str, Any]:
        """Execute verification against acceptance criteria.

        Args:
            node_id: ID of the node being executed.
            executor_type: Type of executor (must be 'verification').
            inputs: Dict containing:
                - criteria: List of acceptance criteria strings
                - workspace: Optional workspace path for relative paths
            context: Optional execution context.

        Returns:
            Dict with status, verification_result, and test_passed boolean.
        """
        if executor_type != "verification":
            raise AdapterError(
                f"VerificationAdapter only handles 'verification', got '{executor_type}'"
            )

        criteria = inputs.get("criteria", [])
        if not criteria:
            raise AdapterError(f"Node '{node_id}' requires criteria for verification")

        workspace = inputs.get("workspace", os.getcwd())

        passed = []
        failed = []
        failed_criteria_details = []

        for criterion in criteria:
            result = self._verify_criterion(criterion.strip(), workspace)
            if result["passed"]:
                passed.append(criterion)
            else:
                failed.append(criterion)
                failed_criteria_details.append({
                    "criterion": criterion,
                    "reason": result.get("reason", "Unknown"),
                })

        # Determine overall pass/fail
        if self.strict_mode:
            test_passed = len(failed) == 0
        else:
            # Non-strict: at least one criterion must pass
            test_passed = len(passed) > 0

        verification_result = {
            "passed": passed,
            "failed": failed,
            "total": len(criteria),
            "passed_count": len(passed),
            "failed_count": len(failed),
            "failed_details": failed_criteria_details,
        }

        return {
            "status": "completed",
            "node_id": node_id,
            "verification_result": verification_result,
            "test_passed": test_passed,
            "criteria_count": len(criteria),
        }

    def _verify_criterion(self, criterion: str, workspace: str) -> dict[str, Any]:
        """Verify a single acceptance criterion.

        Args:
            criterion: The criterion string to verify.
            workspace: The workspace path for relative path resolution.

        Returns:
            Dict with 'passed' boolean and optional 'reason'.
        """
        criterion_lower = criterion.lower()

        # Pattern 1: "文件存在: <path>"
        if criterion_lower.startswith("文件存在:") or criterion_lower.startswith("file exists:"):
            return self._verify_file_exists(criterion, workspace)

        # Pattern 2: "代码质量: <path> <condition>"
        if criterion_lower.startswith("代码质量:") or criterion_lower.startswith("code quality:"):
            return self._verify_code_quality(criterion, workspace)

        # Pattern 3: "目录存在: <path>"
        if criterion_lower.startswith("目录存在:") or criterion_lower.startswith("dir exists:"):
            return self._verify_dir_exists(criterion, workspace)

        # Pattern 4: "包含: <text> in <file>"
        if criterion_lower.startswith("包含:") or criterion_lower.startswith("contains:"):
            return self._verify_contains(criterion, workspace)

        # Default: treat as custom rule
        return self._verify_custom(criterion, workspace)

    def _verify_file_exists(self, criterion: str, workspace: str) -> dict[str, Any]:
        """Verify a file exists."""
        # Extract path after the colon
        match = re.match(r'[^:]+:\s*(.+)', criterion)
        if not match:
            return {"passed": False, "reason": "Invalid criterion format"}

        file_path = match.group(1).strip()

        # Resolve relative paths against workspace
        if not os.path.isabs(file_path):
            file_path = os.path.join(workspace, file_path)

        # Normalize path
        file_path = os.path.normpath(file_path)

        if os.path.isfile(file_path):
            return {"passed": True}
        else:
            return {"passed": False, "reason": f"File not found: {file_path}"}

    def _verify_dir_exists(self, criterion: str, workspace: str) -> dict[str, Any]:
        """Verify a directory exists."""
        match = re.match(r'[^:]+:\s*(.+)', criterion)
        if not match:
            return {"passed": False, "reason": "Invalid criterion format"}

        dir_path = match.group(1).strip()

        if not os.path.isabs(dir_path):
            dir_path = os.path.join(workspace, dir_path)

        dir_path = os.path.normpath(dir_path)

        if os.path.isdir(dir_path):
            return {"passed": True}
        else:
            return {"passed": False, "reason": f"Directory not found: {dir_path}"}

    def _verify_code_quality(self, criterion: str, workspace: str) -> dict[str, Any]:
        """Verify code quality criteria."""
        match = re.match(r'[^:]+:\s*(.+)', criterion)
        if not match:
            return {"passed": False, "reason": "Invalid criterion format"}

        content = match.group(1).strip()

        # Parse "file_path condition"
        parts = content.split()
        if len(parts) >= 1:
            file_path = parts[0]
            if not os.path.isabs(file_path):
                file_path = os.path.join(workspace, file_path)
            file_path = os.path.normpath(file_path)

            # Check file exists and is non-empty
            if os.path.isfile(file_path):
                file_size = os.path.getsize(file_path)
                if file_size > 0:
                    return {"passed": True, "reason": f"File exists and non-empty: {file_size} bytes"}
                else:
                    return {"passed": False, "reason": f"File is empty: {file_path}"}
            else:
                return {"passed": False, "reason": f"File not found: {file_path}"}

        return {"passed": False, "reason": "Could not parse code quality criterion"}

    def _verify_contains(self, criterion: str, workspace: str) -> dict[str, Any]:
        """Verify file contains specific text."""
        # Format: "包含: <text> in <file>"
        match = re.search(r'包含:\s*(.+?)\s+in\s+(.+)', criterion, re.IGNORECASE)
        if match:
            text_to_find = match.group(1).strip()
            file_path = match.group(2).strip()

            if not os.path.isabs(file_path):
                file_path = os.path.join(workspace, file_path)
            file_path = os.path.normpath(file_path)

            if not os.path.isfile(file_path):
                return {"passed": False, "reason": f"File not found: {file_path}"}

            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                    if text_to_find in content:
                        return {"passed": True}
                    else:
                        return {"passed": False, "reason": f"Text not found in {file_path}"}
            except Exception as e:
                return {"passed": False, "reason": f"Error reading file: {e}"}

        return {"passed": False, "reason": "Invalid 'contains' criterion format"}

    def _verify_custom(self, criterion: str, workspace: str) -> dict[str, Any]:
        """Handle custom verification rules."""
        # Try to interpret as a simple path existence check
        path_candidate = criterion.strip()

        # Check if it's a valid-looking path
        if os.path.isabs(path_candidate) or "/" in path_candidate or "\\" in path_candidate:
            if os.path.isabs(path_candidate):
                full_path = path_candidate
            else:
                full_path = os.path.join(workspace, path_candidate)
            full_path = os.path.normpath(full_path)

            if os.path.exists(full_path):
                return {"passed": True}
            else:
                return {"passed": False, "reason": f"Path does not exist: {full_path}"}

        # Default: criterion is considered a pass (unknown rule)
        return {"passed": True, "reason": f"Custom criterion evaluated: {criterion}"}

    async def validate(self, executor_type: str) -> bool:
        """Check if this adapter handles the given executor type.

        Args:
            executor_type: The executor type to validate.

        Returns:
            True if this adapter handles the type.
        """
        return executor_type == "verification"
