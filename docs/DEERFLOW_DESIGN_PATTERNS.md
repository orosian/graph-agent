# DeerFlow 设计模式借鉴参考

> **用途**：GraphAgent 项目设计时参考 DeerFlow 的优秀工程实践
> **基于**：DeerFlow 2.0 源码分析和架构研究

---

## 1. Middleware Chain（中间件链模式）

### 原始实现

DeerFlow 的 Lead Agent 有 **14 层中间件**，按顺序串联处理请求：

```python
# agents/lead_agent/agent.py
MIDDLEWARE_CHAIN = [
    "ThreadDataMiddleware",      # 1. 初始化线程数据
    "SandboxMiddleware",         # 2. 沙箱上下文
    "SummarizationMiddleware",   # 3. 上下文压缩
    "TitleMiddleware",           # 4. 生成标题
    "TodoMiddleware",            # 5. 待办事项
    "MemoryMiddleware",          # 6. 记忆读取/写入
    "ViewImageMiddleware",       # 7. 图片预览
    "LoopDetectionMiddleware",   # 8. 循环检测
    "ClarificationMiddleware",   # 9. 追问澄清
    "SystemPromptMiddleware",    # 10. 系统提示词
    "ModelRoutingMiddleware",     # 11. 模型路由
    "ResponseMiddleware",        # 12. 响应处理
    "MetricsMiddleware",         # 13. 指标采集
    "FinalMiddleware",           # 14. 最终处理
]

def create_agent(model, tools, middlewares, system_prompt, thread_state):
    def agent_loop(state):
        current_state = state
        for middleware in middlewares:
            current_state = middleware(current_state, lambda s: s)
        return current_state
    return agent_loop
```

### 核心特点

| 特点 | 说明 |
|------|------|
| **纯函数** | 每个中间件是 `def middleware(state, next) -> state` |
| **无状态** | 中间件本身不持有状态，状态在 state 中流动 |
| **可插拔** | 按需组合，可增减中间件不影响其他部分 |
| **单一职责** | 每个中间件只做一件事 |

### GraphAgent 借鉴

```
GraphAgent 执行管道：
                                    
Input → AuthMiddleware → RateLimitMiddleware → GraphExecutionMiddleware
                                                           ↓
                                                    SandboxMiddleware
                                                           ↓
                                                    MetricsMiddleware
                                                           ↓
                                                    EventPublishMiddleware
                                                           ↓
                                                    Output
```

```python
# graphagent/executor/middleware.py

Middleware = Callable[[WorkflowState, NextFn], WorkflowState]

def auth_middleware(state: WorkflowState, next: NextFn) -> WorkflowState:
    """认证中间件"""
    if not state.get("user_id"):
        raise UnauthorizedError("Missing user authentication")
    return next(state)

def rate_limit_middleware(state: WorkflowState, next: NextFn) -> WorkflowState:
    """限流中间件"""
    key = f"rate:{state['user_id']}"
    if redis.incr(key) > RATE_LIMIT:
        raise RateLimitError("Too many requests")
    redis.expire(key, 60)
    return next(state)

def sandbox_middleware(state: WorkflowState, next: NextFn) -> WorkflowState:
    """沙箱隔离中间件"""
    state["sandbox_config"] = load_sandbox_config(state.get("execution_mode"))
    return next(state)

def metrics_middleware(state: WorkflowState, next: NextFn) -> WorkflowState:
    """指标收集中间件"""
    start = time.time()
    result = next(state)
    duration = time.time() - start
    metrics.record("node_execution_time", duration, tags={"node": state["current_node"]})
    return result

# 中间件链组装
DEFAULT_MIDDLEWARE_CHAIN = [
    auth_middleware,
    rate_limit_middleware,
    sandbox_middleware,
    metrics_middleware,
    event_publish_middleware,
]

async def run_middleware_chain(
    state: WorkflowState, 
    chain: list[Middleware]
) -> WorkflowState:
    """执行中间件链"""
    async def next_fn(s: WorkflowState) -> WorkflowState:
        return s  # 会被下一个中间件覆盖
    
    current_state = state
    for middleware in chain:
        current_state = await middleware(current_state, next_fn)
    return current_state
```

---

## 2. ThreadState（统一状态封装）

### 原始实现

```python
# agents/thread_state.py

class ThreadState(TypedDict, total=False):
    """一次会话的完整状态"""
    messages: Annotated[list, "operator.add_messages"]
    memory: dict                          # 记忆数据
    sandbox_state: dict                   # 沙箱状态
    task_history: list                    # 任务历史
    user_context: dict                    # 用户上下文
    current_task: str                     # 当前任务
    tools_results: dict                  # 工具调用结果
    loop_count: int                      # 循环计数
    iteration_budget: int                 # 迭代预算
    # ... 更多字段
```

### 核心特点

| 特点 | 说明 |
|------|------|
| **TypedDict** | 类型提示 + 运行时类型检查 |
| **单一数据源** | 整个执行链路共享同一个 state 对象 |
| **可演进** | 可随意添加新字段，不破坏现有逻辑 |
| **Annotated** | LangGraph 用来定义状态归约操作 |

