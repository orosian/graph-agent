# Graph-Based Agent Orchestration — Architecture Design

> **项目代号**：GraphAgent
> **基于**：langgraph-workflow-builder + DeerFlow
> **版本**：v0.1.0

---

## 1. 整体架构

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           User Layer                                    │
│    飞书 / CLI / API / Web UI                                           │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────────┐
│                         Gateway Layer                                   │
│    认证 / 路由 / 限流 / 会话管理                                         │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────────┐
│                      Lead Agent (元认知层)                              │
│                                                                         │
│    ┌─────────────────────────────────────────────────────────────┐     │
│    │  Intent Analysis                                           │     │
│    │  用户意图识别 → 判断是否已有 Graph → 决定加载/生成/执行        │     │
│    └─────────────────────────────────────────────────────────────┘     │
│                              ↓ ↑                                        │
│    ┌─────────────────────────────────────────────────────────────┐     │
│    │  Graph Generator                                          │     │
│    │  将任务分解为节点和边 → 生成 YAML → 验证 → 保存              │     │
│    └─────────────────────────────────────────────────────────────┘     │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────────┐
│                      Graph Registry (存储层)                            │
│                                                                         │
│    ┌──────────────┐  ┌──────────────┐  ┌──────────────┐              │
│    │ Graph 仓库    │  │ 版本管理      │  │ 向量索引      │              │
│    │ (YAML 文件)   │  │ (Git)         │  │ (可选)        │              │
│    └──────────────┘  └──────────────┘  └──────────────┘              │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────────┐
│                   langgraph-workflow-builder (编排层)                   │
│                                                                         │
│    ┌──────────────┐  ┌──────────────┐  ┌──────────────┐              │
│    │ Loader       │→ │ Compiler     │→ │ StateGraph   │              │
│    │ YAML → Config │  │ Config → DAG │  │ 编译后 DAG    │              │
│    └──────────────┘  └──────────────┘  └──────────────┘              │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────────┐
│                      Executor (执行层)                                   │
│                                                                         │
│    ┌──────────────┐  ┌──────────────┐  ┌──────────────┐              │
│    │ TaskQueue    │  │ NodeRunner   │  │ StateManager │              │
│    │ 执行队列      │  │ 节点执行器    │  │ 状态管理      │              │
│    └──────────────┘  └──────────────┘  └──────────────┘              │
│                                                                         │
│    ┌─────────────────────────────────────────────────────────────┐     │
│    │                   Executor Adapter (可插拔)                  │     │
│    │  ┌───────────┐ ┌───────────┐ ┌───────────┐ ┌────────────┐ │     │
│    │  │ Claude    │ │ DeerFlow   │ │ Direct    │ │ Custom     │ │     │
│    │  │ Code      │ │ Subagent   │ │ Execute   │ │ Executor   │ │     │
│    │  └───────────┘ └───────────┘ └───────────┘ └────────────┘ │     │
│    └─────────────────────────────────────────────────────────────┘     │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────────────┐
│                     Observer (可观测性层)                                │
│                                                                         │
│    ┌──────────────┐  ┌──────────────┐  ┌──────────────┐              │
│    │ EventBus     │  │ Metrics      │  │ PushGateway  │              │
│    │ 事件总线      │  │ 指标采集      │  │ 主动推送      │              │
│    └──────────────┘  └──────────────┘  └──────────────┘              │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 2. 核心组件

### 2.1 Gateway

**职责**：统一入口，认证、路由、限流、会话关联

```
用户请求 → Gateway
              ↓
         认证鉴权
              ↓
         路由分发
              ↓
    ┌─────────┴─────────┐
    ↓                   ↓
Chat 模式          API 模式
（同步响应）        （异步任务）
```

### 2.2 Lead Agent

**职责**：元认知，处理用户输入，决定执行路径

**Prompt 模板**：

```
你是一个任务规划专家。用户输入一个任务，你需要判断：

1. 是否有现成的 Graph 可以处理这个任务？
   - 检查 Graph Registry 中的 Graph 描述
   - 如果有，询问用户是否直接使用

2. 如果没有，如何将任务分解为 Graph？
   - 分析任务类型（开发/研究/报告/其他）
   - 选择合适的节点类型
   - 生成 Graph YAML

3. Graph 结构确定后，执行它。

当前 Graph Registry 中的 Graph：
{registry_summary}

用户任务：{user_input}

你的决策：
```

