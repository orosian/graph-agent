# GraphAgent 开发任务清单

> **项目代号**：GraphAgent
> **版本**：v0.1.0 → v0.2.0
> **基于**：docs/REQUIREMENTS.md、docs/ARCHITECTURE.md、docs/INTERACTION_FRAMEWORK.md
> **更新日期**：2026-05-05

---

## 一、目录结构调整

### 1.1 重命名 observer → events

文档定义的目录结构使用 `observer/`，实际代码使用 `events/`。**保持 `events/` 不变**（更简洁），只需在文档中更新说明。

| 文档路径 | 实际路径 | 状态 | 操作 |
|---------|---------|------|------|
| `observer/event_bus.py` | `events/bus.py` | ✅ 等效 | 无需操作 |
| `observer/events.py` | `events/models.py` | ✅ 等效 | 无需操作 |
| `observer/status.py` | — | ❌ 缺失 | **新建** |
| `observer/metrics.py` | — | ❌ 缺失 | **新建** |

### 1.2 重命名 lead_agent → agents

| 文档路径 | 实际路径 | 状态 | 操作 |
|---------|---------|------|------|
| `lead_agent/planner.py` | `agents/lead.py` | ✅ 等效 | 无需操作 |
| `lead_agent/prompts.py` | — | ❌ 缺失 | **新建或合并到 lead.py** |

---

## 二、缺失模块开发

### 2.1 P0 - 必须实现

#### 【P0-001】ExecutionContext 补充缺失字段

**文档位置**：`ARCHITECTURE.md` 2.6.2 节

**问题**：实际 `ExecutionContext` 缺少 `graph`、`state`、`current_interaction`、`interaction_history` 等字段。

**当前实现**：`executor/context.py`

**需要补充**：
```python
@dataclass
class ExecutionContext:
    # 现有字段
    execution_id: str
    status: ExecutionStatus
    current_node: str | None
    started_at: datetime
    updated_at: datetime
    node_results: dict[str, Any]
    
    # 缺失字段
    graph: Graph | None = None              # 关联的 Graph
    state: WorkflowState | None = None       # 当前执行状态
    current_interaction: InteractionRequest | None = None  # 当前交互请求
    interaction_history: list[InteractionRecord] = field(default_factory=list)  # 交互历史
```

**验收标准**：
- [ ] `ExecutionContext` 包含所有文档定义的字段
- [ ] 序列化/反序列化正常工作
- [ ] 现有测试通过

---

#### 【P0-002】API 路由补充缺失接口

**文档位置**：`ARCHITECTURE.md` 9.1 节

**问题**：部分 API 路由缺失。

**需要补充**：

| API | 方法 | 状态 | 实现文件 |
|-----|------|------|---------|
| `POST /api/graphs` | 创建 Graph | ❌ | `api/routes.py` |
| `PUT /api/graphs/{id}` | 更新 Graph | ❌ | `api/routes.py` |
| `DELETE /api/graphs/{id}` | 删除 Graph | ❌ | `api/routes.py` |
| `POST /api/executions/{id}/pause` | 暂停执行 | ❌ | `api/routes.py` |
| `POST /api/executions/{id}/resume` | 恢复执行 | ❌ | `api/routes.py` |
| `POST /api/executions/{id}/terminate` | 终止执行 | ❌ | `api/routes.py` |

**验收标准**：
- [ ] 所有缺失 API 返回 200/201/404 状态码
- [ ] API 文档注释完整
- [ ] 与现有 `LangGraphExecutor` 的 `pause/resume/terminate` 方法对接

---

#### 【P0-003】推适配器补充

**文档位置**：`ARCHITECTURE.md` 5.3-5.4 节、REQ-PU-001

**问题**：只有 Feishu 适配器，缺少企业微信、Telegram、Slack。

**需要补充**：

| 适配器 | 文件 | 状态 | 优先级 |
|--------|------|------|--------|
| FeishuAdapter | `push/adapters/feishu.py` | ✅ 已有 | - |
| WeComAdapter | `push/adapters/wecom.py` | ❌ | P2 |
| TelegramAdapter | `push/adapters/telegram.py` | ❌ | P2 |
| SlackAdapter | `push/adapters/slack.py` | ❌ | P3 |

