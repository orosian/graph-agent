# Graph-Based Agent Orchestration — Requirements Document

> **项目代号**：GraphAgent
> **版本**：v0.1.0
> **状态**：需求定义阶段

---

## 1. 项目愿景

构建一个**图优先（Graph-First）**的 AI Agent 编排框架，其核心理念是：

> **规划（Plan）即 Graph，执行（Execute）即 Graph 遍历**

- 用户与 Agent 对话，Agent 分析意图
- Agent 检查 Graph Registry 是否有可复用的 Graph
- 无匹配 Graph 时，Agent 自动生成并保存
- Graph 执行过程完全异步且可观测
- 进度主动推送至通讯平台（飞书、企业微信、Telegram 等）

**与 DeerFlow 的关系**：DeerFlow 作为执行层插件之一，提供沙箱隔离和 SubagentExecutor 能力。

---

## 2. 核心术语

| 术语 | 定义 |
|------|------|
| **Graph** | 由节点（Node）和边（Edge）组成的有向无环图，定义工作流的静态骨架 |
| **Atomic Node** | 原子节点，执行不可再分的最小单元（调用 Agent 或执行代码） |
| **Dynamic Node** | 动态节点，由 LLM 在运行时决定其内部的子图结构 |
| **Subgraph Node** | 子图节点，引用另一个 Graph 作为子流程 |
| **Edge Condition** | 边条件，决定下一个节点的路由 |
| **Graph Registry** | Graph 的持久化存储，支持按类型/描述检索 |
| **Executor** | 图执行引擎，负责图的遍历和节点调度 |
| **Observer** | 观察者，订阅执行事件并渲染状态 |
| **Push Gateway** | 推送网关，将执行进度主动推送到通讯平台 |

---

## 3. 功能需求

### 3.1 Graph 管理

#### REQ-GM-001：Graph 定义
- 支持 YAML/JSON 格式声明 Graph
- 每个 Graph 包含：名称、描述、入口节点、节点列表、边列表、状态 schema
- 支持节点类型：atomic、dynamic、subgraph
- 支持边类型：无条件边、条件边

#### REQ-GM-002：Graph 注册
- Graph 可保存到 Registry（文件系统或数据库）
- 保存时自动生成唯一 ID 和版本号
- 支持 Graph 的描述文本，用于意图匹配

#### REQ-GM-003：Graph 检索
- 支持按名称精确匹配
- 支持按描述/标签语义检索（向量相似度）
- 支持按类型筛选（code_dev、research、report 等）

#### REQ-GM-004：Graph 复用
- 相同类型任务可复用已有 Graph
- 支持 Graph 模板变量（参数化）
- 支持 Graph 继承（extend + override）

---

### 3.2 Graph 生成

#### REQ-GG-001：自然语言 → Graph
- Agent 接收用户任务后，可生成对应的 Graph YAML
- 生成的 Graph 经过验证后保存到 Registry
- 生成过程展示给用户（可干预/确认）

#### REQ-GG-002：Graph 模板
- 内置常用场景模板：code_dev、research、report、ci_cd
- 模板可作为新 Graph 的起点
- 模板支持参数化（{task_type}、{language} 等）

#### REQ-GG-003：Graph 验证
- 保存前验证 Graph 合法性：节点 ID 唯一、边引用有效、死节点检测
- 循环检测（条件边可形成循环，允许；死节点不允许）
- 验证失败时给出具体错误位置

---

### 3.3 Graph 执行

#### REQ-GE-001：图遍历
- 从 entry 节点开始，按边顺序执行
- 遇到条件边时，根据状态计算下一个节点
- 支持并行节点（多个无条件 next 边）
- 支持循环（条件边指向前序节点）

#### REQ-GE-002：节点执行
- Atomic Node 调用配置的 Agent/工具执行
- Dynamic Node 调用 Lead Agent 动态生成子图并执行
- Subgraph Node 加载并执行引用的子 Graph
- 执行结果写入状态，供后续节点消费

#### REQ-GE-003：状态管理
- 每个执行实例维护独立状态
- 状态包含：当前节点、历史节点列表、节点输出、错误信息
- 状态可序列化，支持断点续跑

#### REQ-GE-004：执行控制
- 支持暂停（Pause）
- 支持恢复（Resume）
- 支持终止（Terminate）
- 支持重试单个节点（Retry）

---

### 3.4 异步执行

#### REQ-AE-001：非阻塞执行
- Graph 执行在独立协程/进程中运行
- 主线程不阻塞，用户可继续其他操作
- 每个 Graph 执行有唯一 execution_id

#### REQ-AE-002：执行状态查询
- 根据 execution_id 查询当前状态
- 返回：当前节点、已完成节点、进度百分比、错误信息
- 支持分页的历史事件列表

#### REQ-AE-003：断点续跑
- 执行状态定期持久化
- 服务重启后可恢复执行
- 从上次失败的节点继续

---

### 3.5 可观测性

#### REQ-OB-001：执行事件
- 节点开始执行（node_started）
- 节点执行完成（node_completed）
- 节点执行失败（node_failed）
- 边路由决策（edge_routed）
- Graph 执行完成（graph_completed）
- Graph 执行失败（graph_failed）

#### REQ-OB-002：事件订阅
- Observer 可订阅感兴趣的节点类型
- 支持按 execution_id 筛选
- 支持 WebSocket 实时推送