**输出格式**：

```json
{
  "decision": "use_existing | generate_new | execute_direct",
  "matched_graph": "code_dev.yaml",
  "confidence": 0.85,
  "generated_yaml": null,
  "parameters": {"task_type": "login"}
}
```

### 2.3 Graph Registry

**职责**：Graph 的持久化和检索

```
GraphRegistry
├── file_store: 本地文件系统
│   └── graphs/
│       ├── code_dev.yaml
│       ├── research.yaml
│       └── custom/
│           └── xxx.yaml
├── index: 索引
│   ├── name_index: Map<name, graph_id>
│   └── type_index: Map<type, List<graph_id>>
└── vector_index: (可选) 向量检索
```

**接口**：

```python
class GraphRegistry:
    def save(self, graph: Graph, metadata: GraphMeta) -> str:
        """保存 Graph，返回 graph_id"""
        
    def load(self, graph_id: str) -> Graph:
        """加载 Graph"""
        
    def find(self, query: str, type_hint: str = None) -> List[Graph]:
        """查找匹配的 Graph"""
        
    def list(self, type_filter: str = None) -> List[GraphMeta]:
        """列出所有 Graph"""
        
    def delete(self, graph_id: str) -> bool:
        """删除 Graph"""
```

### 2.4 Graph Generator

**职责**：将自然语言任务转换为 Graph YAML

**Prompt 模板**：

```
你是一个 Graph 生成专家。将以下任务生成为 Graph YAML：

任务：{task}

要求：
1. 节点要原子化，每个节点做一件事
2. 节点之间通过状态传递数据
3. 使用条件边处理分支和循环
4. 包含 description 字段描述 Graph 用途

输出格式（YAML）：
```yaml
name: {auto_generated}
description: {description}
entry: {entry_node}
nodes:
  - id: ...
    type: atomic|dynamic|subgraph
    ...
edges:
  - from: ...
    to: ...
    condition: (可选)
```

生成的 YAML：
```

**验证规则**：

```python
VALIDATION_RULES = [
    "entry_node_must_exist",      # 入口节点必须存在
    "node_id_unique",            # 节点 ID 必须唯一
    "edge_reference_valid",      # 边的引用节点必须存在
    "no_dead_nodes",             # 不能有死节点（除 END 外）
    "condition_key_in_state",    # 条件边的 key 必须在 state 中
]
```

### 2.5 langgraph-workflow-builder 集成

**职责**：YAML → StateGraph 编译

**与 langgraph-workflow-builder 的接口**：

```python
# 加载和编译
from langgraph_workflow_builder import load_workflow, compile_workflow

workflow = load_workflow("path/to/graph.yaml")  # YAML → WorkflowConfig
compiled_graph = compile_workflow(workflow)    # WorkflowConfig → CompiledStateGraph
```

**编译结果**：

```
WorkflowConfig (YAML 语义)
        ↓
CompiledStateGraph (LangGraph 语义)
        ↓
graph.invoke(initial_state) → async generator of dict
```

### 2.6 Executor

**职责**：图的异步执行

#### 2.6.1 核心设计

```python
class GraphExecutor:
    def __init__(self, adapter: ExecutorAdapter):
        self.adapter = adapter
        self.task_queue: asyncio.Queue = None
        self.running_tasks: Dict[str, ExecutionContext] = {}
    
    async def execute(self, graph: CompiledStateGraph, 
                      initial_state: dict,
                      execution_id: str) -> str:
        """启动异步执行，返回 execution_id"""
        
    async def get_status(self, execution_id: str) -> ExecutionStatus:
        """查询执行状态"""
        
    async def pause(self, execution_id: str) -> bool:
        """暂停执行"""
        
    async def resume(self, execution_id: str) -> bool:
        """恢复执行"""
        
    async def terminate(self, execution_id: str) -> bool:
        """终止执行"""
```

#### 2.6.2 执行上下文