**注意**：推适配器属于 P2/P3 优先级，可后续迭代。

---

### 2.2 P1 - 应该实现

#### 【P1-001】新增 `events/status.py` - 状态查询模块

**文档位置**：`ARCHITECTURE.md` 3.3 节

**功能**：提供执行状态查询接口。

```python
class ExecutionStatus:
    """执行状态"""
    
    execution_id: str
    graph_name: str
    status: Status
    current_node: str
    progress: Progress
    started_at: datetime
    updated_at: datetime

@dataclass
class Progress:
    total_nodes: int
    completed_nodes: int
    failed_nodes: int
    current_node: str
    percentage: float
    elapsed_time: timedelta
    estimated_remaining: timedelta
```

**验收标准**：
- [ ] 提供 `get_status(execution_id)` 方法
- [ ] 提供 `list_executions()` 方法
- [ ] 支持分页的历史事件列表

---

#### 【P1-002】新增 `events/metrics.py` - 指标采集模块

**文档位置**：`ARCHITECTURE.md` 3.3 节、REQ-OB-004

**功能**：采集执行指标。

```python
class MetricsCollector:
    """指标采集器"""
    
    # 指标定义
    - node_execution_time: 节点执行耗时
    - graph_total_time: Graph 总执行时长
    - node_success_rate: 节点成功率/失败率
    - parallel_node_count: 并行节点数量统计
```

**验收标准**：
- [ ] 记录每个节点的执行时长
- [ ] 聚合计算成功率和平均耗时
- [ ] 支持 Prometheus 格式导出

---

#### 【P1-003】EventBus 补充缺失事件类型

**文档位置**：`ARCHITECTURE.md` 3.2 节

**问题**：部分事件类型缺失。

**需要补充**：

| 事件类型 | 状态 | 触发时机 |
|---------|------|---------|
| `node_retried` | ❌ 缺失 | 节点重试时 |
| `edge_routed` | ❌ 缺失 | 边路由决策时 |
| `state_updated` | ❌ 缺失 | 状态更新时 |
| `resumed` | ❌ 缺失 | 执行恢复时 |

**验收标准**：
- [ ] 所有 `EVENT_TYPES` 常量定义完整
- [ ] `EventCallback` 覆盖所有事件类型

---

### 2.3 P2 - 可以实现

#### 【P2-001】新增 `agents/prompts.py` - Prompt 模板

**文档位置**：`ARCHITECTURE.md` 2.2 节

**功能**：集中管理 Lead Agent 使用的 Prompt 模板。

**内容**：
- 意图分析 Prompt
- Graph 匹配 Prompt
- Graph 生成 Prompt

---

#### 【P2-002】新增 `push/policy.py` - 推送策略

**文档位置**：`ARCHITECTURE.md` 4.5 节

**功能**：控制推送频率、静默时段、事件筛选。

```python
class PushPolicy:
    rate_limit: int = 10          # 每分钟最多推送次数
    batch_interval: int = 60       # 批处理间隔
    silent_hours: List[Tuple[time, time]] = []
    event_types_filter: List[str] = [...]
```

---

#### 【P2-003】新增 `push/templates/` - 推送模板

**文档位置**：`ARCHITECTURE.md` 4.4 节

**功能**：YAML 格式的推送模板。

**需要创建**：
- `push/templates/feishu_node_completed.yaml`
- `push/templates/feishu_execution_failed.yaml`
- `push/templates/feishu_node_started.yaml`
- 其他平台模板...

---

### 2.4 P3 - 暂不实现

以下功能记录在案，暂不开发：

| 功能 | 文档位置 | 说明 |
|------|---------|------|
| Graph 版本管理和回滚 | REQUIREMENTS.md 9 节 | COULD 级 |
| Graph 可视化编辑器 | REQUIREMENTS.md 9 节 | COULD 级 |
| Graph 执行模拟 | REQUIREMENTS.md 9 节 | COULD 级 |
| WebSocket 实时推送 | ARCHITECTURE.md 9.2 | 可用轮询替代 |
| 向量语义检索 | ARCHITECTURE.md 2.3 | 需要 Milvus |