### GraphAgent 借鉴

```python
# graphagent/executor/state.py

class WorkflowState(TypedDict, total=False):
    """Graph 执行时的完整状态"""
    
    # === 消息流 ===
    messages: Annotated[list, "operator.add_messages"]
    
    # === 执行上下文 ===
    execution_id: str
    graph_name: str
    graph_version: str
    
    # === 节点状态 ===
    current_node: str
    completed_nodes: list[str]
    failed_nodes: list[str]
    node_outputs: dict[str, Any]         # node_id -> output
    
    # === 执行控制 ===
    status: ExecutionStatus
    step_count: int
    error: str | None
    
    # === 任务数据 ===
    task: str
    parameters: dict[str, Any]           # Graph 模板参数
    
    # === 可观测性 ===
    events: list[ExecutionEvent]         # 事件历史
    started_at: str                      # ISO timestamp
    updated_at: str
    
    # === 可扩展字段 ===
    custom: dict[str, Any]               # 用户自定义数据


# 状态归约函数（LangGraph 需要）
def add_messages(state: WorkflowState, new_messages: list) -> WorkflowState:
    """向 messages 列表追加消息"""
    state["messages"] = state.get("messages", []) + new_messages
    return state


# 预定义状态工厂
def create_initial_state(
    execution_id: str,
    graph_name: str,
    task: str,
    parameters: dict = None
) -> WorkflowState:
    """创建初始执行状态"""
    return WorkflowState(
        execution_id=execution_id,
        graph_name=graph_name,
        task=task,
        parameters=parameters or {},
        messages=[],
        current_node="",                 # 入口节点由 Graph 定义
        completed_nodes=[],
        failed_nodes=[],
        node_outputs={},
        status=ExecutionStatus.PENDING,
        step_count=0,
        error=None,
        events=[],
        started_at=datetime.utcnow().isoformat(),
        updated_at=datetime.utcnow().isoformat(),
    )
```

---

## 3. 三层 Memory 系统

### 原始实现

```
┌─────────────────────────────────────────────────────────┐
│                    Memory Pyramid                        │
│                                                          │
│   ┌─────────────────────────────────────────────────┐   │
│   │            Long-Term Memory                      │   │
│   │   Milvus Vector DB                              │   │
│   │   语义检索，跨会话记忆，用户画像                    │   │
│   │   TTL: 永久                                        │   │
│   └─────────────────────────────────────────────────┘   │
│                        ↑                                 │
│   ┌─────────────────────────────────────────────────┐   │
│   │             Working Memory                       │   │
│   │   PostgreSQL                                     │   │
│   │   执行中间状态，当前任务上下文                      │   │
│   │   TTL: 1天                                        │   │
│   └─────────────────────────────────────────────────┘   │
│                        ↑                                 │
│   ┌─────────────────────────────────────────────────┐   │
│   │              Short-Term Memory                   │   │
│   │   Redis                                          │   │
│   │   会话内上下文，当前轮次的事实                      │   │
│   │   TTL: 1小时                                      │   │
│   └─────────────────────────────────────────────────┘   │
│                                                          │
└─────────────────────────────────────────────────────────┘
```

### 核心特点

| 层级 | 存储 | 用途 | TTL |
|------|------|------|-----|
| Short-term | Redis | 当前会话上下文 | 1 小时 |
| Working | PostgreSQL | 执行中间状态、断点 | 1 天 |
| Long-term | Milvus | 用户画像、跨会话知识 | 永久 |

### GraphAgent 借鉴