```python
@dataclass
class ExecutionContext:
    execution_id: str
    graph: CompiledStateGraph
    state: WorkflowState          # 当前状态
    history: List[NodeHistory]    # 历史执行记录
    status: ExecutionStatus       # PENDING/RUNNING/PAUSED/COMPLETED/FAILED
    created_at: datetime
    updated_at: datetime
    
@dataclass  
class NodeHistory:
    node_id: str
    started_at: datetime
    completed_at: datetime
    status: NodeStatus
    input: dict
    output: Any
    error: str = None
```

#### 2.6.3 节点执行流程

```
graph.invoke() 产生 event stream
        ↓
   解析 event type
        ↓
    ┌───┴───┐
    ↓       ↓
node_started  node_completed
    ↓
记录开始时间
    ↓
adapter.execute(node, state)
    ↓
   执行结果
    ↓
记录完成时间
    ↓
EventBus.publish(event)
    ↓
PushGateway.process(event)
```

---

## 3. 可观测性设计

### 3.1 事件总线

```python
class EventBus:
    """进程内事件总线"""
    
    def subscribe(self, handler: EventHandler, 
                  event_types: List[str] = None,
                  execution_ids: List[str] = None) -> str:
        """订阅事件，返回 subscription_id"""
        
    def unsubscribe(self, subscription_id: str) -> None:
        """取消订阅"""
        
    def publish(self, event: ExecutionEvent) -> None:
        """发布事件"""
```

### 3.2 事件定义

```python
class ExecutionEvent:
    event_type: str               # 事件类型
    execution_id: str             # 关联的执行 ID
    node_id: str                  # 关联的节点 ID（可为 None）
    timestamp: datetime            # 事件时间
    payload: dict                 # 事件数据
    
EVENT_TYPES = [
    "execution_started",          # Graph 执行开始
    "execution_completed",        # Graph 执行完成
    "execution_failed",           # Graph 执行失败
    "node_started",               # 节点开始
    "node_completed",             # 节点完成
    "node_failed",                # 节点失败
    "node_retried",               # 节点重试
    "edge_routed",                # 边路由决策
    "state_updated",              # 状态更新
    "paused",                     # 执行暂停
    "resumed",                    # 执行恢复
]
```

### 3.3 执行状态

```python
class ExecutionStatus:
    execution_id: str
    graph_name: str
    status: Status                 # PENDING/RUNNING/PAUSED/COMPLETED/FAILED/TERMINATED
    current_node: str             # 当前执行节点
    progress: Progress            # 进度信息
    started_at: datetime
    updated_at: datetime
    estimated_completion: datetime # 预计完成时间（预估）
    
@dataclass
class Progress:
    total_nodes: int              # 总节点数
    completed_nodes: int          # 已完成
    failed_nodes: int             # 失败
    current_node: str             # 当前节点
    percentage: float             # 百分比
    elapsed_time: timedelta       # 已执行时间
    estimated_remaining: timedelta # 预计剩余时间
```

---

## 4. Push Gateway 设计

### 4.1 架构

```
EventBus → PushGateway → PlatformAdapters → 飞书/企微/Telegram/Slack
                      ↓
               RateLimiter
                      ↓
               RetryQueue
```

### 4.2 核心接口

```python
class PushGateway:
    def __init__(self, config: PushConfig):
        self.adapters: Dict[Platform, PlatformAdapter] = {}
        self.rate_limiter = RateLimiter(config.rate_limit)
        self.retry_queue = RetryQueue(max_retries=3)
    
    async def push(self, event: ExecutionEvent, 
                   targets: List[PushTarget]) -> PushResult:
        """推送事件到指定目标"""
        
    def register_adapter(self, platform: Platform, 
                        adapter: PlatformAdapter) -> None:
        """注册平台适配器"""
```

### 4.3 平台适配器

