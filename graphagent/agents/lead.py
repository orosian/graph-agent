"""Lead Agent - 主导 Graph 生成和澄清"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from graphagent.compiler.compiler import GraphCompiler
from graphagent.interaction.manager import InteractionManager
from graphagent.interaction.models import InteractionResponse, InteractionType

if TYPE_CHECKING:
    from graphagent.core.models import Graph

logger = logging.getLogger(__name__)


class LeadAgent:
    """
    Lead Agent 负责：
    1. 分析用户输入，确定是否需要澄清
    2. 与用户/Agent 进行澄清对话
    3. 生成最终的 Graph
    """
    
    def __init__(
        self,
        graph_compiler: GraphCompiler,
        interaction_manager: InteractionManager | None = None,
        max_clarification_rounds: int = 3,
    ):
        """
        初始化 Lead Agent。
        
        Args:
            graph_compiler: Graph 编译器
            interaction_manager: 交互管理器（用于澄清）
            max_clarification_rounds: 最大澄清轮数
        """
        self.graph_compiler = graph_compiler
        self.interaction_manager = interaction_manager
        self.max_clarification_rounds = max_clarification_rounds
    
    async def process(
        self,
        user_input: str,
        context: dict[str, Any] | None = None,
    ) -> Graph:
        """
        处理用户输入，生成 Graph。
        
        Args:
            user_input: 用户输入
            context: 额外的上下文信息
        
        Returns:
            生成的 Graph
        """
        context = context or {}
        clarification_context = {}
        
        # 分析输入是否需要澄清
        needs_clarification, questions = await self._analyze_input(
            user_input, context
        )
        
        if not needs_clarification:
            # 直接生成 Graph
            return await self._generate_graph(user_input, context)
        
        # 进行澄清对话
        logger.info(f"Starting clarification, {len(questions)} questions")
        
        for round_num in range(self.max_clarification_rounds):
            # 请求澄清
            if questions:
                response = await self._request_clarification(
                    user_input,
                    questions,
                    clarification_context,
                    round_num,
                )
                
                # 从响应中提取澄清内容
                if response.answer:
                    # 简单的键值解析：假设格式为 "key: value" 或 "- key: value"
                    for line in response.answer.split('\n'):
                        line = line.strip()
                        if ':' in line:
                            key, value = line.split(':', 1)
                            clarification_context[key.strip()] = value.strip()
                        elif line.startswith('-'):
                            parts = line[1:].strip().split(':', 1)
                            if len(parts) == 2:
                                clarification_context[parts[0].strip()] = parts[1].strip()
                
                # 检查是否还有问题 - 继续澄清直到达到最大轮数
                # 如果用户回答了，认为澄清完成
                if response.answer and response.answer.strip():
                    # 用户已回答，认为澄清完成
                    break
                
                if not questions:
                    break
            
            # 生成中间 Graph 检查是否还需要澄清
            draft_graph = await self._generate_graph(
                user_input,
                {**context, **clarification_context},
                draft=True,
            )
            
            # 检查是否需要更多澄清
            needs_more, questions = await self._analyze_graph(draft_graph, context)
            
            if not needs_more:
                break
        
        # 生成最终 Graph
        return await self._generate_graph(
            user_input,
            {**context, **clarification_context},
        )
    
    async def _analyze_input(
        self,
        user_input: str,
        context: dict[str, Any],
    ) -> tuple[bool, list[str]]:
        """
        分析用户输入，判断是否需要澄清。
        
        Returns:
            (needs_clarification, questions)
        """
        # 简单的启发式判断
        questions = []
        
        # 检查是否缺少关键信息
        ambiguous_keywords = ["大概", "可能", "类似", "差不多", "什么的"]
        if any(kw in user_input for kw in ambiguous_keywords):
            questions.append("您能更具体地说明一下需求吗？")
        
        # 检查是否缺少技术细节
        if "登录" in user_input or "auth" in user_input.lower():
            if "方式" not in user_input and "method" not in user_input.lower():
                questions.append("登录方式是什么？（用户名密码/手机验证码/OAuth等）")
        
        if "数据库" in user_input or "db" in user_input.lower():
            if "表" not in user_input and "table" not in user_input.lower():
                questions.append("需要操作哪个数据库表？")
        
        return len(questions) > 0, questions
    
    async def _request_clarification(
        self,
        user_input: str,
        questions: list[str],
        context: dict[str, Any],
        round_num: int,
    ) -> InteractionResponse:
        """向用户/Agent 请求澄清"""
        
        # 合并多个问题为一个
        content = "为了更好地理解您的需求，请回答以下问题：\n\n"
        options = []
        
        for i, q in enumerate(questions[:5], 1):  # 最多 5 个问题
            content += f"{i}. {q}\n"
        
        # 如果有交互管理器，使用它
        if self.interaction_manager:
            return await self.interaction_manager.request_interaction(
                execution_id=f"clarification-{round_num}",
                node_id="lead-agent",
                request_type=InteractionType.CLARIFICATION_QUESTION,
                content=content,
                options=options if options else None,
                context={"user_input": user_input, "round": round_num},
            )
        
        # 没有交互管理器时，返回失败
        return InteractionResponse(
            request_id="",
            approved=False,
            answer="No interaction manager configured",
            handled_by="system",
        )
    
    async def _generate_graph(
        self,
        user_input: str,
        context: dict[str, Any],
        draft: bool = False,
    ) -> Graph:
        """使用 GraphCompiler 生成 Graph"""
        return await self.graph_compiler.compile_from_prompt(
            prompt=user_input,
            context=context,
            draft=draft,
        )
    
    async def _analyze_graph(
        self,
        graph: Graph,
        context: dict[str, Any],
    ) -> tuple[bool, list[str]]:
        """
        分析生成的 Graph，判断是否还需要澄清。
        
        Returns:
            (needs_clarification, questions)
        """
        questions = []
        
        # 检查是否有未填充的占位符
        for node in graph.nodes:
            if hasattr(node, "prompt") and node.prompt:
                if "TODO" in node.prompt or "待定" in node.prompt:
                    questions.append(f"节点 '{node.id}' 的具体实现还未确定，需要澄清")
        
        return len(questions) > 0, questions