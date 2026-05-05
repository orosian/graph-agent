"""交互请求管理器"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from graphagent.events.bus import EventBus
from graphagent.events.models import ExecutionEvent
from graphagent.interaction.models import (
    AgentAdapter,
    InteractionRequest,
    InteractionResponse,
    InteractionStatus,
    InteractionType,
)

if TYPE_CHECKING:
    from graphagent.push.gateway import PushGateway

logger = logging.getLogger(__name__)


@dataclass
class PendingInteraction:
    """待处理的交互请求"""
    request: InteractionRequest
    future: asyncio.Future[InteractionResponse]
    created_at: datetime = field(default_factory=datetime.now)


class InteractionManager:
    """
    管理所有人类/Agent交互请求的分发和路由。
    
    支持将交互请求路由到：
    - 人类用户 (通过 PushGateway 推送)
    - 其他 AI Agent (如 Hermes)
    
    Features:
    - 请求分发和路由
    - 超时管理
    - 响应等待和回调
    - 交互历史记录
    """
    
    def __init__(
        self,
        event_bus: EventBus | None = None,
        push_gateway: PushGateway | None = None,
        default_handler: str = "human",
        timeout_seconds: int = 300,
    ):
        """
        初始化交互管理器。
        
        Args:
            event_bus: 事件总线
            push_gateway: 推送网关（用于推送消息给人类）
            default_handler: 默认处理者 ("human" | agent_id)
            timeout_seconds: 默认超时时间
        """
        self.event_bus = event_bus or EventBus()
        self.push_gateway = push_gateway
        self.default_handler = default_handler
        self.default_timeout = timeout_seconds
        
        # 注册的 Agent 适配器
        self._agents: dict[str, AgentAdapter] = {}
        
        # 待处理的交互请求
        self._pending: dict[str, PendingInteraction] = {}
        
        # 交互历史
        self._history: list[InteractionRequest] = []
        
        # 类型到处理者的映射
        self._type_defaults: dict[InteractionType, str] = {}
        
        # 锁
        self._lock = asyncio.Lock()
        
        # 注册事件处理器
        self._register_event_handlers()
    
    def _register_event_handlers(self) -> None:
        """注册事件处理器"""
        # 可以在这里注册一些默认的事件处理
    
    # ==================== Agent 注册 ====================
    
    def register_agent(self, agent: AgentAdapter) -> None:
        """
        注册一个可处理交互请求的 Agent。
        
        Args:
            agent: Agent 适配器实例
        """
        self._agents[agent.agent_id] = agent
        logger.info(f"Registered interaction agent: {agent.agent_id} - {agent.description}")
    
    def unregister_agent(self, agent_id: str) -> None:
        """注销 Agent"""
        self._agents.pop(agent_id, None)
        logger.info(f"Unregistered interaction agent: {agent_id}")
    
    @property
    def registered_agents(self) -> list[str]:
        """获取已注册的 Agent ID 列表"""
        return list(self._agents.keys())
    
    # ==================== 处理者配置 ====================
    
    def set_default_handler(self, handler: str) -> None:
        """设置默认处理者"""
        self.default_handler = handler
    
    def set_handler_for_type(
        self, 
        interaction_type: InteractionType, 
        handler: str
    ) -> None:
        """
        针对特定交互类型设置处理者。
        
        Args:
            interaction_type: 交互类型
            handler: 处理者 ID ("human" | agent_id)
        """
        self._type_defaults[interaction_type] = handler
    
    def get_handler_for_type(self, interaction_type: InteractionType) -> str:
        """获取特定交互类型的处理者"""
        return self._type_defaults.get(interaction_type, self.default_handler)
    
    # ==================== 核心交互方法 ====================
    
    async def request_interaction(
        self,
        execution_id: str,
        node_id: str,
        request_type: InteractionType,
        content: str,
        options: list[str] | None = None,
        timeout_seconds: int | None = None,
        target: str | None = None,
        context: dict[str, Any] | None = None,
        priority: str = "normal",
    ) -> InteractionResponse:
        """
        发起交互请求。
        
        这是核心方法，会：
        1. 创建 InteractionRequest
        2. 发布事件
        3. 路由到合适的处理者
        4. 等待响应或超时
        
        Args:
            execution_id: 执行 ID
            node_id: 节点 ID
            request_type: 交互类型
            content: 问题或请求内容
            options: 可选选项列表
            timeout_seconds: 超时时间（秒）
            target: 指定处理者，为 None 则使用类型默认或全局默认
            context: 附加上下文
            priority: 优先级 ("low" | "normal" | "high" | "urgent")
        
        Returns:
            InteractionResponse: 处理者的响应
        
        Raises:
            TimeoutError: 交互超时
            asyncio.CancelledError: 请求被取消
        """
        # 确定处理者
        handler = target or self.get_handler_for_type(request_type)
        
        # 创建请求
        request = InteractionRequest(
            request_id=str(uuid.uuid4()),
            execution_id=execution_id,
            node_id=node_id,
            type=request_type,
            content=content,
            options=options,
            timeout_seconds=timeout_seconds or self.default_timeout,
            target=handler,
            context=context or {},
            priority=priority,
        )
        
        # 创建 Future 用于异步等待响应
        future: asyncio.Future[InteractionResponse] = asyncio.Future()
        
        # 存储待处理请求
        pending = PendingInteraction(
            request=request,
            future=future,
            created_at=datetime.now(timezone.utc),
        )
        
        async with self._lock:
            self._pending[request.request_id] = pending
        
        logger.info(
            f"Interaction request created: {request.request_id} "
            f"type={request_type.value} target={handler} "
            f"execution={execution_id} node={node_id}"
        )
        
        # 发布事件
        await self._publish_event("interaction_requested", request)
        
        # 路由到处理者
        asyncio.create_task(self._route_to_handler(request))
        
        try:
            # 等待响应或超时
            response = await asyncio.wait_for(
                future,
                timeout=request.timeout_seconds
            )
            
            # 标记请求已响应
            request.status = InteractionStatus.RESPONSED
            
            # 发布响应事件
            await self._publish_event("interaction_received", request, response)
            
            logger.info(
                f"Interaction completed: {request.request_id} "
                f"approved={response.approved} by={response.handled_by}"
            )
            
            return response
            
        except asyncio.TimeoutError:
            request.status = InteractionStatus.TIMEOUT
            await self._publish_event("interaction_timeout", request)
            
            logger.warning(f"Interaction timed out: {request.request_id}")
            
            return InteractionResponse(
                request_id=request.request_id,
                approved=False,
                answer=None,
                handled_by="system",
                handled_at=datetime.now(timezone.utc),
                comment="Request timed out",
            )
        
        finally:
            # 清理待处理请求
            async with self._lock:
                self._pending.pop(request.request_id, None)
            
            # 添加到历史
            self._history.append(request)
    
    async def _route_to_handler(self, request: InteractionRequest) -> None:
        """路由请求到合适的处理者"""
        handler = request.target
        
        if handler == "human":
            await self._route_to_human(request)
        elif handler in self._agents:
            await self._route_to_agent(request, self._agents[handler])
        else:
            logger.error(f"Unknown handler: {handler}, falling back to human")
            await self._route_to_human(request)
    
    async def _route_to_human(self, request: InteractionRequest) -> None:
        """推送请求给人类用户"""
        if self.push_gateway:
            try:
                await self.push_gateway.push_interaction_request(request)
                logger.debug(f"Routed to human via push gateway: {request.request_id}")
            except Exception as e:
                logger.error(f"Failed to push to human: {e}")
        else:
            logger.warning(
                f"No push_gateway configured, human may not receive: {request.request_id}"
            )
    
    async def _route_to_agent(
        self, 
        request: InteractionRequest, 
        agent: AgentAdapter
    ) -> None:
        """路由请求到 Agent"""
        try:
            response = await agent.handle_interaction(request)
            await self._deliver_response(request.request_id, response)
        except Exception as e:
            logger.error(f"Agent {agent.agent_id} failed to handle request: {e}")
            # Agent 失败时尝试路由给人类
            await self._route_to_human(request)
    
    # ==================== 响应处理 ====================
    
    async def submit_response(self, response: InteractionResponse) -> bool:
        """
        提交交互响应。
        
        被人类或其他 Agent 调用，用于响应待处理的交互请求。
        
        Args:
            response: 交互响应
        
        Returns:
            True 如果成功投递，False 如果请求不存在或已超时
        """
        async with self._lock:
            pending = self._pending.get(response.request_id)
        
        if pending is None:
            logger.warning(f"Response for unknown request: {response.request_id}")
            return False
        
        return await self._deliver_response(response.request_id, response)
    
    async def _deliver_response(
        self, 
        request_id: str, 
        response: InteractionResponse
    ) -> bool:
        """投递响应给等待的调用者"""
        async with self._lock:
            pending = self._pending.get(request_id)
        
        if pending is None:
            return False
        
        if not pending.future.done():
            pending.future.set_result(response)
            return True
        
        return False
    
    # ==================== 查询方法 ====================
    
    def get_pending_interactions(
        self, 
        target: str | None = None,
        limit: int = 20,
    ) -> list[InteractionRequest]:
        """获取待处理的交互请求列表"""
        # 直接访问字典（不需要锁，因为Python GIL保护）
        requests = [p.request for p in self._pending.values()]
        
        if target:
            requests = [r for r in requests if r.target == target]
        
        return requests[:limit]
    
    def get_interaction_history(
        self, 
        execution_id: str | None = None,
        limit: int = 100,
    ) -> list[InteractionRequest]:
        """获取交互历史"""
        history = list(self._history)  # Copy to avoid mutation issues
        
        if execution_id:
            history = [r for r in history if r.execution_id == execution_id]
        
        return history[-limit:]
    
    async def cancel_interaction(self, request_id: str) -> bool:
        """取消一个交互请求"""
        async with self._lock:
            pending = self._pending.get(request_id)
        
        if pending is None:
            return False
        
        pending.request.status = InteractionStatus.CANCELLED
        
        if not pending.future.done():
            pending.future.set_result(InteractionResponse(
                request_id=request_id,
                approved=False,
                answer=None,
                handled_by="system",
                handled_at=datetime.now(timezone.utc),
                comment="Request cancelled",
            ))
        
        await self._publish_event("interaction_cancelled", pending.request)
        return True
    
    # ==================== 事件发布 ====================
    
    async def _publish_event(
        self, 
        event_type: str, 
        request: InteractionRequest,
        response: InteractionResponse | None = None,
    ) -> None:
        """发布交互相关事件"""
        data = {
            "request": request,
        }
        if response:
            data["response"] = response
        
        event = ExecutionEvent(
            execution_id=request.execution_id,
            event_type=event_type,
            node_id=request.node_id,
            data=data,
        )
        
        await self.event_bus.publish(event)