---

## 三、交互框架集成

### 3.1 【P0-004】InteractionManager 与 LangGraphExecutor 集成

**文档位置**：`INTERACTION_FRAMEWORK.md`

**问题**：`InteractionManager` 已实现，但未与 `LangGraphExecutor` 深度集成。

**需要实现**：

1. **Approval 流程**（Node 执行层）
   - 节点配置 `require_approval: true` 时触发暂停
   - 通过 `InteractionManager.request_interaction()` 请求审批
   - 根据响应决定继续/拒绝/跳过

2. **Clarification 流程**（Graph 生成层）
   - `LeadAgent` 已实现基础澄清
   - 需要与 `GraphRegistry` 结合，实现 Graph 模板匹配

**验收标准**：
- [ ] 配置 `require_approval: true` 的节点执行前会暂停
- [ ] 审批请求正确路由到人类/Hermes
- [ ] 审批响应后执行继续或终止

---

### 3.2 【P1-004】HermesAgentAdapter 完善

**文档位置**：`INTERACTION_FRAMEWORK.md` 4.1 节

**当前状态**：已实现 `interaction/adapters/hermes.py`

**需要完善**：
- [ ] API URL 配置化（从配置文件读取）
- [ ] 响应解析增加更多关键词识别
- [ ] 添加置信度阈值，低置信度转人工

---

## 四、测试补充

### 4.1 单元测试

| 模块 | 测试文件 | 状态 |
|------|---------|------|
| `events/bus.py` | `tests/test_events.py` | 待补充 |
| `events/status.py` | `tests/test_status.py` | **新建** |
| `events/metrics.py` | `tests/test_metrics.py` | **新建** |
| `push/gateway.py` | `tests/test_push.py` | 待补充 |
| `api/routes.py` | `tests/test_api.py` | 待补充 |

### 4.2 集成测试

| 场景 | 测试文件 | 状态 |
|------|---------|------|
| Graph 创建 → 编译 → 执行 | `tests/integration/test_graph_flow.py` | **新建** |
| Interaction → Approval → Resume | `tests/integration/test_approval_flow.py` | **新建** |
| Push Gateway → 飞书推送 | `tests/integration/test_push_flow.py` | **新建** |

---

## 五、优先级汇总

```
P0 (MUST) — 必须完成才能达到 v0.2.0
├── [P0-001] ExecutionContext 补充缺失字段
├── [P0-002] API 路由补充缺失接口
├── [P0-003] 推适配器补充 (至少保留飞书)
└── [P0-004] InteractionManager 与 LangGraphExecutor 集成

P1 (SHOULD) — 提升功能完整性
├── [P1-001] 新增 events/status.py - 状态查询
├── [P1-002] 新增 events/metrics.py - 指标采集
├── [P1-003] EventBus 补充缺失事件类型
└── [P1-004] HermesAgentAdapter 完善

P2 (COULD) — 锦上添花
├── [P2-001] 新增 agents/prompts.py
├── [P2-002] 新增 push/policy.py
└── [P2-003] 新增 push/templates/

P3 (WON'T) — 暂不实现
├── Graph 版本管理
├── Graph 可视化
├── 向量语义检索
└── WebSocket 推送
```

---

## 六、验收标准

### 6.1 功能验收

- [ ] 所有 P0 功能完成并通过测试
- [ ] Graph 完整生命周期：定义 → 注册 → 编译 → 执行 → 查询
- [ ] Interaction 流程：Clarification → Graph 生成 → Approval → Node 执行
- [ ] 推送功能：飞书节点状态变更推送

### 6.2 质量验收

- [ ] `python -m pytest tests/` 全部通过
- [ ] 代码覆盖率 > 70%
- [ ] 无 `TODO` / `FIXME` 注释
- [ ] API 文档注释完整

### 6.3 文档验收

- [ ] ARCHITECTURE.md 更新目录结构
- [ ] API 接口文档完整
- [ ] README.md 更新快速开始指南