```python
# graphagent/memory/strategy.py

class MemoryStrategy(ABC):
    """记忆策略基类"""
    
    @abstractmethod
    async def read(self, key: str) -> Any: ...
    
    @abstractmethod
    async def write(self, key: str, value: Any, ttl: int = None) -> None: ...
    
    @abstractmethod
    async def search(self, query: str, top_k: int = 5) -> list[Any]: ...


class ShortTermMemory(MemoryStrategy):
    """短时记忆：Redis"""
    
    def __init__(self, redis_url: str = "redis://localhost:6379"):
        self.redis = redis.from_url(redis_url)
    
    async def read(self, key: str) -> Any:
        data = await self.redis.get(f"short:{key}")
        return json.loads(data) if data else None
    
    async def write(self, key: str, value: Any, ttl: int = 3600):
        await self.redis.setex(f"short:{key}", ttl, json.dumps(value))
    
    async def search(self, query: str, top_k: int = 5) -> list[Any]:
        # Redis 不擅长语义搜索，返回空
        return []


class WorkingMemory(MemoryStrategy):
    """工作记忆：PostgreSQL"""
    
    def __init__(self, db_url: str):
        self.engine = create_engine(db_url)
    
    async def read(self, key: str) -> Any:
        async with self.engine.connect() as conn:
            result = await conn.execute(
                text("SELECT value FROM working_memory WHERE key = :key"),
                {"key": key}
            )
            row = result.fetchone()
            return json.loads(row[0]) if row else None
    
    async def write(self, key: str, value: Any, ttl: int = 86400):
        async with self.engine.connect() as conn:
            await conn.execute(
                text("""
                    INSERT INTO working_memory (key, value, expires_at)
                    VALUES (:key, :value, NOW() + INTERVAL '1 day' * :ttl_ratio)
                    ON CONFLICT (key) DO UPDATE SET value = :value
                """),
                {"key": key, "value": json.dumps(value), "ttl_ratio": ttl / 86400}
            )
    
    async def search(self, query: str, top_k: int = 5) -> list[Any]:
        # PostgreSQL 全文搜索
        return []


class LongTermMemory(MemoryStrategy):
    """长时记忆：向量数据库"""
    
    def __init__(self, milvus_uri: str = "http://localhost:19530"):
        self.collection = MilvusClient(uri=milvus_uri).collection("long_term_memory")
    
    async def read(self, key: str) -> Any:
        results = self.collection.query(expr=f'id == "{key}"')
        return results[0]["data"] if results else None
    
    async def write(self, key: str, value: Any, ttl: int = None):
        embedding = embed_text(f"{key}: {value}")
        self.collection.insert({
            "id": key,
            "content": value,
            "embedding": embedding,
        })
    
    async def search(self, query: str, top_k: int = 5) -> list[Any]:
        query_embedding = embed_text(query)
        results = self.collection.search(
            data=[query_embedding],
            anns_field="embedding",
            limit=top_k,
        )
        return [r["entity"]["content"] for r in results[0]]


class CompositeMemory:
    """组合记忆策略：自动分层"""
    
    def __init__(self):
        self.short = ShortTermMemory()
        self.working = WorkingMemory()
        self.long = LongTermMemory()
    
    async def read_context(self, user_id: str, query: str) -> dict:
        """读取组合上下文"""
        return {
            "short_term": await self.short.read(user_id),
            "working": await self.working.read(user_id),
            "long_term": await self.long.search(query, top_k=3),
        }
    
    async def save_memory(self, user_id: str, data: dict) -> None:
        """保存到对应层级"""
        await self.short.write(user_id, data.get("short_term"), ttl=3600)
        await self.working.write(user_id, data.get("working"), ttl=86400)
        if data.get("long_term"):
            await self.long.write(f"{user_id}_{data['key']}", data["long_term"])
```

---

## 4. SubagentExecutor（异步任务执行器）

### 原始实现

```python
# subagents/executor.py

class SubagentStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

class SubagentExecutor:
    def __init__(self, config: SubagentConfig, tools: list, 
                 sandbox_state: dict, thread_data: dict):
        self.config = config
        self.tools = tools
        self.sandbox_state = sandbox_state
        self.thread_data = thread_data
        self._background_tasks: dict[str, asyncio.Task] = {}
    
    def execute_async(self, prompt: str) -> str:
        """发起异步执行，立即返回 task_id"""
        task_id = generate_task_id()
        self._background_tasks[task_id] = asyncio.create_task(
            self._execute_task(task_id, prompt)
        )
        return task_id
    
    async def _execute_task(self, task_id: str, prompt: str):
        try:
            self._update_status(task_id, SubagentStatus.RUNNING)
            
            # 实际执行逻辑
            result = await self._run_agent_loop(prompt)
            
            self._update_status(task_id, SubagentStatus.COMPLETED, result)
        except Exception as e:
            self._update_status(task_id, SubagentStatus.FAILED, error=str(e))
    
    def get_status(self, task_id: str) -> SubagentStatus | None:
        """查询任务状态"""
        return self._task_statuses.get(task_id)
    
    def get_result(self, task_id: str) -> Any | None:
        """获取任务结果（阻塞直到完成）"""
        ...
```

### 核心特点

| 特点 | 说明 |
|------|------|
| **发起/查询分离** | `execute_async()` 立即返回 task_id |
| **状态机完整** | PENDING → RUNNING → COMPLETED/FAILED |
| **后台执行** | asyncio.Task 独立运行，不阻塞调用方 |
| **可轮询/回调** | 外部可以不断 `get_status()` 查询 |

### GraphAgent 借鉴

