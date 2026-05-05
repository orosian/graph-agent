"""指标采集模块"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

class MetricsCollector:
    """
    指标采集器。
    
    采集以下指标：
    - node_execution_time: 节点执行耗时
    - graph_total_time: Graph 总执行时长
    - node_success_rate: 节点成功率/失败率
    - parallel_node_count: 并行节点数量统计
    """
    
    def __init__(self):
        """初始化指标采集器"""
        # 节点执行时间记录
        self._node_timings: dict[str, list[float]] = defaultdict(list)  # node_id -> [timing_ms...]
        
        # Graph 执行时间记录
        self._graph_timings: dict[str, float] = {}  # execution_id -> duration_ms
        
        # 节点成功/失败计数
        self._node_success: dict[str, int] = defaultdict(int)
        self._node_failures: dict[str, int] = defaultdict(int)
        
        # 并行节点统计
        self._parallel_counts: list[int] = []  # 每个时间点的并行节点数
        
        # 时间戳记录
        self._execution_starts: dict[str, datetime] = {}
    
    def record_node_start(self, execution_id: str, node_id: str) -> None:
        """记录节点开始执行"""
        key = f"{execution_id}:{node_id}"
        self._execution_starts[key] = datetime.now()
    
    def record_node_end(
        self,
        execution_id: str,
        node_id: str,
        success: bool = True,
    ) -> None:
        """记录节点执行结束"""
        key = f"{execution_id}:{node_id}"
        start_time = self._execution_starts.pop(key, None)
        
        if start_time:
            duration_ms = (datetime.now() - start_time).total_seconds() * 1000
            self._node_timings[node_id].append(duration_ms)
        
        if success:
            self._node_success[node_id] += 1
        else:
            self._node_failures[node_id] += 1
    
    def record_graph_end(self, execution_id: str) -> None:
        """记录 Graph 执行结束"""
        start_time = self._execution_starts.pop(execution_id, None)
        if start_time:
            duration_ms = (datetime.now() - start_time).total_seconds() * 1000
            self._graph_timings[execution_id] = duration_ms
    
    def record_parallel_count(self, count: int) -> None:
        """记录并行节点数量"""
        self._parallel_counts.append(count)
    
    def get_node_timing_stats(self, node_id: str) -> dict[str, float]:
        """获取节点执行时间统计"""
        timings = self._node_timings.get(node_id, [])
        if not timings:
            return {"count": 0, "avg_ms": 0, "min_ms": 0, "max_ms": 0}
        
        return {
            "count": len(timings),
            "avg_ms": sum(timings) / len(timings),
            "min_ms": min(timings),
            "max_ms": max(timings),
            "total_ms": sum(timings),
        }
    
    def get_node_success_rate(self, node_id: str) -> float:
        """获取节点成功率"""
        success = self._node_success.get(node_id, 0)
        failures = self._node_failures.get(node_id, 0)
        total = success + failures
        return (success / total * 100) if total > 0 else 0.0
    
    def get_graph_timing_stats(self) -> dict[str, float]:
        """获取 Graph 执行时间统计"""
        timings = list(self._graph_timings.values())
        if not timings:
            return {"count": 0, "avg_ms": 0, "min_ms": 0, "max_ms": 0}
        
        return {
            "count": len(timings),
            "avg_ms": sum(timings) / len(timings),
            "min_ms": min(timings),
            "max_ms": max(timings),
            "total_ms": sum(timings),
        }
    
    def get_parallel_stats(self) -> dict[str, Any]:
        """获取并行节点统计"""
        if not self._parallel_counts:
            return {"avg": 0, "max": 0, "min": 0}
        
        return {
            "avg": sum(self._parallel_counts) / len(self._parallel_counts),
            "max": max(self._parallel_counts),
            "min": min(self._parallel_counts),
            "samples": len(self._parallel_counts),
        }
    
    def to_prometheus_format(self) -> str:
        """
        导出 Prometheus 格式的指标。
        
        Returns:
            Prometheus 文本格式的指标数据
        """
        lines = []
        
        # 节点执行时间
        for node_id, timings in self._node_timings.items():
            if timings:
                avg_ms = sum(timings) / len(timings)
                lines.append(f'graphagent_node_execution_time_seconds{{node_id="{node_id}"}} {avg_ms / 1000}')
                lines.append(f'graphagent_node_execution_count{{node_id="{node_id}"}} {len(timings)}')
        
        # 节点成功率
        for node_id in self._node_success:
            rate = self.get_node_success_rate(node_id)
            lines.append(f'graphagent_node_success_rate{{node_id="{node_id}"}} {rate}')
        
        # Graph 执行时间
        for execution_id, duration_ms in self._graph_timings.items():
            lines.append(f'graphagent_graph_execution_time_seconds{{execution_id="{execution_id}"}} {duration_ms / 1000}')
        
        # 并行节点统计
        pstats = self.get_parallel_stats()
        lines.append(f'graphagent_parallel_nodes_avg {pstats["avg"]}')
        lines.append(f'graphagent_parallel_nodes_max {pstats["max"]}')
        
        return "\n".join(lines) + "\n"
    
    def reset(self) -> None:
        """重置所有指标"""
        self._node_timings.clear()
        self._graph_timings.clear()
        self._node_success.clear()
        self._node_failures.clear()
        self._parallel_counts.clear()
        self._execution_starts.clear()