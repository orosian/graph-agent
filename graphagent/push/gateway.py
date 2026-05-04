"""Push gateway for routing events to platform adapters."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from graphagent.events.models import ExecutionEvent

if TYPE_CHECKING:
    from graphagent.push.adapters.feishu import FeishuAdapter

logger = logging.getLogger(__name__)


class PushGateway:
    """
    Routes execution events to platform-specific adapters.

    Acts as a facade for push notifications to various platforms
    like Feishu, Telegram, Slack, etc.
    """

    def __init__(self):
        """Initialize the push gateway."""
        self._adapters: dict[str, object] = {}

    def register_adapter(self, platform: str, adapter: object) -> None:
        """
        Register a platform adapter.

        Args:
            platform: Platform name (e.g., 'feishu', 'telegram').
            adapter: Adapter instance for the platform.
        """
        self._adapters[platform] = adapter
        logger.info(f"Registered push adapter for platform: {platform}")

    async def push(self, event: ExecutionEvent, platform: str | None = None) -> bool:
        """
        Push an event to registered adapters.

        Args:
            event: The event to push.
            platform: Optional specific platform to push to.
                     If None, pushes to all registered adapters.

        Returns:
            True if at least one push succeeded, False otherwise.
        """
        if platform:
            adapter = self._adapters.get(platform)
            if adapter:
                return await self._push_to_adapter(adapter, event)
            return False

        # Push to all adapters
        results = []
        for adapter in self._adapters.values():
            result = await self._push_to_adapter(adapter, event)
            results.append(result)

        return any(results)

    async def _push_to_adapter(self, adapter: object, event: ExecutionEvent) -> bool:
        """Push event to a specific adapter."""
        try:
            # Check if adapter has push method
            if hasattr(adapter, "push"):
                push_method = getattr(adapter, "push")
                if hasattr(push_method, "__call__"):
                    await push_method(event)
                    return True
            return False
        except Exception as e:
            logger.error(f"Failed to push event to adapter: {e}")
            return False

    def get_registered_platforms(self) -> list[str]:
        """Get list of registered platform names."""
        return list(self._adapters.keys())