```python
class PlatformAdapter(ABC):
    @abstractmethod
    async def send(self, message: PushMessage) -> SendResult:
        """发送消息"""
        
    @abstractmethod
    def format(self, event: ExecutionEvent) -> PushMessage:
        """格式化事件为推送消息"""

# 飞书适配器
class FeishuAdapter(PlatformAdapter):
    def __init__(self, webhook_url: str, bot_name: str = "GraphAgent"):
        self.webhook_url = webhook_url
        
    def format(self, event: ExecutionEvent) -> PushMessage:
        # 渲染卡片模板
        return PushMessage(
            msg_type="interactive",
            card=self._render_card(event)
        )

# Telegram 适配器
class TelegramAdapter(PlatformAdapter):
    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        
    def format(self, event: ExecutionEvent) -> PushMessage:
        return PushMessage(
            text=self._render_text(event),
            parse_mode="Markdown"
        )
```

### 4.4 推送模板

```yaml
# push_templates/feishu_node_completed.yaml
template_id: feishu_node_completed
platform: feishu
trigger: node_completed
content: |
  🎯 **节点完成**
  
  **任务**: {{ execution.graph_name }}
  **节点**: {{ node.id }}
  **状态**: ✅ 完成
  
  **耗时**: {{ node.elapsed_time }}s
  
  {{#if node.output}}
  **输出**: 
  ```
  {{ node.output_summary }}
  ```
  {{/if}}
  
  [查看详情]({{ execution.detail_url }})

# push_templates/feishu_execution_failed.yaml
template_id: feishu_execution_failed
platform: feishu
trigger: execution_failed
content: |
  🚨 **执行失败**
  
  **任务**: {{ execution.graph_name }}
  **节点**: {{ failed_node.id }}
  
  **错误**: 
  ```
  {{ error.message }}
  ```
  
  [查看详情]({{ execution.detail_url }})
```

### 4.5 推送控制

```python
class PushPolicy:
    """推送策略"""
    
    # 推送频率控制
    rate_limit: int = 10          # 每分钟最多推送次数
    batch_interval: int = 60      # 批处理间隔（秒）
    
    # 静默时段
    silent_hours: List[Tuple[time, time]] = []
    
    # 按事件类型筛选
    event_types_filter: List[str] = [
        "node_completed",          # 默认：只推送节点完成
        "execution_failed",        # 失败时一定推送
        "execution_completed",    # 完成时推送
    ]
    # 注意：node_started 不推送（太频繁）
    
    # 按节点类型筛选
    node_types_filter: List[str] = None  # None = 所有类型
```

---

## 5. 执行层适配器

### 5.1 适配器接口

```python
class ExecutorAdapter(ABC):
    """节点执行适配器"""
    
    @abstractmethod
    async def execute_atomic(self, node: AtomicNode, 
                             state: WorkflowState) -> NodeResult:
        """执行原子节点"""
        
    @abstractmethod
    async def execute_dynamic(self, node: DynamicNode,
                              state: WorkflowState) -> NodeResult:
        """执行动态节点"""
        
    @abstractmethod
    async def execute_subgraph(self, node: SubgraphNode,
                                state: WorkflowState) -> NodeResult:
        """执行子图节点"""

@dataclass
class NodeResult:
    success: bool
    output: Any = None
    error: str = None
    next_nodes: List[str] = None
    updated_state: dict = None
```

### 5.2 内置适配器

| 适配器 | 适用场景 | 依赖 |
|--------|---------|------|
| DirectAdapter | 简单计算、纯 Python 逻辑 | 无 |
| ClaudeCodeAdapter | 复杂编程任务 | Claude Code CLI |
| DeerFlowAdapter | 需要沙箱 + 记忆的任务 | DeerFlow |
| SubprocessAdapter | 任意命令行工具 | 无 |

### 5.3 Claude Code 适配器

```python
class ClaudeCodeAdapter(ExecutorAdapter):
    """通过 Claude Code 执行原子节点"""
    
    def __init__(self, model: str = "claude-opus-4"):
        self.model = model
        
    async def execute_atomic(self, node, state) -> NodeResult:
        prompt = self._render_prompt(node.prompt, state)
        
        # 构造 Claude Code 任务
        task = f"""
{prompt}

任务类型: {node.config.agent_type}
可用工具: {node.config.tools}
"""
        
        # 执行
        proc = await asyncio.create_subprocess_exec(
            "claude", "--print", task,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        
        stdout, stderr = await proc.communicate()
        
        if proc.returncode == 0:
            return NodeResult(success=True, output=stdout.decode())
        else:
            return NodeResult(success=False, error=stderr.decode())
```