```python
# graphagent/executor/task_executor.py

from enum import Enum
from dataclasses import dataclass, field
from typing import Any, Callable
import asyncio
import uuid

class NodeStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RETRYING = "retrying"

@dataclass
class TaskHandle:
    """任务句柄，用于查询和控制"""
    task_id: str
    node_id: str
    status: NodeStatus
    created_at: float
    started_at: float | None = None
    completed_at: float | None = None
    result: Any = None
    error: str | None = None
    retry_count: int = 0

@dataclass
class NodeResult:
    """节点执行结果"""
    success: bool
    output: Any = None
    error: str | None = None
    next_nodes: list[str] = field(default_factory=list)  # 条件路由用
    updated_state: dict = field(default_factory=dict)

class TaskExecutor:
    """异步节点任务执行器"""
    
    def __init__(self, adapter: "ExecutorAdapter"):
        self.adapter = adapter
        self._tasks: dict[str, TaskHandle] = {}
        self._background_jobs: dict[str, asyncio.Task] = {}
        self._result_futures: dict[str, asyncio.Future] = {}
    
    def submit(self, node_id: str, state: WorkflowState) -> TaskHandle:
        """提交任务，立即返回句柄"""
        task_id = str(uuid.uuid4())
        handle = TaskHandle(
            task_id=task_id,
            node_id=node_id,
            status=NodeStatus.PENDING,
            created_at=asyncio.get_event_loop().time(),
        )
        self._tasks[task_id] = handle
        self._result_futures[task_id] = asyncio.get_event_loop().create_future()
        
        # 启动后台执行
        self._background_jobs[task_id] = asyncio.create_task(
            self._run_node(task_id, node_id, state)
        )
        return handle
    
    async def _run_node(self, task_id: str, node_id: str, state: WorkflowState):
        handle = self._tasks[task_id]
        handle.status = NodeStatus.RUNNING
        handle.started_at = asyncio.get_event_loop().time()
        
        try:
            result = await self.adapter.execute_atomic(
                node=node_id,
                state=state
            )
            
            if result.success:
                handle.status = NodeStatus.COMPLETED
                handle.result = result.output
                self._result_futures[task_id].set_result(result)
            else:
                handle.status = NodeStatus.FAILED
                handle.error = result.error
                self._result_futures[task_id].set_exception(
                    NodeExecutionError(result.error)
                )
        
        except Exception as e:
            handle.status = NodeStatus.FAILED
            handle.error = str(e)
            self._result_futures[task_id].set_exception(e)
        
        finally:
            handle.completed_at = asyncio.get_event_loop().time()
    
    def status(self, task_id: str) -> NodeStatus | None:
        """查询状态（非阻塞）"""
        return self._tasks.get(task_id)?.status
    
    async def result(self, task_id: str, timeout: float = None) -> NodeResult:
        """获取结果（可选择阻塞等待）"""
        future = self._result_futures.get(task_id)
        if not future:
            raise KeyError(f"Task {task_id} not found")
        return await asyncio.wait_for(future, timeout=timeout)
    
    def cancel(self, task_id: str) -> bool:
        """取消任务"""
        task = self._background_jobs.get(task_id)
        if task and not task.done():
            task.cancel()
            self._tasks[task_id].status = NodeStatus.CANCELLED
            return True
        return False
    
    def retry(self, task_id: str) -> TaskHandle:
        """重试任务"""
        handle = self._tasks[task_id]
        if handle.status != NodeStatus.FAILED:
            raise ValueError("Can only retry failed tasks")
        
        handle.status = NodeStatus.RETRYING
        handle.retry_count += 1
        handle.error = None
        # 重新提交
        return self.submit(handle.node_id, handle.initial_state)
```

---

## 5. Sandbox 隔离（安全执行）

### 原始实现

```yaml
# DeerFlow Sandbox 配置示例
sandbox:
  type: docker                      # 或 kubernetes
  resources:
    cpu_limit: 0.5                  # 0.5 CPU 核心
    memory_limit: 512Mi             # 512MB 内存
    timeout: 300                    # 5分钟超时
  network:
    allowed_domains:
      - api.openai.com
      - api.anthropic.com
      - www.google.com
    blocked: true                   # 默认阻止其他网络
  filesystem:
    mount_points:
      /mnt/user-data: ./user_data   # 持久化目录
      /mnt/workspace: ./workspace   # 工作目录
  operations:
    allowed:
      - bash
      - read_file
      - write_file
      - search
    forbidden:
      - rm -rf /
      - send_email
      - curl to internal_ips
```

### 核心特点

| 维度 | 实现 |
|------|------|
| **资源隔离** | cgroup 限制 CPU/内存 |
| **网络隔离** | 白名单域名，其他默认阻断 |
| **文件系统隔离** | 挂载点映射，限制访问 |
| **操作审计** | forbidden 操作列表 |
| **超时控制** | 单次执行最大时长 |

### GraphAgent 借鉴

```python
# graphagent/sandbox/config.py

from dataclasses import dataclass, field
from typing import Literal

@dataclass
class SandboxConfig:
    """沙箱配置"""
    type: Literal["local", "docker", "kubernetes"] = "docker"
    
    # 资源限制
    cpu_limit: float = 0.5
    memory_limit: str = "512Mi"
    timeout_seconds: int = 300
    
    # 网络配置
    network_allowed_domains: list[str] = field(default_factory=list)
    network_blocked: bool = True
    
    # 文件系统
    mount_points: dict[str, str] = field(default_factory=dict)  # container_path: host_path
    
    # 操作白名单/黑名单
    allowed_operations: list[str] = field(default_factory=list)
    forbidden_operations: list[str] = field(default_factory=lambda: [
        "rm -rf /",
        "curl internal_ips",
        "send_email",
    ])

@dataclass
class SandboxContext:
    """沙箱执行上下文"""
    config: SandboxConfig
    execution_id: str
    workspace_dir: str
    result_dir: str

class SandboxExecutor:
    """沙箱执行器"""
    
    def __init__(self, config: SandboxConfig):
        self.config = config
        self._containers: dict[str, Any] = {}
    
    async def __aenter__(self):
        """启动沙箱容器"""
        container_id = await self._create_container(self.config)
        self._containers[container_id] = container_id
        return SandboxContext(
            config=self.config,
            execution_id=generate_id(),
            workspace_dir=f"/mnt/workspace/{container_id}",
            result_dir=f"/mnt/outputs/{container_id}",
        )
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """销毁沙箱容器"""
        for container_id in self._containers:
            await self._destroy_container(container_id)
        self._containers.clear()
    
    async def execute_bash(
        self, 
        ctx: SandboxContext, 
        command: str,
        timeout: int = None
    ) -> BashResult:
        """在沙箱中执行 Bash 命令"""
        # 前置检查
        self._check_forbidden(command)
        
        # 超时控制
        timeout = timeout or self.config.timeout_seconds
        
        # 执行
        result = await self._container_exec(
            ctx.workspace_dir,
            f"bash -c {shlex.quote(command)}",
            timeout=timeout
        )
        return result
    
    def _check_forbidden(self, command: str):
        """检查是否有禁止的操作"""
        for forbidden in self.config.forbidden_operations:
            if forbidden in command:
                raise ForbiddenOperationError(
                    f"Operation '{forbidden}' is not allowed in sandbox"
                )
```

