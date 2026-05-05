"""交互框架单元测试"""

import asyncio
import pytest
from datetime import datetime, timezone

from graphagent.interaction.models import (
    InteractionRequest,
    InteractionResponse,
    InteractionType,
    InteractionStatus,
    AgentAdapter,
)
from graphagent.interaction.manager import InteractionManager
from graphagent.events.bus import EventBus


class TestInteractionModels:
    """测试交互数据模型"""
    
    def test_interaction_request_creation(self):
        """测试创建交互请求"""
        request = InteractionRequest(
            execution_id="exec-123",
            node_id="node-456",
            type=InteractionType.CLARIFICATION_QUESTION,
            content="请确认您的需求",
            options=["A", "B", "C"],
            timeout_seconds=300,
            target="human",
        )
        
        assert request.execution_id == "exec-123"
        assert request.node_id == "node-456"
        assert request.type == InteractionType.CLARIFICATION_QUESTION
        assert request.content == "请确认您的需求"
        assert request.options == ["A", "B", "C"]
        assert request.timeout_seconds == 300
        assert request.target == "human"
        assert request.status == InteractionStatus.PENDING
        assert request.request_id is not None
    
    def test_interaction_response_creation(self):
        """测试创建交互响应"""
        response = InteractionResponse(
            request_id="req-789",
            approved=True,
            answer="选择了 A 选项",
            chosen_options=["A"],
            handled_by="hermes",
        )
        
        assert response.request_id == "req-789"
        assert response.approved is True
        assert response.answer == "选择了 A 选项"
        assert response.chosen_options == ["A"]
        assert response.handled_by == "hermes"
    
    def test_interaction_type_enum(self):
        """测试交互类型枚举"""
        assert InteractionType.CLARIFICATION_QUESTION.value == "clarification_question"
        assert InteractionType.PERMISSION_REQUEST.value == "permission_request"
        assert InteractionType.CONFIRMATION_REQUEST.value == "confirmation_request"


class MockAgent(AgentAdapter):
    """用于测试的 Mock Agent"""
    
    def __init__(self, should_approve: bool = True):
        self._agent_id = "mock-agent"
        self._should_approve = should_approve
    
    @property
    def agent_id(self) -> str:
        return self._agent_id
    
    @property
    def description(self) -> str:
        return "Mock Agent for testing"
    
    async def handle_interaction(self, request: InteractionRequest) -> InteractionResponse:
        return InteractionResponse(
            request_id=request.request_id,
            approved=self._should_approve,
            answer="Mock response",
            handled_by=self.agent_id,
        )


class TestInteractionManager:
    """测试交互管理器"""
    
    @pytest.fixture
    def event_bus(self):
        return EventBus()
    
    @pytest.fixture
    def manager(self, event_bus):
        return InteractionManager(event_bus=event_bus)
    
    def test_manager_initialization(self, manager):
        """测试管理器初始化"""
        assert manager.default_handler == "human"
        assert manager.default_timeout == 300
        assert manager.registered_agents == []
    
    def test_register_agent(self, manager):
        """测试注册 Agent"""
        agent = MockAgent()
        manager.register_agent(agent)
        
        assert "mock-agent" in manager.registered_agents
    
    def test_unregister_agent(self, manager):
        """测试注销 Agent"""
        agent = MockAgent()
        manager.register_agent(agent)
        manager.unregister_agent("mock-agent")
        
        assert "mock-agent" not in manager.registered_agents
    
    def test_set_default_handler(self, manager):
        """测试设置默认处理者"""
        manager.set_default_handler("hermes")
        assert manager.default_handler == "hermes"
    
    def test_set_handler_for_type(self, manager):
        """测试针对类型的处理者设置"""
        manager.set_handler_for_type(
            InteractionType.PERMISSION_REQUEST,
            "hermes"
        )
        
        handler = manager.get_handler_for_type(InteractionType.PERMISSION_REQUEST)
        assert handler == "hermes"
    
    def test_get_pending_interactions_empty(self, manager):
        """测试获取待处理交互（空）"""
        pending = manager.get_pending_interactions()
        assert pending == []
    
    def test_get_interaction_history_empty(self, manager):
        """测试获取交互历史（空）"""
        history = manager.get_interaction_history()
        assert history == []
    
    @pytest.mark.asyncio
    async def test_request_interaction_to_agent(self, manager):
        """测试向 Agent 发起交互请求"""
        agent = MockAgent(should_approve=True)
        manager.register_agent(agent)
        
        response = await manager.request_interaction(
            execution_id="exec-test",
            node_id="node-test",
            request_type=InteractionType.PERMISSION_REQUEST,
            content="是否批准执行？",
            target="mock-agent",
            timeout_seconds=5,
        )
        
        assert response.approved is True
        assert response.handled_by == "mock-agent"
    
    @pytest.mark.asyncio
    async def test_request_interaction_to_human(self, manager):
        """测试向人类发起交互请求（无 PushGateway）"""
        # 这个测试会因为没有 PushGateway 而超时
        # 但可以验证超时处理
        response = await manager.request_interaction(
            execution_id="exec-test",
            node_id="node-test",
            request_type=InteractionType.CLARIFICATION_QUESTION,
            content="请回答问题",
            target="human",
            timeout_seconds=1,  # 短超时
        )
        
        # 超时会返回未批准
        assert response.approved is False
        assert response.handled_by == "system"
    
    @pytest.mark.asyncio
    async def test_submit_response(self, manager):
        """测试提交响应"""
        # 创建一个请求
        request = InteractionRequest(
            execution_id="exec-test",
            node_id="node-test",
            type=InteractionType.CONFIRMATION_REQUEST,
            content="确认执行？",
            timeout_seconds=10,
        )
        
        # 直接通过 submit_response 提交
        response = InteractionResponse(
            request_id="nonexistent",  # 不存在的请求
            approved=True,
            handled_by="test",
        )
        
        result = await manager.submit_response(response)
        assert result is False  # 应该失败，因为请求不存在


class TestHermesAgentAdapter:
    """测试 Hermes Agent 适配器"""
    
    @pytest.mark.asyncio
    async def test_adapter_initialization(self):
        """测试适配器初始化"""
        from graphagent.interaction.adapters.hermes import HermesAgentAdapter
        
        adapter = HermesAgentAdapter(
            api_url="http://localhost:8080",
            timeout=10.0,
        )
        
        assert adapter.agent_id == "hermes"
        assert adapter.description == "Hermes AI Agent - 通用的 AI 审批助手"
        assert adapter._timeout == 10.0
    
    @pytest.mark.asyncio
    async def test_handle_interaction_no_api(self):
        """测试无 API 时处理交互"""
        from graphagent.interaction.adapters.hermes import HermesAgentAdapter
        
        adapter = HermesAgentAdapter(
            api_url="http://localhost:9999",  # 不存在的 API
            timeout=1.0,
        )
        
        request = InteractionRequest(
            execution_id="exec-test",
            node_id="node-test",
            type=InteractionType.PERMISSION_REQUEST,
            content="测试请求",
        )
        
        # 应该捕获异常并返回失败响应
        response = await adapter.handle_interaction(request)
        assert response.approved is False
        assert response.handled_by == "hermes"
        assert "failed" in response.comment.lower() or "error" in response.comment.lower()
