"""Push gateway for routing events to platform adapters."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from graphagent.events.models import ExecutionEvent

if TYPE_CHECKING:
    from graphagent.interaction.manager import InteractionManager
    from graphagent.interaction.models import InteractionRequest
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
        self.adapters: list[object] = []
        self._interaction_manager: "InteractionManager | None" = None

    def register_adapter(self, platform: str, adapter: object) -> None:
        """
        Register a platform adapter.

        Args:
            platform: Platform name (e.g., 'feishu', 'telegram').
            adapter: Adapter instance for the platform.
        """
        self._adapters[platform] = adapter
        if adapter not in self.adapters:
            self.adapters.append(adapter)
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

    async def push_interaction_request(
        self,
        request: "InteractionRequest",
    ) -> dict[str, Any]:
        """
        推送交互请求给人类用户。

        Args:
            request: 交互请求

        Returns:
            推送结果
        """
        if not self.adapters:
            logger.warning("No push adapters configured")
            return {"status": "no_adapters"}

        results = []
        for adapter in self.adapters:
            try:
                result = await adapter.push_interaction_request(request)
                results.append(result)
            except Exception as e:
                logger.error(f"Failed to push via {adapter.__class__.__name__}: {e}")
                results.append({"adapter": adapter.__class__.__name__, "error": str(e)})

        return {"results": results}


    def _build_interaction_card(self, request: "InteractionRequest") -> dict[str, Any]:
        """构建飞书交互卡片"""

        # 根据交互类型选择颜色
        type_colors = {
            "clarification_question": "blue",
            "choice_request": "blue",
            "confirm_understanding": "blue",
            "permission_request": "red",
            "confirmation_request": "yellow",
            "validation_request": "yellow",
        }

        # 标题
        type_titles = {
            "clarification_question": "💬 需要澄清",
            "choice_request": "❓ 请做选择",
            "confirm_understanding": "🤔 请确认",
            "permission_request": "🔔 需要审批",
            "confirmation_request": "⚠️ 请确认",
            "validation_request": "✓ 请验证",
        }

        color = type_colors.get(request.type.value, "grey")
        title = type_titles.get(request.type.value, "📋 交互请求")

        # 构建卡片元素
        elements = [
            {
                "tag": "div",
                "text": {
                    "tag": "lark_md",
                    "content": f"**执行 ID**: `{request.execution_id}`"
                }
            },
            {
                "tag": "div",
                "text": {
                    "tag": "lark_md",
                    "content": f"**节点**: `{request.node_id}`"
                }
            },
            {"tag": "hr"},
            {
                "tag": "div",
                "text": {
                    "tag": "lark_md",
                    "content": request.content
                }
            },
        ]

        # 添加选项
        if request.options:
            options_text = "\n".join(f"{i}. {opt}" for i, opt in enumerate(request.options, 1))
            elements.append({
                "tag": "div",
                "text": {
                    "tag": "lark_md",
                    "content": f"**选项**:\n{options_text}"
                }
            })

        elements.append({"tag": "hr"})

        # 添加按钮
        if request.options:
            # 选择类请求 - 添加选项按钮
            actions = [
                {
                    "tag": "button",
                    "text": {"tag": "plain_text", "content": opt},
                    "type": "primary" if i == 0 else "default",
                    "value": {"option": opt, "request_id": request.request_id}
                }
                for i, opt in enumerate(request.options[:4])  # 最多 4 个选项
            ]
        else:
            # 审批类请求 - 添加批准/拒绝按钮
            actions = [
                {
                    "tag": "button",
                    "text": {"tag": "plain_text", "content": "✅ 批准"},
                    "type": "primary",
                    "value": {"action": "approve", "request_id": request.request_id}
                },
                {
                    "tag": "button",
                    "text": {"tag": "plain_text", "content": "❌ 拒绝"},
                    "type": "danger",
                    "value": {"action": "reject", "request_id": request.request_id}
                },
            ]

        elements.append({"tag": "action", "actions": actions})

        # 添加请求 ID（用于响应）
        elements.append({
            "tag": "note",
            "elements": [
                {
                    "tag": "plain_text",
                    "content": f"请求 ID: {request.request_id}"
                }
            ]
        })

        return {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {"tag": "plain_text", "content": title},
                    "template": color
                },
                "elements": elements
            }
        }


    def set_interaction_manager(self, manager: "InteractionManager") -> None:
        """设置交互管理器"""
        self._interaction_manager = manager