---

## 6. Skills 系统（模块化技能声明）

### 原始实现

```markdown
<!-- DeerFlow Skill 文件示例 -->
<!-- 文件路径: /mnt/skills/public/research/SKILL.md -->

---
name: research
description: 深度研究工作流 - 搜索 → 分析 → 报告
version: 1.0.0
author: deerflow-team
compatibility: deerflow >= 2.0.0
tools:
  - web_search
  - web_extract
  - file_write
  - bash
---

## 流程说明

这个技能用于执行深度研究任务。

### 第一步：信息收集
使用 web_search 工具搜索相关主题，收集基础资料。

### 第二步：深度分析
对收集到的资料进行深度分析，提取关键信息。

### 第三步：报告生成
将分析结果整理成结构化报告。

## 使用示例

```
task: 研究 AI Agent 的最新发展
output_format: markdown
depth: comprehensive
```

## 注意事项

1. 搜索时使用多种关键词组合
2. 分析时注意信息的时效性
3. 报告需要包含引用来源
```

### 核心特点

| 特点 | 说明 |
|------|------|
| **Markdown 格式** | 非程序员也可编写和维护 |
| **声明式** | 不需要写代码，只描述流程 |
| **版本化管理** | Git 管理 Skills 历史 |
| **按需加载** | 运行时才加载需要的 Skill |
| **元数据头** | YAML frontmatter 定义 metadata |
| **可组合** | 复杂 Skill 由简单 Skill 拼接 |

### GraphAgent 借鉴（直接复用）

```yaml
<!-- GraphAgent 内置模板：graphs/code_dev.yaml -->

name: code_development
description: 通用软件开发流程 - 需求分析 → 编码 → 测试 → 部署
version: 1.0.0
author: graphagent-team
compatibility: graphagent >= 0.1.0

# 与 DeerFlow Skills 的区别：
# - nodes + edges 定义执行图
# - 支持条件边和循环
# - 支持多种 agent_type

entry: design

nodes:
  - id: design
    type: atomic
    agent_type: general-purpose
    description: 需求分析和方案设计
    prompt: |
      分析以下需求，输出技术设计方案：
      需求：{task}
      
      输出包含：
      1. 功能拆解
      2. 技术选型
      3. 实现计划
    next: coding

  - id: coding
    type: atomic
    agent_type: claude-code
    description: 代码实现
    prompt: |
      根据设计方案实现代码：
      {design.output}
    next: test

  - id: test
    type: atomic
    agent_type: bash
    description: 执行测试验证
    prompt: |
      运行测试：
      cd {workspace}
      pytest tests/ -v
    next: null  # 由条件边决定

  - id: report
    type: atomic
    agent_type: general-purpose
    description: 生成完成报告
    prompt: |
      生成开发完成报告：
      设计：{design.output}
      代码：已完成
      测试：{test.results}
    next: END

edges:
  - from: test
    to: coding
    condition:
      key: test_passed
      operator: equals
      value: false
  
  - from: test
    to: report
    condition:
      key: test_passed
      operator: equals
      value: true
```

---

## 7. Message Gateway（平台适配器模式）

### 原始实现

```
DeerFlow Gateway Architecture:

┌─────────────────────────────────────────────────────────────┐
│                    Message Gateway                           │
│                                                              │
│   ┌──────────────────────────────────────────────────────┐  │
│   │              Platform Adapters                         │  │
│   │  ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌───────────┐  │  │
│   │  │ Feishu  │ │ WeCom   │ │ Slack   │ │ Telegram  │  │  │
│   │  │Adapter  │ │ Adapter │ │ Adapter │ │  Adapter  │  │  │
│   │  └─────────┘ └─────────┘ └─────────┘ └───────────┘  │  │
│   └──────────────────────────────────────────────────────┘  │
│                            ↓                                 │
│   ┌──────────────────────────────────────────────────────┐  │
│   │              Unified Message Interface                 │  │
│   │  send_message() / format_message() / handle_event()  │  │
│   └──────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
```

