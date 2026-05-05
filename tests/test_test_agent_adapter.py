"""Tests for TestAgentAdapter."""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from graphagent.executor.adapters.test_agent import TestAgentAdapter
from graphagent.core.exceptions import AdapterError


class TestTestAgentAdapter:
    """Test suite for TestAgentAdapter."""

    def test_adapter_initialization(self):
        """Test adapter can be initialized."""
        adapter = TestAgentAdapter()
        assert adapter is not None

    def test_adapter_with_custom_timeout(self):
        """Test adapter with custom timeout."""
        adapter = TestAgentAdapter(timeout=60)
        assert adapter.timeout == 60

    @pytest.mark.asyncio
    async def test_validate_returns_true_for_test_agent(self):
        """Test validate returns True only for test_agent type."""
        adapter = TestAgentAdapter()
        assert await adapter.validate("test_agent") is True
        assert await adapter.validate("other") is False
        assert await adapter.validate("e2e_agent") is False

    @pytest.mark.asyncio
    async def test_execute_runs_pytest(self):
        """Test executing pytest command."""
        adapter = TestAgentAdapter()
        result = await adapter.execute(
            node_id="unit_test",
            executor_type="test_agent",
            inputs={"command": "cd /root/projects/graphagent && /usr/bin/python3 -m pytest tests/test_models.py::TestAtomicNode::test_atomic_node_creation -v", "test_type": "pytest"},
            context=None
        )
        # Result status can be 'completed' or 'failed' depending on test outcome
        assert result["status"] in ("completed", "failed")
        assert "test_passed" in result
        assert isinstance(result["test_passed"], bool)

    @pytest.mark.asyncio
    async def test_execute_handles_failure(self):
        """Test execute handles command failure."""
        adapter = TestAgentAdapter()
        result = await adapter.execute(
            node_id="unit_test",
            executor_type="test_agent",
            inputs={"command": "exit 1", "test_type": "bash"},
            context=None
        )
        assert result["status"] == "failed"
        assert result["test_passed"] is False

    @pytest.mark.asyncio
    async def test_execute_missing_command(self):
        """Test execute raises error when command is missing."""
        adapter = TestAgentAdapter()
        with pytest.raises(AdapterError) as exc_info:
            await adapter.execute(
                node_id="unit_test",
                executor_type="test_agent",
                inputs={},
                context=None
            )
        assert "requires a command" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_parse_pytest_output_success(self):
        """Test parsing successful pytest output."""
        output = "tests/test_models.py::test PASSED [50%]\ntests/test_other.py::test PASSED [100%]\n\n========== 2 passed in 0.5s =========="
        adapter = TestAgentAdapter()
        parsed = adapter._parse_pytest_output(output)
        assert parsed["test_passed"] is True
        assert parsed["passed_count"] == 2
        assert parsed["failed_count"] == 0

    @pytest.mark.asyncio
    async def test_parse_pytest_output_failure(self):
        """Test parsing failed pytest output."""
        output = "tests/test_models.py::test FAILED [50%]\n\n========== 1 failed, 1 passed in 0.5s ==========\n\n======= FAILURES =======\ntest error"
        adapter = TestAgentAdapter()
        parsed = adapter._parse_pytest_output(output)
        assert parsed["test_passed"] is False
        assert parsed["failed_count"] == 1

    @pytest.mark.asyncio
    async def test_execute_with_npm_test(self):
        """Test executing npm test command."""
        adapter = TestAgentAdapter()
        result = await adapter.execute(
            node_id="e2e_test",
            executor_type="test_agent",
            inputs={"command": "npm test 2>&1 || echo 'npm not found'", "test_type": "npm"},
            context=None
        )
        # Should handle gracefully even if npm not found
        assert "test_passed" in result
