# GraphAgent 人类交互框架

> **版本**: v0.2.0
> **状态**: 待实现
> **基于**: GraphAgent 架构文档 + 用户需求扩展

---

## 1. 概述

GraphAgent 需要两种人类（或其他 Agent）介入机制：

| 机制 | 层次 | 目的 | 形式 | 可跳过 |
|------|------|------|------|--------|
| **Clarification** | Graph 规划层 | 补全缺失信息 | 对话式问答 | ❌ |
| **Approval** | Node 执行层 | 授权/确认决策 | 卡片审批 | ✅ |

**关键扩展**：Clarification 和 Approval **不一定由人类执行**，可以是：
- 其他 AI Agent（如 Hermes）
- 指定的审批代理
- 下游系统自动决策

---

## 2. 架构设计

### 2.1 整体架构

```
┌─────────────────────────────────────────────────────────────────────┐
│                          GraphExecutor                               │
│                                                                      │
│   ┌─────────────┐    ┌──────────────┐    ┌─────────────────────┐   │
│   │   Node     │───▶│   Need      │───▶│  Pause + Emit       │   │
│   │  Execute   │    │   Input     │    │  interaction_request │   │
│   └─────────────┘    └──────────────┘    └──────────┬──────────┘   │
│        ▲                                           │               │
│        │                                           ▼               │
│   ┌────┴─────────────┐                   ┌─────────────────────┐   │
│   │  Resume with     │◀──────────────────│ InteractionManager  │   │
│   │  response        │                   │                     │   │
│   └──────────────────┘                   └─────────────────────┘   │
└─────────────────────────────────────────────────────────────────────┘
                                                      │
                              ┌───────────────────────┴────────────────┐
                              ▼                                           ▼
                    ┌─────────────────┐                       ┌─────────────────┐
                    │   Human         │                       │   Agent         │
                    │   (Feishu/CLI)  │                       │   (Hermes等)    │
                    └─────────────────┘                       └─────────────────┘
```

### 2.2 交互管理器

```python
class InteractionManager:
    """
    管理所有人类/Agent交互请求的分发和路由。
    支持将交互请求路由到人类或其他授权 Agent。
    """
    
    def __init__(self, event_bus: EventBus, push_gateway: PushGateway):
        self.pending_requests: dict[str, InteractionRequest] = {}
        self.agent_registry: dict[str, AgentAdapter] = {}  # 授权的 Agent
        self.default_handler: str = "human"  # 默认: human
        self.event_bus = event_bus
        self.push_gateway = push_gateway
    
    def register_agent(self, agent_id: str, adapter: AgentAdapter) -> None:
        """注册一个可处理交互请求的 Agent"""
        self.agent_registry[agent_id] = adapter
    
    def set_default_handler(self, handler: str) -> None:
        """
        设置默认处理者: 'human' 或 已注册的 agent_id
        可以针对不同类型的请求设置不同的默认处理者
        """
        self.default_handler = handler
    
    async def request_interaction(
        self,
        execution_id: str,
        node_id: str,
        request_type: InteractionType,
        content: str,
        options: list[str] | None = None,
        timeout_seconds: int = 300,
        target: str | None = None,  # 指定处理者，为 None 则用 default_handler
    ) -> InteractionResponse:
        """
        发起交互请求。
        
        Args:
            target: 指定处理者。为 None 时使用 default_handler。
                   可选值:
                   - "human": 推送给人类
                   - "hermes": 路由到 Hermes Agent
                   - "{agent_id}": 路由到其他注册 Agent
        
        Returns:
            InteractionResponse: 处理者的响应
        """
        request = InteractionRequest(
            request_id=str(uuid.uuid4()),
            execution_id=execution_id,
            node_id=node_id,
            type=request_type,
            content=content,
            options=options,
            timeout_seconds=timeout_seconds,
            target=target or self.default_handler,
            created_at=datetime.now(timezone.utc),
        )
        
        self.pending_requests[request.request_id] = request
        
        # 发送事件
        await self.event_bus.publish(InteractionEvent(
            event_type="interaction_requested",
            request=request,
        ))
        
        # 路由到处理者
        if request.target == "human":
            await self._route_to_human(request)
        else:
            await self._route_to_agent(request)
        
        # 等待响应
        return await self._wait_for_response(request)
```

### 2.3 交互类型定义