### 核心特点

| 特点 | 说明 |
|------|------|
| **统一抽象** | 所有平台实现相同接口 |
| **格式转换隔离** | 每个 Adapter 只管自己的格式 |
| **新平台低成本** | 只需实现一个 Adapter |

### GraphAgent 借鉴（Push Gateway）

```python
# graphagent/push/adapters/base.py

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

@dataclass
class PushMessage:
    """统一的推送消息格式"""
    title: str
    content: str
    content_type: str = "markdown"  # markdown / text / card
    extra: dict[str, Any] = None    # 平台特定扩展

@dataclass
class PushResult:
    """推送结果"""
    success: bool
    message_id: str | None = None
    error: str | None = None

class PlatformAdapter(ABC):
    """推送平台适配器基类"""
    
    def __init__(self, config: dict):
        self.config = config
    
    @abstractmethod
    async def send(self, message: PushMessage, target: "PushTarget") -> PushResult:
        """发送消息到目标"""
        pass
    
    @abstractmethod
    def format_event(self, event: "ExecutionEvent") -> PushMessage:
        """将执行事件格式化为推送消息"""
        pass
    
    def validate_config(self) -> bool:
        """验证配置是否有效"""
        return True


# 具体实现

class FeishuAdapter(PlatformAdapter):
    """飞书推送适配器"""
    
    async def send(self, message: PushMessage, target: "PushTarget") -> PushResult:
        webhook_url = self.config["webhook_url"]
        card = self._render_card(message)
        
        async with aiohttp.ClientSession() as session:
            async with session.post(webhook_url, json=card) as resp:
                if resp.status == 200:
                    return PushResult(success=True)
                else:
                    return PushResult(success=False, error=await resp.text())
    
    def format_event(self, event: "ExecutionEvent") -> PushMessage:
        if event.event_type == "node_completed":
            return PushMessage(
                title=f"✅ 节点完成: {event.node_id}",
                content=f"""
执行任务: **{event.execution_id}**
节点: `{event.node_id}`
耗时: {event.data.get('elapsed_time', 'N/A')}s

[查看详情]({event.detail_url})
""",
                content_type="markdown"
            )
        elif event.event_type == "execution_failed":
            return PushMessage(
                title=f"❌ 执行失败: {event.execution_id}",
                content=f"""
节点: `{event.data.get('node_id')}`
错误: ```{event.data.get('error')}```

[查看详情]({event.detail_url})
""",
                content_type="markdown"
            )
        ...
    
    def _render_card(self, message: PushMessage) -> dict:
        return {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {"tag": "plain_text", "content": message.title},
                    "template": "red" if "失败" in message.title else "blue"
                },
                "elements": [
                    {"tag": "markdown", "content": message.content}
                ]
            }
        }


class TelegramAdapter(PlatformAdapter):
    """Telegram 推送适配器"""
    
    async def send(self, message: PushMessage, target: "PushTarget") -> PushResult:
        bot_token = self.config["bot_token"]
        chat_id = target.chat_id
        
        text = f"*{message.title}*\n\n{message.content}"
        
        async with aiohttp.ClientSession() as session:
            url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
            async with session.post(url, json={
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "Markdown"
            }) as resp:
                result = await resp.json()
                if result.get("ok"):
                    return PushResult(success=True, message_id=result["result"]["message_id"])
                return PushResult(success=False, error=result.get("description"))
    
    def format_event(self, event: "ExecutionEvent") -> PushMessage:
        # Telegram 格式化实现
        ...


# 适配器注册表

class AdapterRegistry:
    """适配器注册表"""
    
    _adapters: dict[str, type[PlatformAdapter]] = {}
    
    @classmethod
    def register(cls, platform: str, adapter_class: type[PlatformAdapter]):
        cls._adapters[platform] = adapter_class
    
    @classmethod
    def create(cls, platform: str, config: dict) -> PlatformAdapter:
        adapter_class = cls._adapters.get(platform)
        if not adapter_class:
            raise ValueError(f"Unknown platform: {platform}")
        return adapter_class(config)

# 注册内置适配器
AdapterRegistry.register("feishu", FeishuAdapter)
AdapterRegistry.register("telegram", TelegramAdapter)
AdapterRegistry.register("wecom", WeComAdapter)
AdapterRegistry.register("slack", SlackAdapter)
```

---

## 8. Checkpointing（断点续跑）

### 原始实现

DeerFlow 利用 LangGraph 的 checkpoint 机制：

```python
# LangGraph 内置 checkpointing
from langgraph.checkpoint import MemorySaver
from langgraph.graph import StateGraph

# 创建带 checkpoint 的图
checkpointer = MemorySaver()
graph = StateGraph(...)
compiled = graph.compile(checkpointer=checkpointer)

# 执行（自动保存 checkpoint）
config = {"configurable": {"thread_id": "user_123"}}
for event in compiled.stream(initial_state, config):
    # 每次状态变更自动持久化
    ...

# 中断？恢复执行
# 同一个 thread_id 下，状态已保存
for event in compiled.stream(None, config):  # 传入 None 从 checkpoint 恢复
    ...
```

### 核心特点

