"""Hermes Agent 适配器"""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from graphagent.interaction.models import AgentAdapter, InteractionRequest, InteractionResponse

logger = logging.getLogger(__name__)


class HermesAgentAdapter(AgentAdapter):
    """
    Hermes Agent 适配器。
    
    允许 Hermes 作为 GraphAgent 的交互处理者，
    用于审批、澄清等场景。
    """
    
    def __init__(
        self,
        api_url: str = "http://localhost:8080",
        api_key: str | None = None,
        default_prompt: str | None = None,
        timeout: float = 30.0,
    ):
        """
        初始化 Hermes 适配器。
        
        Args:
            api_url: Hermes API 地址
            api_key: API 密钥（可选）
            default_prompt: 默认提示词
            timeout: 请求超时时间
        """
        self._api_url = api_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout
        
        self._default_prompt = default_prompt or (
            "你是一个审批助手。用户请求执行以下操作，"
            "请判断是否批准。考虑：安全性、必要性、风险程度。\n"
            "如果批准，回复格式：批准 [原因]\n"
            "如果拒绝，回复格式：拒绝 [原因]\n"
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
        
        # 构建 prompt
        prompt = self._build_prompt(request)
        
        try:
            # 调用 Hermes
            response_text = await self._call_hermes(prompt)
            
            # 解析响应
            return self._parse_response(request, response_text)
            
        except Exception as e:
            logger.error(f"Hermes request failed: {e}")
            return InteractionResponse(
                request_id=request.request_id,
                approved=False,
                answer=None,
                handled_by=self.agent_id,
                comment=f"Hermes 调用失败: {str(e)}",
            )
    
    def _build_prompt(self, request: InteractionRequest) -> str:
        """构建发送给 Hermes 的 prompt"""
        
        type_prompts = {
            "clarification_question": "用户需要澄清一个问题，请给出清晰的问题：",
            "choice_request": "用户需要做出选择，请说明选项：",
            "confirm_understanding": "请确认理解是否正确：",
            "permission_request": "系统请求授权执行操作，请判断是否批准：",
            "confirmation_request": "需要确认操作，请判断是否正确：",
            "validation_request": "需要验证结果，请判断是否正确：",
        }
        
        prompt = f"## 任务\n{type_prompts.get(request.type.value, '请处理以下请求：')}\n\n"
        prompt += f"## 请求内容\n{request.content}\n\n"
        
        if request.options:
            prompt += f"## 可选选项\n"
            for i, opt in enumerate(request.options, 1):
                prompt += f"{i}. {opt}\n"
            prompt += "\n请直接回复选项编号和理由。\n"
        
        if request.context:
            prompt += f"\n## 附加信息\n{json.dumps(request.context, ensure_ascii=False, indent=2)}\n"
        
        return prompt
    
    async def _call_hermes(self, prompt: str) -> str:
        """调用 Hermes API"""
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.post(
                f"{self._api_url}/api/chat",
                json={"prompt": prompt},
                headers=headers,
            )
            response.raise_for_status()
            data = response.json()
            return data.get("response", data.get("content", ""))
    
    def _parse_response(
        self, 
        request: InteractionRequest, 
        response_text: str
    ) -> InteractionResponse:
        """解析 Hermes 的响应"""
        response_lower = response_text.lower().strip()
        
        # 检查批准关键词
        approved_keywords = ["批准", "确认", "同意", "approved", "yes", "confirm", "allow"]
        rejected_keywords = ["拒绝", "否决", "不同意", "rejected", "no", "deny", "disallow"]
        
        # 检查是否批准
        approved = False
        for kw in approved_keywords:
            if kw in response_lower:
                # 确保不是拒绝
                rejected = any(rk in response_lower for rk in rejected_keywords)
                if not rejected or response_lower.index(kw) < response_lower.index(next(rk for rk in rejected_keywords if rk in response_lower)):
                    approved = True
                break
        
        # 如果有选项，解析选项
        chosen_options = None
        if request.options:
            # 尝试提取选项编号
            for i, opt in enumerate(request.options, 1):
                if str(i) in response_text or opt.lower() in response_lower:
                    chosen_options = [opt]
                    break
        
        return InteractionResponse(
            request_id=request.request_id,
            approved=approved,
            answer=response_text,
            chosen_options=chosen_options,
            handled_by=self.agent_id,
        )