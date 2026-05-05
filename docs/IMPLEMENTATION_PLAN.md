# GraphAgent 补全实现方案

## 目标
完善 GraphAgent 项目，使其能够实现：
- 顶层 Lead Agent 做意图识别、需求澄清
- 路由到领域 Graph（DAG 固定流程）
- 节点调用具体 Agent（开发、测试、验收）

---

## 缺失部分清单

### 1. 预定义领域 Graph 模板

**位置**: `graphagent/graphs/`

需要创建：
- `software_development.py` - 软件开发流程
- `research.py` - 研究分析流程
- `code_review.py` - 代码审查流程

**software_development.py 示例结构**:
```python
# 标准开发流程：clarify → develop → unit_test → e2e_test → acceptance
DEVELOPMENT_GRAPH = Graph(
    id="software_development",
    name="软件开发流程",
    nodes=[
        AtomicNode(id="clarify", name="需求澄清", executor="llm",
                  prompt="澄清需求中的模糊点"),
        AtomicNode(id="develop", name="开发", executor="claude_code",
                  prompt="实现功能: {task}"),
        AtomicNode(id="unit_test", name="单元测试", executor="test_agent",
                  prompt="运行单元测试: {test_cmd}"),
        AtomicNode(id="fix_from_unit", name="修复(单元)", executor="claude_code",
                  prompt="修复单元测试失败: {feedback}"),
        AtomicNode(id="e2e_test", name="E2E测试", executor="e2e_agent",
                  prompt="运行E2E测试: {e2e_cmd}"),
        AtomicNode(id="fix_from_e2e", name="修复(E2E)", executor="claude_code",
                  prompt="修复E2E测试失败: {feedback}"),
        AtomicNode(id="acceptance", name="验收", executor="verification",
                  prompt="验收标准: {criteria}"),
    ],
    edges=[
        Edge(source="clarify", target="develop"),
        Edge(source="develop", target="unit_test"),
        Edge(source="unit_test", target="e2e_test",
             condition={"field": "test_passed", "operator": "eq", "value": True}),
        Edge(source="unit_test", target="fix_from_unit",
             condition={"field": "test_passed", "operator": "eq", "value": False}),
        Edge(source="fix_from_unit", target="develop"),
        Edge(source="e2e_test", target="acceptance",
             condition={"field": "test_passed", "operator": "eq", "value": True}),
        Edge(source="e2e_test", target="fix_from_e2e",
             condition={"field": "test_passed", "operator": "eq", "value": False}),
        Edge(source="fix_from_e2e", target="develop"),
        Edge(source="acceptance", target=END),
    ]
)
```

### 2. 具体 Executor 实现

**位置**: `graphagent/executor/adapters/`

需要实现：

#### 2.1 ClaudeCodeAdapter
```python
# graphagent/executor/adapters/claude_code.py
class ClaudeCodeAdapter(ExecutorAdapter):
    """Claude Code 执行器 - 通过 ACP 协议调用"""
    
    async def execute(self, node_id, executor_type, inputs, context):
        # 1. 构建 prompt
        # 2. 通过 ACP 调用 Claude Code
        # 3. 返回结果
```

#### 2.2 TestAgentAdapter  
```python
# graphagent/executor/adapters/test_agent.py
class TestAgentAdapter(ExecutorAdapter):
    """测试 Agent - 运行测试并收集结果"""
```

#### 2.3 VerificationAdapter
```python
# graphagent/executor/adapters/verification.py
class VerificationAdapter(ExecutorAdapter):
    """验收 Agent - 独立验证验收标准"""
```

### 3. InteractionManager 完整实现

**位置**: `graphagent/interaction/manager.py`

需要实现：
- `request_clarification()` - 需求澄清对话
- `request_approval()` - 人工审批节点
- `notify_progress()` - 进度通知

### 4. langgraph-workflow-builder 集成

**位置**: `graphagent/compiler/yaml_loader.py`

需要实现：
- 加载 YAML/JSON 定义的工作流
- 转换为 Graph 对象
- 复用 langgraph-workflow-builder 的验证逻辑

### 5. GraphRegistry 完善

**位置**: `graphagent/registry/store.py`

需要实现：
- `register()` - 注册 Graph
- `load()` - 加载 Graph
- `list_templates()` - 列出可用模板
- `match_template()` - 根据任务匹配模板

---

## 实现优先级

| 优先级 | 任务 | 工作量 | 依赖 |
|--------|------|--------|------|
| P0 | ClaudeCodeAdapter | 中 | 无 |
| P0 | software_development Graph | 小 | 无 |
| P0 | GraphRegistry.match_template | 小 | 无 |
| P1 | TestAgentAdapter | 中 | 无 |
| P1 | VerificationAdapter | 中 | 无 |
| P1 | InteractionManager | 大 | P0 |
| P2 | YAML 加载器 | 中 | langgraph-workflow-builder |
| P2 | 其他领域模板 | 小 | P0 |

---

## 文件结构

```
graphagent/
├── graphs/                           # 新增
│   ├── __init__.py
│   ├── software_development.py       # P0
│   ├── research.py                    # P2
│   └── code_review.py                 # P2
├── executor/
│   └── adapters/
│       ├── claude_code.py            # P0
│       ├── test_agent.py              # P1
│       ├── verification.py            # P1
│       └── __init__.py
├── interaction/
│   └── manager.py                     # P1
├── compiler/
│   └── yaml_loader.py                 # P2
└── registry/
    └── store.py                       # P0 (match_template)
```

---

## 验收标准

1. **Graph 编译**: `GraphCompiler` 能正确编译 `software_development` Graph
2. **节点执行**: `ClaudeCodeAdapter` 能调用 Claude Code 并返回结果
3. **流程控制**: 条件边能正确路由（测试失败 → 修复节点）
4. **模板匹配**: 用户说"开发XX功能"能匹配到 `software_development` 模板
5. **完整流程**: 
   ```
   用户: "开发用户登录功能"
   → Lead Agent 澄清需求
   → 匹配 software_development Graph
   → develop → unit_test → e2e_test → acceptance
   → 每个节点正确调用对应 Agent
   ```
