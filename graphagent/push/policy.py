"""推送策略控制模块"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time, datetime, timedelta
from typing import Any

from graphagent.events.models import ExecutionEvent


@dataclass
class PushPolicy:
    """
    推送策略配置。
    
    控制推送频率、静默时段、事件筛选等。
    """
    # 频率控制
    rate_limit: int = 10          # 每分钟最多推送次数
    batch_interval: int = 60       # 批处理间隔（秒）
    
    # 静默时段
    silent_hours: list[tuple[time, time]] = field(default_factory=list)
    # 格式：[(start_time, end_time), ...]
    # 例如：[(time(22, 0), time(8, 0))] 表示晚上 10 点到早上 8 点静默
    
    # 事件筛选
    event_types_filter: list[str] | None = None  # None 表示接收所有事件
    exclude_event_types: list[str] = field(default_factory=lambda: ["heartbeat", "ping"])
    
    # 执行 ID 过滤
    execution_ids_filter: list[str] | None = None  # None 表示所有执行
    
    # 节点过滤
    node_ids_filter: list[str] | None = None  # None 表示所有节点
    exclude_node_ids: list[str] = field(default_factory=lambda: ["_internal", "_system"])
    
    # 去重
    enable_deduplication: bool = True
    deduplication_window_seconds: int = 300  # 5分钟内相同事件去重
    
    def is_silenced(self, dt: datetime | None = None) -> bool:
        """
        检查当前是否处于静默时段。
        
        Args:
            dt: 要检查的时间，默认为当前时间
            
        Returns:
            True 如果处于静默时段
        """
        dt = dt or datetime.now()
        current_time = dt.time()
        
        for start, end in self.silent_hours:
            if start <= end:
                # 同一天内的静默时段，如 9:00-17:00
                if start <= current_time <= end:
                    return True
            else:
                # 跨天的静默时段，如 22:00-08:00
                if current_time >= start or current_time <= end:
                    return True
        
        return False
    
    def should_push(self, event: ExecutionEvent) -> bool:
        """
        判断事件是否应该推送。
        
        Args:
            event: 要检查的事件
            
        Returns:
            True 如果应该推送
        """
        # 检查静默时段
        if self.is_silenced(event.timestamp):
            return False
        
        # 检查事件类型白名单
        if self.event_types_filter is not None:
            if event.event_type not in self.event_types_filter:
                return False
        
        # 检查事件类型黑名单
        if event.event_type in self.exclude_event_types:
            return False
        
        # 检查执行 ID 白名单
        if self.execution_ids_filter is not None:
            if event.execution_id not in self.execution_ids_filter:
                return False
        
        # 检查节点 ID 白名单
        if self.node_ids_filter is not None:
            if event.node_id and event.node_id not in self.node_ids_filter:
                return False
        
        # 检查节点 ID 黑名单
        if event.node_id and event.node_id in self.exclude_node_ids:
            return False
        
        return True
    
    def get_dedup_key(self, event: ExecutionEvent) -> str:
        """
        获取去重的键。
        
        Args:
            event: 事件
            
        Returns:
            去重键字符串
        """
        return f"{event.execution_id}:{event.event_type}:{event.node_id}"


class RateLimiter:
    """速率限制器"""
    
    def __init__(self, max_per_minute: int = 10):
        """
        初始化速率限制器。
        
        Args:
            max_per_minute: 每分钟最大推送数
        """
        self.max_per_minute = max_per_minute
        self._timestamps: list[datetime] = []
    
    def is_allowed(self, dt: datetime | None = None) -> bool:
        """
        检查当前是否允许推送。
        
        Args:
            dt: 要检查的时间，默认为当前时间
            
        Returns:
            True 如果允许推送
        """
        dt = dt or datetime.now()
        
        # 清理超过1分钟的记录
        cutoff = dt - timedelta(minutes=1)
        self._timestamps = [ts for ts in self._timestamps if ts > cutoff]
        
        # 检查是否超过限制
        return len(self._timestamps) < self.max_per_minute
    
    def record(self, dt: datetime | None = None) -> None:
        """
        记录一次推送。
        
        Args:
            dt: 推送时间，默认为当前时间
        """
        dt = dt or datetime.now()
        self._timestamps.append(dt)
    
    def reset(self) -> None:
        """重置速率限制器"""
        self._timestamps.clear()


class PushPolicyEngine:
    """推送策略引擎"""
    
    def __init__(self, policy: PushPolicy | None = None):
        """
        初始化推送策略引擎。
        
        Args:
            policy: 推送策略配置
        """
        self.policy = policy or PushPolicy()
        self.rate_limiter = RateLimiter(self.policy.rate_limit)
        self._recent_events: dict[str, datetime] = {}  # dedup_key -> timestamp
    
    def should_push(self, event: ExecutionEvent) -> bool:
        """
        判断事件是否应该推送（综合所有策略）。
        
        Args:
            event: 要检查的事件
            
        Returns:
            True 如果应该推送
        """
        # 1. 检查基础策略
        if not self.policy.should_push(event):
            return False
        
        # 2. 检查速率限制
        if not self.rate_limiter.is_allowed(event.timestamp):
            return False
        
        # 3. 检查去重
        if self.policy.enable_deduplication:
            dedup_key = self.policy.get_dedup_key(event)
            now = event.timestamp
            
            if dedup_key in self._recent_events:
                last_time = self._recent_events[dedup_key]
                if (now - last_time).total_seconds() < self.policy.deduplication_window_seconds:
                    return False
            
            self._recent_events[dedup_key] = now
        
        return True
    
    def record_push(self, event: ExecutionEvent) -> None:
        """
        记录一次推送。
        
        Args:
            event: 已推送的事件
        """
        self.rate_limiter.record(event.timestamp)
        
        # 清理过期的去重记录
        if self.policy.enable_deduplication:
            dedup_key = self.policy.get_dedup_key(event)
            self._recent_events[dedup_key] = event.timestamp
    
    def cleanup_expired(self) -> None:
        """清理过期的去重记录"""
        cutoff = datetime.now() - timedelta(seconds=self.policy.deduplication_window_seconds)
        self._recent_events = {
            k: v for k, v in self._recent_events.items()
            if v > cutoff
        }