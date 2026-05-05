"""交互框架数据模型"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class InteractionType(str, Enum):
    """交互类型枚举"""

    # Clarification 相关
    CLARIFICATION_QUESTION = "clarification_question"
    CHOICE_REQUEST = "choice_request"
    CONFIRM_UNDERSTANDING = "confirm_understanding"

    # Approval 相关
    PERMISSION_REQUEST = "permission_request"
    CONFIRMATION_REQUEST = "confirmation_request"
    VALIDATION_REQUEST = "validation_request"


class InteractionStatus(str, Enum):
    """交互请求状态"""
    PENDING = "pending"
    RESPONSED = "responded"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"


@dataclass
class InteractionRequest:
    """交互请求"""
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    execution_id: str = ""
    node_id: str = ""
    type: InteractionType = InteractionType.CLARIFICATION_QUESTION
    content: str = ""
    options: list[str] | None = None
    timeout_seconds: int = 300
    target: str = "human"  # "human" | agent_id
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # 扩展字段
    context: dict[str, Any] = field(default_factory=dict)
    priority: str = "normal"  # "low" | "normal" | "high" | "urgent"
    status: InteractionStatus = InteractionStatus.PENDING


@dataclass
class InteractionResponse:
    """交互响应"""
    request_id: str
    approved: bool
    answer: str | None = None
    chosen_options: list[str] | None = None
    handled_by: str = "human"
    handled_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    comment: str | None = None


class AgentAdapter(ABC):
    """
    Agent 适配器抽象基类。
    
    用于将外部 Agent（如 Hermes）接入交互框架。
    """
    
    @property
    @abstractmethod
    def agent_id(self) -> str:
        """Agent 唯一标识"""
        pass
    
    @property
    @abstractmethod
    def description(self) -> str:
        """Agent 描述"""
        pass
    
    @abstractmethod
    async def handle_interaction(
        self, 
        request: InteractionRequest
    ) -> InteractionResponse:
        """
        处理交互请求。
        
        Agent 可以：
        - 直接回答/批准
        - 调用 LLM 分析后回答
        - 转发给人类
        - 返回需要更多信息
        """
        pass