```python
class InteractionType(str, Enum):
    """交互类型枚举"""
    
    # Clarification 相关的类型
    CLARIFICATION_QUESTION = "clarification_question"  # 一般性问题
    CHOICE_REQUEST = "choice_request"  # 让用户选择选项
    CONFIRM_UNDERSTANDING = "confirm_understanding"  # 确认理解
    
    # Approval 相关的类型
    PERMISSION_REQUEST = "permission_request"  # 权限请求
    CONFIRMATION_REQUEST = "confirmation_request"  # 确认请求
    VALIDATION_REQUEST = "validation_request"  # 验证请求


@dataclass
class InteractionRequest:
    """交互请求"""
    request_id: str
    execution_id: str
    node_id: str
    type: InteractionType
    content: str  # 问题或请求描述
    options: list[str] | None  # 可选选项列表
    timeout_seconds: int
    target: str  # "human" | agent_id
    created_at: datetime
    
    # 扩展字段
    context: dict[str, Any] = field(default_factory=dict)  # 附加上下文
    priority: str = "normal"  # "low" | "normal" | "high" | "urgent"


@dataclass
class InteractionResponse:
    """交互响应"""
    request_id: str
    approved: bool  # 是否批准
    answer: str | None  # 回答内容
    chosen_options: list[str] | None  # 选择的选项
    handled_by: str  # 由谁处理 ("human", "hermes", ...)
    handled_at: datetime
    comment: str | None = None  # 额外说明


@dataclass
class AgentAdapter(ABC):
    """Agent 适配器接口"""
    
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
```

### 2.4 ExecutionStatus 扩展

```python
class ExecutionStatus(str, Enum):
    """执行状态枚举"""
    
    PENDING = "pending"
    RUNNING = "running"
    
    # 交互状态
    WAITING_CLARIFICATION = "waiting_clarification"  # 等待澄清
    WAITING_APPROVAL = "waiting_approval"  # 等待审批
    WAITING_RESPONSE = "waiting_response"  # 等待通用响应
    
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    TERMINATED = "terminated"
```

### 2.5 ExecutionContext 扩展

```python
@dataclass
class ExecutionContext:
    # ... 现有字段 ...
    
    # 交互相关
    current_interaction: InteractionRequest | None = None  # 当前交互请求
    interaction_history: list[InteractionRecord] = field(default_factory=list)


@dataclass
class InteractionRecord:
    """交互记录"""
    request_id: str
    request_type: InteractionType
    node_id: str
    content: str
    response: InteractionResponse
    latency_ms: int
```

---

## 3. 两种交互机制详解

### 3.1 Clarification（需求澄清）

**位置**: Graph 生成前（Lead Agent / GraphGenerator 层）

**特点**:
- **不可跳过**: 没有足够信息无法生成正确的 Graph
- **多轮对话**: 可能需要多轮问答
- **修改 Graph**: 澄清结果会影响生成的 Graph 结构

**流程**:
```
用户输入
    │
    ▼
Lead Agent 分析意图
    │
    ├─── 信息足够 ───▶ GraphGenerator 生成 Graph
    │                      │
    │◀── Graph ────────────┘
    │
    └─── 信息不足 ───▶ InteractionManager.request_interaction(
                        type=CLARIFICATION_QUESTION,
                        target="human"  # 或 "hermes"
                      )
                        │
                        ▼
                   推送问题给处理者
                        │
                        ▼
                   等待响应 (多轮可循环)
                        │
                        ▼
                   GraphGenerator 使用澄清结果生成 Graph
```

**Clarification 类型**:

| 类型 | 使用场景 | 示例 |
|------|---------|------|
| `CLARIFICATION_QUESTION` | 一般性问题 | "登录功能需要支持哪些方式？" |
| `CHOICE_REQUEST` | 多选项 | "请选择: A)用户名密码 B)手机验证码" |
| `CONFIRM_UNDERSTANDING` | 确认理解 | "你是说要做一个电商商品展示页面对吗？" |

### 3.2 Approval（审批）

**位置**: Node 执行过程中（Executor 层）

**特点**:
- **可跳过**: 可以配置为自动批准或拒绝
- **单次**: 每个审批请求独立
- **不修改 Graph**: 只决定是否执行当前节点

**流程**:
```
Graph 执行中
    │
    ▼
Node 开始执行
    │
    ├─── 不需要审批 ───▶ 正常执行
    │
    └─── 需要审批 ───▶ InteractionManager.request_interaction(
                        type=PERMISSION_REQUEST,
                        target="human"  # 或 "hermes"
                      )
                        │
                        ▼
                   推送审批卡片给处理者
                        │
                        ▼
                   等待响应
                        │
                        ├─── 批准 ───▶ 继续执行节点
                        ├─── 拒绝 ───▶ 标记节点失败，继续/终止
                        └─── 跳过 ───▶ 跳过此节点
```

**Approval 类型**:

| 类型 | 使用场景 | 示例 |
|------|---------|------|
| `PERMISSION_REQUEST` | 权限请求 | "Claude Code 需要创建文件 /path/to/file.py" |
| `CONFIRMATION_REQUEST` | 确认请求 | "将覆盖现有文件，确认？" |
| `VALIDATION_REQUEST` | 验证请求 | "生成的代码如下，请确认是否正确" |

