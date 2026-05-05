"""Lead Agent Prompt 模板集中管理"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class PromptTemplates:
    """Lead Agent 使用的所有 Prompt 模板"""
    
    # ============ 意图分析 Prompt ============
    INTENT_ANALYSIS_SYSTEM = """你是一个专业的需求分析助手。你的任务是对用户的输入进行分析，判断是否需要进一步澄清。

请分析用户的输入是否包含以下不明确的信息：
1. 模糊的描述（"大概"、"可能"、"类似"等）
2. 缺失的技术细节（如登录方式、数据源等）
3. 未指定的参数或配置
4. 可能有多种实现的选项

如果存在以上任何一种情况，请列出需要澄清的问题列表。
"""

    INTENT_ANALYSIS_USER = """请分析以下用户输入，判断是否需要澄清：

{user_input}

上下文信息：
{context}

请返回：
1. 是否需要澄清（yes/no）
2. 如果需要，列出具体的问题列表
"""

    # ============ Graph 匹配 Prompt ============
    GRAPH_MATCH_SYSTEM = """你是一个 Graph 模板匹配专家。你的任务是在已有的 Graph 模板中找到与用户需求最匹配的一个。

已有的 Graph 模板：
{available_graphs}

请根据用户需求选择最匹配的模板，或返回 "none" 表示没有合适的模板。
"""

    GRAPH_MATCH_USER = """用户需求：{user_input}

请选择最匹配的 Graph 模板ID，或返回 "none"。
"""

    # ============ Graph 生成 Prompt ============
    GRAPH_GENERATION_SYSTEM = """你是一个专业的 Graph 生成专家。你的任务是将用户需求转换为精确的 Graph 定义。

Graph 规范：
{graph_spec}

请根据以下要求生成 Graph：
1. 节点必须包含唯一的 ID、名称、类型和描述
2. 边必须指定 source、target 和可选的路由条件
3. 每个节点必须指定 executor 类型（llm、tool、script 等）
4. 输入输出映射必须明确指定
5. 对于需要人类审批的敏感操作，设置 metadata.require_approval: true
6. 使用 YAML 格式输出

上下文信息：
{context}
"""

    GRAPH_GENERATION_USER = """请根据以下需求生成 Graph：

{user_input}

要求：
{requirements}

请以 YAML 格式返回完整的 Graph 定义。
"""

    # ============ 澄清 Prompt ============
    CLARIFICATION_SYSTEM = """你是一个友好的需求澄清助手。你的任务是通过多轮对话帮助用户明确需求。

请遵循以下原则：
1. 每次只问 1-3 个最关键的问题
2. 问题要具体明确，便于用户回答
3. 根据用户的回答动态调整后续问题
4. 避免重复询问已明确的信息
"""

    CLARIFICATION_QUESTIONS_USER = """用户原始需求：{user_input}

已明确的上下文：
{clarified_context}

请生成下一步需要澄清的问题。
"""

    # ============ 节点实现 Prompt ============
    NODE_IMPLEMENTATION_SYSTEM = """你是一个专业的节点实现专家。你的任务是为 Graph 中的节点生成具体的实现代码。

节点类型说明：
- llm: 使用 LLM 进行处理，需要提供 prompt
- tool: 调用外部工具，需要提供工具名称和参数
- script: 执行脚本代码，需要提供代码内容
- subgraph: 调用子图，需要提供子图 ID
"""

    NODE_IMPLEMENTATION_USER = """请为以下节点生成实现细节：

节点 ID: {node_id}
节点类型: {node_type}
节点描述: {node_description}

输入映射：{input_mapping}
输出映射：{output_mapping}

上下文：{context}
"""


class PromptBuilder:
    """Prompt 构建器"""
    
    @staticmethod
    def build_intent_analysis(
        user_input: str,
        context: dict[str, Any] | None = None,
    ) -> tuple[str, str]:
        """构建意图分析 Prompt"""
        context_str = "\n".join(
            f"- {k}: {v}" for k, v in (context or {}).items()
        ) or "无"
        
        return (
            PromptTemplates.INTENT_ANALYSIS_SYSTEM,
            PromptTemplates.INTENT_ANALYSIS_USER.format(
                user_input=user_input,
                context=context_str,
            ),
        )
    
    @staticmethod
    def build_graph_match(
        user_input: str,
        available_graphs: list[str],
    ) -> tuple[str, str]:
        """构建 Graph 匹配 Prompt"""
        graphs_str = "\n".join(f"- {g}" for g in available_graphs)
        
        return (
            PromptTemplates.GRAPH_MATCH_SYSTEM.format(
                available_graphs=graphs_str or "无"
            ),
            PromptTemplates.GRAPH_MATCH_USER.format(user_input=user_input),
        )
    
    @staticmethod
    def build_graph_generation(
        user_input: str,
        graph_spec: str,
        context: dict[str, Any] | None = None,
        requirements: str = "",
    ) -> tuple[str, str]:
        """构建 Graph 生成 Prompt"""
        context_str = "\n".join(
            f"- {k}: {v}" for k, v in (context or {}).items()
        ) or "无"
        
        return (
            PromptTemplates.GRAPH_GENERATION_SYSTEM.format(
                graph_spec=graph_spec,
                context=context_str,
            ),
            PromptTemplates.GRAPH_GENERATION_USER.format(
                user_input=user_input,
                requirements=requirements or "无特殊要求",
            ),
        )
    
    @staticmethod
    def build_clarification(
        user_input: str,
        clarified_context: dict[str, Any],
    ) -> tuple[str, str]:
        """构建澄清 Prompt"""
        context_str = "\n".join(
            f"- {k}: {v}" for k, v in clarified_context.items()
        ) or "无"
        
        return (
            PromptTemplates.CLARIFICATION_SYSTEM,
            PromptTemplates.CLARIFICATION_QUESTIONS_USER.format(
                user_input=user_input,
                clarified_context=context_str,
            ),
        )