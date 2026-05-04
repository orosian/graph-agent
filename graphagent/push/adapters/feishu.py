"""Feishu webhook adapter for push notifications."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from graphagent.events.models import ExecutionEvent

logger = logging.getLogger(__name__)


class FeishuAdapter:
    """
    Adapter for Feishu webhook notifications.

    Sends formatted messages to a Feishu webhook URL.
    """

    def __init__(self, webhook_url: str | None = None):
        """
        Initialize the Feishu adapter.

        Args:
            webhook_url: Feishu webhook URL. If not provided, must be set later.
        """
        self.webhook_url = webhook_url
        self._client: httpx.AsyncClient | None = None

    def set_webhook_url(self, webhook_url: str) -> None:
        """Set the webhook URL after initialization."""
        self.webhook_url = webhook_url

    async def push(self, event: ExecutionEvent) -> bool:
        """
        Push an event to Feishu via webhook.

        Args:
            event: The execution event to push.

        Returns:
            True if successful, False otherwise.
        """
        if not self.webhook_url:
            logger.warning("Feishu webhook URL not configured")
            return False

        message = self._format_message(event)

        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    self.webhook_url,
                    json=message,
                    timeout=10.0,
                )
                response.raise_for_status()
                logger.info(f"Feishu push successful for event {event.event_id}")
                return True
        except httpx.HTTPError as e:
            logger.error(f"Feishu HTTP error: {e}")
            return False
        except Exception as e:
            logger.error(f"Feishu push failed: {e}")
            return False

    def _format_message(self, event: ExecutionEvent) -> dict[str, Any]:
        """Format an execution event as a Feishu message."""
        # Feishu webhook message format
        emoji_map = {
            "execution_started": "🟢",
            "execution_paused": "⏸️",
            "execution_resumed": "▶️",
            "execution_terminated": "⏹️",
            "graph_completed": "✅",
            "graph_failed": "❌",
            "node_started": "🔵",
            "node_completed": "✅",
            "node_failed": "❌",
            "edge_routed": "➡️",
        }

        emoji = emoji_map.get(event.event_type, "📋")

        # Build content based on event type
        content_lines = [
            f"**Event:** {emoji} {event.event_type}",
            f"**Execution ID:** `{event.execution_id}`",
        ]

        if event.node_id:
            content_lines.append(f"**Node:** `{event.node_id}`")

        if event.error:
            content_lines.append(f"**Error:** {event.error}")

        if event.data:
            content_lines.append(f"**Data:** ```json\n{self._format_data(event.data)}\n```")

        content = "\n".join(content_lines)

        return {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {
                        "tag": "plain_text",
                        "content": f"GraphAgent: {event.event_type.replace('_', ' ').title()}",
                    },
                    "template": "blue" if "completed" in event.event_type else "red" if "failed" in event.event_type else "grey",
                },
                "elements": [
                    {
                        "tag": "markdown",
                        "content": content,
                    }
                ],
            },
        }

    def _format_data(self, data: dict[str, Any]) -> str:
        """Format data dict for display."""
        import json
        return json.dumps(data, indent=2)[:1000]  # Limit size