---

## 4. Agent 授权机制

### 4.1 Hermes Agent 作为审批者示例

```python
class HermesAgentAdapter(AgentAdapter):
    """
    Hermes Agent 适配器。
    允许 Hermes 作为 GraphAgent 的交互处理者。
    """
    
    def __init__(
        self,
        hermes_api_url: str = "http://localhost:8080",
        default_prompt: str | None = None,
    ):
        self._hermes_api_url = hermes_api_url
        self._default_prompt = default_prompt or (
            "你是一个审批助手。用户请求执行以下操作，请判断是否批准。"
            "考虑因素：安全性、必要性、风险。如果批准回复'批准+原因'，"
            "如果拒绝回复'拒绝+原因'。"
        )
    
    @property
    def agent_id(self) -> str:
        return "hermes"
    
    @property
    def description(self) -> str:
        return "Hermes AI Agent - 通用的 AI 审批助手"
    
    async def handle_interaction(
        self, 
        request: InteractionRequest
    ) -> InteractionResponse:
        """调用 Hermes API 处理交互请求"""
        
        # 构建发送给 Hermes 的 prompt
        prompt = self._build_prompt(request)
        
        # 调用 Hermes
        response = await self._call_hermes(prompt)
        
        # 解析响应
        return self._parse_response(request, response)
    
    def _build_prompt(self, request: InteractionRequest) -> str:
        """构建发送给 Hermes 的 prompt"""
        type_descriptions = {
            InteractionType.CLARIFICATION_QUESTION: "用户需要澄清一个问题",
            InteractionType.CHOICE_REQUEST: "用户需要做出选择",
            InteractionType.CONFIRM_UNDERSTANDING: "需要用户确认理解",
            InteractionType.PERMISSION_REQUEST: "需要授权执行操作",
            InteractionType.CONFIRMATION_REQUEST: "需要用户确认",
            InteractionType.VALIDATION_REQUEST: "需要用户验证",
        }
        
        prompt = f"""## 交互类型
{type_descriptions.get(request.type, '一般交互请求')}

## 请求内容
{request.content}

## 上下文
"""
        if request.options:
            prompt += f"## 可选选项\n" + "\n".join(f"- {opt}" for opt in request.options) + "\n"
        
        if request.context:
            prompt += f"\n## 附加信息\n{json.dumps(request.context, ensure_ascii=False)}\n"
        
        prompt += f"\n## 你的任务\n请{'回答问题' if 'clarification' in request.type else '做出决定'}。"
        
        return prompt
    
    async def _call_hermes(self, prompt: str) -> str:
        """调用 Hermes API"""
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self._hermes_api_url}/api/chat",
                json={"prompt": prompt},
                timeout=30.0,
            )
            response.raise_for_status()
            return response.json()["response"]
    
    def _parse_response(
        self, 
        request: InteractionRequest, 
        response: str
    ) -> InteractionResponse:
        """解析 Hermes 的响应"""
        response_lower = response.lower().strip()
        
        # 简单判断批准/拒绝
        if any(keyword in response_lower for keyword in ["批准", "确认", "同意", "approved", "yes", "confirm"]):
            approved = True
        elif any(keyword in response_lower for keyword in ["拒绝", "否决", "不同意", "rejected", "no", "deny"]):
            approved = False
        else:
            # 不明确时要求人工确认
            approved = False
            response += "\n\n[系统提示: Hermes 响应不明确，请人工确认]"
        
        return InteractionResponse(
            request_id=request.request_id,
            approved=approved,
            answer=response,
            handled_by=self.agent_id,
            handled_at=datetime.now(timezone.utc),
        )
```

### 4.2 注册 Agent

```python
# 在应用初始化时
interaction_manager = InteractionManager(event_bus, push_gateway)

# 注册 Hermes 作为默认审批者
hermes_adapter = HermesAgentAdapter(
    hermes_api_url="http://localhost:8080"
)
interaction_manager.register_agent("hermes", hermmes_adapter)

# 设置针对不同类型的默认处理者
interaction_manager.set_default_handler("human")  # 人类是默认
# interaction_manager.set_default_handler("hermes")  # 或 Hermes 是默认

# 针对特定类型设置处理者
# 例如: 权限请求默认发给 Hermes
# interaction_manager.set_handler_for_type(
#     InteractionType.PERMISSION_REQUEST, 
#     "hermes"
# )
```

---

## 5. API 扩展

### 5.1 交互请求响应接口