| 特点 | 说明 |
|------|------|
| **自动持久化** | 每次状态变更自动保存 |
| **线程隔离** | 通过 thread_id 隔离不同执行 |
| **零丢失** | 服务重启后状态可恢复 |
| **可回溯** | 可查看历史 checkpoint |

### GraphAgent 借鉴

```python
# graphagent/executor/checkpoint.py

import pickle
from datetime import datetime, timedelta
from typing import Optional
import json

class CheckpointManager:
    """检查点管理器"""
    
    def __init__(self, storage: "CheckpointStorage"):
        self.storage = storage
    
    async def save(self, ctx: "ExecutionContext") -> str:
        """保存检查点"""
        checkpoint = {
            "execution_id": ctx.execution_id,
            "graph_name": ctx.graph_name,
            "state": dict(ctx.state),          # WorkflowState
            "status": ctx.status.value,
            "node_outputs": ctx.node_outputs,
            "history": [
                {
                    "node_id": h.node_id,
                    "started_at": h.started_at.isoformat() if h.started_at else None,
                    "completed_at": h.completed_at.isoformat() if h.completed_at else None,
                    "status": h.status.value,
                }
                for h in ctx.history
            ],
            "saved_at": datetime.utcnow().isoformat(),
        }
        
        key = f"checkpoint:{ctx.execution_id}"
        await self.storage.save(key, json.dumps(checkpoint))
        return key
    
    async def load(self, execution_id: str) -> Optional[dict]:
        """加载检查点"""
        key = f"checkpoint:{execution_id}"
        data = await self.storage.load(key)
        return json.loads(data) if data else None
    
    async def list_checkpoints(self, graph_name: str = None) -> list[dict]:
        """列出所有检查点"""
        return await self.storage.list(
            prefix="checkpoint:",
            filter_fn=lambda k, v: (
                graph_name is None or json.loads(v)["graph_name"] == graph_name
            )
        )


class PostgresCheckpointStorage:
    """PostgreSQL 检查点存储"""
    
    def __init__(self, db_url: str):
        self.engine = create_async_engine(db_url)
    
    async def save(self, key: str, value: str):
        async with self.engine.begin() as conn:
            await conn.execute(
                text("""
                    INSERT INTO checkpoints (key, value, updated_at)
                    VALUES (:key, :value, NOW())
                    ON CONFLICT (key) DO UPDATE SET value = :value
                """),
                {"key": key, "value": value}
            )
    
    async def load(self, key: str) -> Optional[str]:
        async with self.engine.begin() as conn:
            result = await conn.execute(
                text("SELECT value FROM checkpoints WHERE key = :key"),
                {"key": key}
            )
            row = result.fetchone()
            return row[0] if row else None


class RedisCheckpointStorage:
    """Redis 检查点存储（轻量级）"""
    
    def __init__(self, redis_url: str):
        self.redis = redis.from_url(redis_url)
    
    async def save(self, key: str, value: str):
        await self.redis.set(f"ckpt:{key}", value)
    
    async def load(self, key: str) -> Optional[str]:
        return await self.redis.get(f"ckpt:{key}")


# 执行器集成检查点

class CheckpointableExecutor:
    """支持断点续跑的执行官"""
    
    def __init__(
        self, 
        checkpoint_manager: CheckpointManager,
        checkpoint_interval: int = 10  # 每 N 个节点保存一次
    ):
        self.checkpoint_manager = checkpoint_manager
        self.checkpoint_interval = checkpoint_interval
        self._node_count_since_checkpoint = 0
    
    async def execute(self, graph: CompiledGraph, initial_state: dict, 
                     execution_id: str) -> "ExecutionContext":
        
        # 检查是否有可恢复的 checkpoint
        checkpoint = await self.checkpoint_manager.load(execution_id)
        if checkpoint:
            ctx = self._restore_from_checkpoint(checkpoint)
        else:
            ctx = self._create_context(execution_id, graph, initial_state)
        
        # 执行循环
        async for event in graph.astream_events(ctx.state):
            ctx = self._apply_event(ctx, event)
            self._node_count_since_checkpoint += 1
            
            # 定期保存检查点
            if self._node_count_since_checkpoint >= self.checkpoint_interval:
                await self.checkpoint_manager.save(ctx)
                self._node_count_since_checkpoint = 0
        
        # 最终保存
        await self.checkpoint_manager.save(ctx)
        return ctx
```

---

## 9. REST/WS 双接口分离

### 原始实现

