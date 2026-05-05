"""Tests for VerificationAdapter."""

import pytest
import os
from pathlib import Path
from graphagent.executor.adapters.verification import VerificationAdapter
from graphagent.core.exceptions import AdapterError


class TestVerificationAdapter:
    """Test suite for VerificationAdapter."""

    def test_adapter_initialization(self):
        """Test adapter can be initialized."""
        adapter = VerificationAdapter()
        assert adapter is not None

    def test_adapter_with_custom_criteria(self):
        """Test adapter with custom criteria."""
        adapter = VerificationAdapter(strict_mode=True)
        assert adapter.strict_mode is True

    @pytest.mark.asyncio
    async def test_validate_returns_true_for_verification(self):
        """Test validate returns True only for verification type."""
        adapter = VerificationAdapter()
        assert await adapter.validate("verification") is True
        assert await adapter.validate("other") is False

    @pytest.mark.asyncio
    async def test_execute_verifies_criteria(self):
        """Test executing verification with criteria."""
        adapter = VerificationAdapter()
        result = await adapter.execute(
            node_id="acceptance",
            executor_type="verification",
            inputs={
                "criteria": ["文件存在: tests/test_models.py"],
                "workspace": "/root/projects/graphagent"
            },
            context=None
        )
        assert result["status"] == "completed"
        assert "verification_result" in result
        assert "test_passed" in result

    @pytest.mark.asyncio
    async def test_verification_checks_files(self):
        """Test verification checks file existence."""
        adapter = VerificationAdapter()
        result = await adapter.execute(
            node_id="acceptance",
            executor_type="verification",
            inputs={
                "criteria": [
                    "文件存在: graphagent/__init__.py",
                    "文件存在: tests/test_models.py",
                ],
                "workspace": "/root/projects/graphagent"
            },
            context=None
        )
        # Files exist, should pass
        assert result["test_passed"] is True
        assert len(result["verification_result"]["passed"]) == 2

    @pytest.mark.asyncio
    async def test_verification_failure_for_missing_files(self):
        """Test verification fails for missing files."""
        adapter = VerificationAdapter()
        result = await adapter.execute(
            node_id="acceptance",
            executor_type="verification",
            inputs={
                "criteria": ["文件存在: nonexistent_file_xyz123.py"],
                "workspace": "/root/projects/graphagent"
            },
            context=None
        )
        assert result["test_passed"] is False
        # failed_criteria is inside verification_result
        assert "verification_result" in result
        assert len(result["verification_result"]["failed"]) == 1

    @pytest.mark.asyncio
    async def test_execute_missing_criteria(self):
        """Test execute raises error when criteria is missing."""
        adapter = VerificationAdapter()
        with pytest.raises(AdapterError) as exc_info:
            await adapter.execute(
                node_id="acceptance",
                executor_type="verification",
                inputs={},
                context=None
            )
        assert "requires criteria" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_verification_checks_code_quality(self):
        """Test verification checks code quality."""
        adapter = VerificationAdapter()
        result = await adapter.execute(
            node_id="acceptance",
            executor_type="verification",
            inputs={
                "criteria": [
                    "代码质量: graphagent/core/models.py 存在非空",
                ],
                "workspace": "/root/projects/graphagent"
            },
            context=None
        )
        assert "verification_result" in result
        assert "test_passed" in result

    @pytest.mark.asyncio
    async def test_verification_with_multiple_criteria_mixed(self):
        """Test verification with mix of passing and failing criteria."""
        adapter = VerificationAdapter()
        result = await adapter.execute(
            node_id="acceptance",
            executor_type="verification",
            inputs={
                "criteria": [
                    "文件存在: tests/test_models.py",  # exists
                    "文件存在: nonexistent_xyz123.py",  # doesn't exist
                ],
                "workspace": "/root/projects/graphagent"
            },
            context=None
        )
        # Should have mixed results
        assert "verification_result" in result
        # In non-strict mode, partial pass is acceptable
        assert "test_passed" in result