```python
@router.post("/interactions/{request_id}/respond")
async def respond_to_interaction(
    request_id: str,
    response: InteractionResponse,
) -> dict[str, Any]:
    """
    响应一个交互请求。
    人类或其他 Agent 调用此接口提交响应。
    """
    interaction_manager = get_interaction_manager()
    
    try:
        result = await interaction_manager.submit_response(request_id, response)
        return {"status": "ok", "result": result}
    except KeyError:
        raise HTTPException(status_code=404, detail="Interaction request not found")
    except TimeoutError:
        raise HTTPException(status_code=408, detail="Interaction request timed out")


@router.get("/interactions/{execution_id}")
async def list_interactions(execution_id: str) -> list[InteractionRecord]:
    """获取某个执行的交互历史"""
    context = await executor.get_status(execution_id)
    if context is None:
        raise HTTPException(status_code=404, detail="Execution not found")
    return context.interaction_history
```

### 5.2 查询待处理交互

```python
@router.get("/interactions/pending")
async def list_pending_interactions(
    target: str | None = None,  # filter by target handler
    limit: int = 20,
) -> list[InteractionRequest]:
    """列出待处理的交互请求"""
    interaction_manager = get_interaction_manager()
    return interaction_manager.list_pending(target=target, limit=limit)
```

---

## 6. Push Gateway 集成

### 6.1 交互事件推送

```python
# 交互请求事件
class InteractionEvent(ExecutionEvent):
    """交互相关事件"""
    event_types = [
        "clarification_requested",      # 澄清请求
        "clarification_received",        # 澄清响应
        "approval_requested",            # 审批请求
        "approval_received",             # 审批响应
        "interaction_timeout",           # 交互超时
    ]
```

### 6.2 飞书卡片示例

**审批请求卡片**:
```json
{
  "msg_type": "interactive",
  "card": {
    "header": {
      "title": {"tag": "plain_text", "content": "🔔 需要您的审批"},
      "template": "red"
    },
    "elements": [
      {"tag": "div", "text": {"tag": "lark_md", "content": "**执行**: {graph_name}"}},
      {"tag": "div", "text": {"tag": "lark_md", "content": "**节点**: {node_id}"}},
      {"tag": "hr"},
      {"tag": "div", "text": {"tag": "lark_md", "content": "{request_content}"}},
      {"tag": "hr"},
      {
        "tag": "action",
        "actions": [
          {"tag": "button", "text": {"tag": "plain_text", "content": "✅ 批准"}, "type": "primary"},
          {"tag": "button", "text": {"tag": "plain_text", "content": "❌ 拒绝"}, "type": "danger"},
        ]
      }
    ]
  }
}
```

---

## 7. 实现任务清单

| 优先级 | 任务 | 说明 |
|--------|------|------|
| P0 | 扩展 ExecutionStatus | 添加 WAITING_* 状态 |
| P0 | 扩展 ExecutionContext | 添加交互相关字段 |
| P0 | 定义 InteractionRequest/Response | 交互数据结构 |
| P0 | 实现 InteractionManager | 核心管理器 |
| P1 | 实现 AgentAdapter 协议 | 定义接口 |
| P1 | 实现 HermesAgentAdapter | Hermes 集成 |
| P1 | 修改 GraphExecutor | 添加交互暂停点 |
| P1 | 修改 LeadAgent | 添加 Clarification 流程 |
| P2 | API 扩展 | 交互响应接口 |
| P2 | Push Gateway 集成 | 飞书卡片推送 |
| P3 | 完善测试 | 单元测试 + 集成测试 |

---

## 8. 配置选项

```yaml
# graphagent.yaml
interaction:
  # 默认处理者
  default_handler: "human"  # "human" | "hermes" | "{agent_id}"
  
  # 超时设置
  timeout:
    clarification: 600      # 澄清超时 10 分钟
    approval: 300           # 审批超时 5 分钟
    default: 300
  
  # 针对类型的默认处理者
  type_defaults:
    clarification_question: "human"
    choice_request: "human"
    confirmation_request: "hermes"
    permission_request: "hermes"
    validation_request: "human"
  
  # 自动处理选项
  auto_approve:
    enabled: false
    safe_paths:  # 安全的文件路径
      - "/tmp/graphagent/"
      - "/workspace/generated/"
    deny_paths:  # 拒绝的文件路径
      - "/etc/"
      - "/root/"
      - "/system/"

hermes:
  api_url: "http://localhost:8080"
  default_prompt: |
    你是一个审批助手。请根据以下信息判断是否批准。
    考虑：安全性、必要性、风险程度。
```

---

## 9. 注意事项

1. **超时处理**: 交互超时应有明确策略（默认拒绝/批准/暂停）
2. **幂等性**: 相同请求不应重复发送
3. **上下文传递**: Clarification 结果需要传递到 GraphGenerator
4. **审计日志**: 所有交互应有完整记录
5. **安全考虑**: Agent 审批应有置信度阈值，低置信度时转人工