### 5.4 DeerFlow 适配器

```python
class DeerFlowAdapter(ExecutorAdapter):
    """通过 DeerFlow SubagentExecutor 执行"""
    
    def __init__(self, deerflow_url: str = "http://localhost:2024"):
        self.client = DeerFlowClient(deerflow_url)
        
    async def execute_atomic(self, node, state) -> NodeResult:
        prompt = self._render_prompt(node.prompt, state)
        
        # 调用 DeerFlow API
        response = await self.client.execute_subagent(
            agent_type=node.config.agent_type,
            prompt=prompt,
            tools=node.config.tools,
            sandbox=True
        )
        
        if response.status == "completed":
            return NodeResult(
                success=True, 
                output=response.output
            )
        else:
            return NodeResult(
                success=False,
                error=response.error
            )
```

---

## 6. 状态管理

### 6.1 状态分层

```
┌─────────────────────────────────────────┐
│  ExecutionContext.state (内存)           │  ← 当前执行状态
├─────────────────────────────────────────┤
│  StateManager (Redis/DB)                 │  ← 持久化状态
├─────────────────────────────────────────┤
│  Checkpoint (定时快照)                   │  ← 断点续跑
└─────────────────────────────────────────┘
```

### 6.2 状态持久化

```python
class StateManager:
    """状态管理器"""
    
    async def save_checkpoint(self, ctx: ExecutionContext) -> None:
        """保存检查点"""
        
    async def load_checkpoint(self, execution_id: str) -> ExecutionContext:
        """加载检查点"""
        
    async def get_latest_state(self, execution_id: str) -> WorkflowState:
        """获取最新状态"""
        
    async def update_state(self, execution_id: str, 
                           updates: dict) -> None:
        """更新状态"""
```

---

## 7. 目录结构

```
deer-flow-custom-graph/
├── REQUIREMENTS.md                    # 需求文档
├── ARCHITECTURE.md                    # 本文档
├── DESIGN.md                          # 详细设计（整合方案）
│
├── src/
│   └── graphagent/
│       ├── __init__.py
│       ├── gateway.py                 # 网关层
│       ├── lead_agent/                # Lead Agent
│       │   ├── __init__.py
│       │   ├── planner.py             # 规划器（意图识别 + Graph 匹配/生成）
│       │   └── prompts.py              # Prompt 模板
│       ├── registry/                   # Graph Registry
│       │   ├── __init__.py
│       │   ├── store.py               # 存储
│       │   ├── index.py               # 索引
│       │   └── generator.py           # Graph 生成器
│       ├── executor/                   # 执行器
│       │   ├── __init__.py
│       │   ├── engine.py               # GraphExecutor 核心
│       │   ├── context.py              # ExecutionContext
│       │   ├── adapters/               # 执行适配器
│       │   │   ├── __init__.py
│       │   │   ├── base.py             # ExecutorAdapter 基类
│       │   │   ├── direct.py          # DirectAdapter
│       │   │   ├── claude_code.py      # ClaudeCodeAdapter
│       │   │   └── deerflow.py         # DeerFlowAdapter
│       │   └── langgraph_wrapper.py   # langgraph-workflow-builder 集成
│       ├── observer/                   # 可观测性
│       │   ├── __init__.py
│       │   ├── event_bus.py            # 事件总线
│       │   ├── events.py               # 事件定义
│       │   ├── status.py               # 状态查询
│       │   └── metrics.py              # 指标采集
│       └── push/                       # Push Gateway
│           ├── __init__.py
│           ├── gateway.py              # PushGateway 核心
│           ├── adapters/               # 平台适配器
│           │   ├── __init__.py
│           │   ├── base.py             # PlatformAdapter 基类
│           │   ├── feishu.py           # 飞书
│           │   ├── wecom.py            # 企微
│           │   ├── telegram.py         # Telegram
│           │   └── slack.py            # Slack
│           ├── templates/              # 推送模板
│           │   ├── feishu_*.yaml
│           │   └── telegram_*.yaml
│           └── policy.py               # 推送策略
│
├── graphs/                            # Graph 仓库
│   ├── code_dev.yaml                 # 软件开发模板
│   ├── research.yaml                 # 研究模板
│   ├── report.yaml                   # 报告模板
│   └── custom/                       # 用户自定义
│
├── tests/
│   ├── unit/
│   └── integration/
│
├── pyproject.toml
└── README.md
```

