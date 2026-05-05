"""执行状态查询模块"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from graphagent.executor.context import ExecutionContext

class Status(Enum):
    """执行状态枚举"""
    PENDING = "pending"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    TERMINATED = "terminated"

@dataclass
class Progress:
    """执行进度"""
    total_nodes: int = 0
    completed_nodes: int = 0
    failed_nodes: int = 0
    current_node: str = ""
    percentage: float = 0.0
    elapsed_time: timedelta = field(default_factory=timedelta)
    estimated_remaining: timedelta | None = None

@dataclass
class ExecutionStatusInfo:
    """执行状态信息"""
    execution_id: str
    graph_name: str
    status: Status
    current_node: str | None
    progress: Progress
    started_at: datetime
    updated_at: datetime | None = None
    error: str | None = None

class StatusQuerier:
    """
    执行状态查询器。
    
    提供执行状态查询接口，支持：
    - 单个执行的状态查询
    - 执行列表查询
    - 历史事件分页查询
    """
    
    def __init__(self, executor: Any | None = None):
        """
        初始化状态查询器。
        
        Args:
            executor: 可选的执行器实例，用于直接查询执行状态
        """
        self._executor = executor
    
    def get_status(self, execution_id: str) -> ExecutionStatusInfo | None:
        """
        获取单个执行的状态。
        
        Args:
            execution_id: 执行 ID
            
        Returns:
            ExecutionStatusInfo 如果找到，None 如果不存在
        """
        if self._executor is None:
            return None
        
        import asyncio
        context = asyncio.get_event_loop().run_until_complete(
            self._executor.get_status(execution_id)
        )
        
        if context is None:
            return None
        
        return self._context_to_status(context)
    
    def _context_to_status(self, context: ExecutionContext) -> ExecutionStatusInfo:
        """将 ExecutionContext 转换为 ExecutionStatusInfo"""
        # 计算进度
        total_nodes = len(context.node_results)
        completed_nodes = sum(
            1 for r in context.node_results.values() 
            if isinstance(r, dict) and r.get("status") == "completed"
        )
        failed_nodes = sum(
            1 for r in context.node_results.values() 
            if isinstance(r, dict) and r.get("status") in ("failed", "skipped")
        )
        
        elapsed = timedelta()
        if context.started_at:
            elapsed = datetime.now() - context.started_at
        
        percentage = (completed_nodes / total_nodes * 100) if total_nodes > 0 else 0.0
        
        progress = Progress(
            total_nodes=total_nodes,
            completed_nodes=completed_nodes,
            failed_nodes=failed_nodes,
            current_node=context.current_node or "",
            percentage=percentage,
            elapsed_time=elapsed,
        )
        
        return ExecutionStatusInfo(
            execution_id=context.execution_id,
            graph_name=context.graph_id,
            status=Status(context.status.value) if hasattr(context.status, 'value') else Status.PENDING,
            current_node=context.current_node,
            progress=progress,
            started_at=context.started_at or datetime.now(),
            updated_at=context.completed_at,
            error=context.error,
        )
    
    def list_executions(
        self,
        status_filter: Status | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ExecutionStatusInfo]:
        """
        列出执行记录。
        
        Args:
            status_filter: 可选的状态过滤
            limit: 返回数量限制
            offset: 分页偏移
            
        Returns:
            ExecutionStatusInfo 列表
        """
        if self._executor is None:
            return []
        
        # 获取所有执行上下文
        executions = []
        for execution_id, context in self._executor._executions.items():
            status_info = self._context_to_status(context)
            
            if status_filter and status_info.status != status_filter:
                continue
            
            executions.append(status_info)
        
        # 按开始时间排序（最新的在前）
        executions.sort(key=lambda x: x.started_at, reverse=True)
        
        return executions[offset:offset + limit]