#### REQ-OB-003：执行日志
- 每个节点执行的输入/输出日志
- 日志级别：DEBUG、INFO、WARN、ERROR
- 日志可关联到具体的 execution_id 和 node_id

#### REQ-OB-004：指标采集
- 节点执行耗时
- Graph 总执行时长
- 节点成功率/失败率
- 并行节点数量统计

---

### 3.6 主动推送（Push Gateway）

#### REQ-PU-001：平台适配
- 飞书（Feishu）Webhook / 机器人
- 企业微信（WeCom）Webhook / 机器人
- Telegram Bot
- Slack App
- 通用 Webhook（HTTP POST）

#### REQ-PU-002：推送触发
- 节点状态变更时推送
- Graph 执行完成/失败时推送
- 支持配置推送频率（每个事件 / 每分钟摘要 / 执行完成通知）

#### REQ-PU-003：推送内容
- 支持富文本格式（Markdown）
- 支持卡片模板（标题 + 内容 + 操作按钮）
- 支持自定义模板（用户配置推送格式）
- 包含执行链接（点击可查看详情）

#### REQ-PU-004：推送控制
- 用户可配置推送渠道和频率
- 支持静默时段（不打扰）
- 支持按 Graph 类型筛选推送

---

## 4. 非功能需求

### 4.1 性能

| 指标 | 要求 |
|------|------|
| Graph 编译时间 | < 100ms（100节点以内） |
| 单节点执行调度延迟 | < 50ms |
| 同时执行 Graph 数量 | ≥ 1000 |
| 状态查询响应时间 | < 20ms |

### 4.2 可用性

- 服务支持水平扩展（无状态设计）
- 单节点故障不影响其他执行实例
- 状态持久化保证不丢执行进度

### 4.3 安全性

- Graph 执行在沙箱隔离环境中
- Agent 生成 Graph 需经过安全校验
- 推送内容脱敏（敏感信息打码）

### 4.4 可维护性

- Graph YAML 可版本化管理（Git）
- 支持 Graph 热更新（不中断执行）
- 执行日志保留 30 天

---

## 5. 用户场景

### 场景 1：软件开发

```
用户：帮我做一个用户登录功能

Agent 分析：
- 匹配到 code_dev 模板
- 询问确认：是否使用标准开发流程？
- 用户确认后，加载 code_dev.yaml 并执行

Graph 执行：
design → coding → test → report
              ↑
         [test_fail: true]

推送：
- 设计完成 → 飞书推送
- 编码完成 → 飞书推送
- 测试失败（第3次重试） → 飞书推送 + 暂停等待指令
```

### 场景 2：深度研究

```
用户：调研一下 AI Agent 的最新发展

Agent 分析：
- 匹配到 research 模板
- 生成 research.yaml（搜索 → 分析 → 报告）

Graph 执行：
search → filter → analyze → report

推送：
- 搜索完成（找到 50 篇论文） → 飞书推送
- 分析完成 → 飞书推送
- 报告完成 → 飞书推送 + 附件
```

### 场景 3：动态任务

```
用户：帮我分析一下这个项目的代码质量

Agent 分析：
- 不是标准场景，需要动态生成 Graph
- 决定 Graph 结构：repo_scan → complexity → best_practices → report

Graph 执行：
repo_scan（动态发现代码结构）
    ↓
complexity（并行分析多个模块）
    ↓
best_practices（检查最佳实践）
    ↓
report（汇总输出）

推送：
- 每个节点开始/完成主动推送
- 异常时立即推送
```

---

## 6. 优先级定义

| 优先级 | 编号前缀 | 含义 |
|--------|---------|------|
| P0 | MUST | 必须实现，核心路径 |
| P1 | SHOULD | 应该实现，明显提升 |
| P2 | COULD | 可以实现，锦上添花 |
| P3 | WON'T | 暂不实现，记录在案 |

### P0 功能（MUST）

1. REQ-GM-001：Graph 定义（YAML）
2. REQ-GM-002：Graph 注册（保存/加载）
3. REQ-GE-001：图遍历（顺序 + 条件）
4. REQ-GE-002：节点执行（Atomic）
5. REQ-AE-001：非阻塞执行
6. REQ-AE-002：执行状态查询
7. REQ-OB-001：执行事件
8. REQ-PU-001：至少一个平台推送（飞书）

---

## 7. 外部依赖

| 依赖 | 用途 | 备注 |
|------|------|------|
| LangGraph | 图编译和执行引擎 | 核心依赖 |
| DeerFlow | 可选执行层 | 提供 SubagentExecutor/Sandbox |
| Claude Code / Codex | Agent 执行 | 可替换为其他 Agent |
| Redis | 状态缓存/事件队列 | 可选，本地替代 |
| Milvus | 向量检索 | 可选，字符串匹配替代 |
| 飞书 SDK | 推送通知 | 按需选择平台 |

---

## 8. 已知约束

1. **Graph 拓扑不可变**：编译后的 Graph 结构不可在执行过程中修改（Dynamic Node 除外）
2. **无隐式循环**：只有显式条件边可以形成循环
3. **节点幂等性**：同一节点的重复执行应产生相同结果（建议，非强制）
4. **推送可靠性**：推送失败不阻塞执行，最多重试 3 次

---

## 9. 后续规划（待定）

- **COULD 级**：Graph 版本管理和回滚
- **COULD 级**：Graph 可视化编辑器
- **COULD 级**：Graph 执行模拟（不实际执行，预测结果）
- **WON'T 级**：跨 Graph 的状态依赖