```python
# DeerFlow LangGraph Server API 结构

# REST: 控制平面
@router.post("/api/langgraph/threads/{thread_id}/runs/async")
async def create_run(thread_id: str, request: RunRequest):
    """发起异步执行"""
    run_id = await manager.create_run(thread_id, request.assistant_id)
    return {"run_id": run_id}

@router.post("/api/langgraph/runs/{run_id}/pause")
async def pause_run(run_id: str):
    """暂停执行"""
    await manager.pause(run_id)

@router.post("/api/langgraph/runs/{run_id}/resume")
async def resume_run(run_id: str):
    """恢复执行"""
    await manager.resume(run_id)

@router.post("/api/langgraph/runs/{run_id}/terminate")
async def terminate_run(run_id: str):
    """终止执行"""
    await manager.terminate(run_id)

@router.get("/api/langgraph/runs/{run_id}/status")
async def get_run_status(run_id: str):
    """查询状态"""
    return await manager.get_status(run_id)

# WebSocket: 数据平面
@router.websocket("/api/langgraph/threads/{thread_id}/runs/{run_id}/events")
async def run_events(websocket, thread_id: str, run_id: str):
    """实时事件流"""
    await websocket.accept()
    
    event_queue = manager.subscribe(run_id)
    
    try:
        while True:
            event = await event_queue.get()
            await websocket.send_json({
                "type": "event",
                "event_type": event.type,
                "data": event.data,
                "timestamp": event.timestamp.isoformat(),
            })
    except WebSocketDisconnect:
        manager.unsubscribe(run_id, event_queue)
```

### 核心特点

| 接口 | 职责 | 特点 |
|------|------|------|
| **REST** | 控制平面 | 发起、暂停、恢复、终止、查询 |
| **WebSocket** | 数据平面 | 实时推送执行事件 |

**不混用**：控制用 REST，数据用 WebSocket。

### GraphAgent 借鉴

```python
# graphagent/api/rest.py

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/api/executions", tags=["executions"])

class ExecuteRequest(BaseModel):
    graph_id: str
    task: str
    parameters: dict = {}

class ExecutionStatus(BaseModel):
    execution_id: str
    status: str
    current_node: str | None
    progress: float
    started_at: str
    updated_at: str

@router.post("", response_model=dict)
async def create_execution(req: ExecuteRequest):
    """发起 Graph 执行"""
    graph = registry.load(req.graph_id)
    compiled = compiler.compile(graph)
    execution_id = await executor.start(compiled, req.task, req.parameters)
    return {"execution_id": execution_id}

@router.get("/{execution_id}", response_model=ExecutionStatus)
async def get_status(execution_id: str):
    """查询执行状态"""
    status = await executor.get_status(execution_id)
    if not status:
        raise HTTPException(404, "Execution not found")
    return status

@router.post("/{execution_id}/pause")
async def pause_execution(execution_id: str):
    """暂停执行"""
    success = await executor.pause(execution_id)
    return {"success": success}

@router.post("/{execution_id}/resume")
async def resume_execution(execution_id: str):
    """恢复执行"""
    success = await executor.resume(execution_id)
    return {"success": success}

@router.post("/{execution_id}/terminate")
async def terminate_execution(execution_id: str):
    """终止执行"""
    success = await executor.terminate(execution_id)
    return {"success": success}


# graphagent/api/websocket.py

from fastapi import WebSocket
import asyncio

@router.websocket("/{execution_id}/events")
async def execution_events(websocket: WebSocket, execution_id: str):
    """WebSocket 实时事件流"""
    await websocket.accept()
    
    # 订阅事件
    queue = event_bus.subscribe(
        execution_id=execution_id,
        event_types=["node_started", "node_completed", "node_failed", 
                     "execution_completed", "execution_failed"]
    )
    
    try:
        while True:
            event = await queue.get()
            await websocket.send_json({
                "type": "execution_event",
                "event_type": event.event_type,
                "execution_id": event.execution_id,
                "node_id": event.node_id,
                "timestamp": event.timestamp,
                "data": event.data,
            })
    except asyncio.CancelledError:
        event_bus.unsubscribe(execution_id, queue)
    finally:
        await websocket.close()
```

---

## 10. 设计模式总结对照

| # | 设计模式 | GraphAgent 现状 | 借鉴优先级 |
|---|---------|---------------|-----------|
| 1 | Middleware Chain | 待实现 | ⭐⭐⭐ 高 |
| 2 | ThreadState 统一状态 | 已有雏形（WorkflowState） | ⭐⭐⭐ 高 |
| 3 | 三层 Memory | 待实现 | ⭐⭐⭐ 高 |
| 4 | SubagentExecutor | 待实现（TaskExecutor） | ⭐⭐⭐ 高 |
| 5 | Sandbox 隔离 | 可选能力 | ⭐⭐ 中 |
| 6 | Skills/Markdown 声明 | 已有（langgraph-wb YAML） | ✅ 已达成 |
| 7 | Platform Adapter | 已有雏形 | ⭐⭐ 中 |
| 8 | Checkpointing | 待实现 | ⭐⭐ 中 |
| 9 | REST/WS 双接口 | 待实现 | ⭐⭐ 中 |
| 10 | 单 Agent Loop | ❌ 不借鉴（核心改变点） | — |

---

## 参考文件

| 模式 | DeerFlow 源码路径 |
|------|------------------|
| Middleware Chain | `agents/middlewares/*.py` |
| ThreadState | `agents/thread_state.py` |
| Memory | `memory/*.py` |
| SubagentExecutor | `subagents/executor.py` |
| Sandbox | `sandbox/*.py` |
| Skills | `skills/**/*.md` |
| Platform Adapters | `gateway/platforms/*.py` |
| LangGraph Server | `langgraph_server/**/*.py` |