---

## 8. 数据流

### 8.1 完整执行流程

```
1. 用户发起请求
   POST /api/execute
   {"task": "帮我做一个用户登录功能", "channel": "feishu"}

2. Gateway 接收，路由到 Lead Agent
   ↓
3. Lead Agent 分析意图
   - 查询 Registry：没有完全匹配的
   - 选择 code_dev 模板
   - 生成 Graph YAML（可能需要用户确认）
   ↓
4. 保存 Graph 到 Registry
   - graph_id = "custom_20240101_001"
   - 保存到 graphs/custom/custom_20240101_001.yaml
   ↓
5. 编译 Graph
   - load_workflow() → WorkflowConfig
   - compile_workflow() → CompiledStateGraph
   ↓
6. 创建执行上下文
   - execution_id = "exec_abc123"
   - initial_state = {"task": "用户登录功能", ...}
   - status = PENDING
   ↓
7. 启动异步执行
   - executor.execute() 放入后台队列
   - 返回 execution_id 给用户
   ↓
8. 异步执行循环
   for event in graph.invoke(initial_state):
       event_bus.publish(event)
       state_manager.update(event)
       push_gateway.process(event)
   ↓
9. 执行完成
   - 状态 = COMPLETED
   - 最终推送
```

### 8.2 推送流程

```
EventBus.publish(node_completed)
        ↓
PushGateway.process(event)
        ↓
检查 PushPolicy
  - 频率限制？
  - 静默时段？
  - 事件类型过滤？
        ↓（通过检查）
选择推送模板
  - node_completed → feishu_node_completed.yaml
  - execution_failed → feishu_execution_failed.yaml
        ↓
FeishuAdapter.format()
  - 渲染模板
  - 填充变量
        ↓
发送到飞书 Webhook
        ↓
失败？→ RetryQueue（最多3次）
```

---

## 9. API 设计

### 9.1 REST API

```
# Graph 管理
GET    /api/graphs                    # 列出所有 Graph
GET    /api/graphs/{id}                # 获取 Graph 详情
POST   /api/graphs                    # 创建 Graph
PUT    /api/graphs/{id}               # 更新 Graph
DELETE /api/graphs/{id}               # 删除 Graph

# 执行
POST   /api/execute                   # 启动执行
GET    /api/executions/{id}           # 查询执行状态
POST   /api/executions/{id}/pause    # 暂停
POST   /api/executions/{id}/resume    # 恢复
POST   /api/executions/{id}/terminate # 终止
GET    /api/executions/{id}/history   # 执行历史

# 推送配置
GET    /api/push/config               # 获取推送配置
PUT    /api/push/config               # 更新推送配置
```

### 9.2 WebSocket API

```
# 实时事件订阅
WS /api/ws/executions/{id}/events

# 消息格式
{
  "type": "event",
  "event_type": "node_completed",
  "execution_id": "exec_abc123",
  "node_id": "coding",
  "timestamp": "2024-01-01T10:00:00Z",
  "data": {...}
}
```

---

## 10. 安全性考虑

### 10.1 Graph 生成安全

```
Agent 生成的 Graph YAML 需要验证：
1. 节点数量限制（防止资源耗尽）
2. 边数量限制（防止死循环）
3. prompt 内容审查（防止 prompt 注入）
4. 禁止危险操作（rm -rf 等）
```

### 10.2 执行隔离

```
Atomic Node 执行：
1. Claude Code 模式：在 Subprocess 中运行，有资源限制
2. DeerFlow 模式：在 Sandbox Docker 容器中运行
3. Direct 模式：只允许预定义的函数白名单
```

### 10.3 推送脱敏

```
推送内容自动脱敏：
1. 路径脱敏：/home/user → /home/[user]
2. 密钥脱敏：sk-xxx → sk-***
3. 错误信息脱敏：堆栈信息只显示关键行
```
