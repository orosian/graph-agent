"""Event bus for pub/sub messaging."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Awaitable, Callable

from graphagent.events.models import ExecutionEvent


# Type for event handlers
EventHandler = Callable[[ExecutionEvent], Awaitable[None]]


class EventBus:
    """
    In-memory pub/sub event bus.

    Implements the Observer pattern for execution events.
    Allows components to subscribe to specific event types.
    """

    def __init__(self):
        """Initialize the event bus."""
        self._subscribers: dict[str, list[EventHandler]] = defaultdict(list)
        self._global_handlers: list[EventHandler] = []
        self._lock = asyncio.Lock()

    def subscribe(
        self,
        event_type: str,
        handler: EventHandler,
    ) -> None:
        """
        Subscribe to a specific event type.

        Args:
            event_type: Type of event to subscribe to.
            handler: Async callback function to handle the event.
        """
        self._subscribers[event_type].append(handler)

    def subscribe_all(self, handler: EventHandler) -> None:
        """
        Subscribe to all events.

        Args:
            handler: Async callback function to handle any event.
        """
        self._global_handlers.append(handler)

    def unsubscribe(
        self,
        event_type: str,
        handler: EventHandler,
    ) -> None:
        """
        Unsubscribe from an event type.

        Args:
            event_type: Type of event to unsubscribe from.
            handler: Handler to remove.
        """
        if event_type in self._subscribers:
            self._subscribers[event_type] = [
                h for h in self._subscribers[event_type] if h != handler
            ]

    def unsubscribe_all(self, handler: EventHandler) -> None:
        """
        Unsubscribe from all events.

        Args:
            handler: Handler to remove from all subscriptions.
        """
        self._global_handlers = [h for h in self._global_handlers if h != handler]
        for event_type in self._subscribers:
            self._subscribers[event_type] = [
                h for h in self._subscribers[event_type] if h != handler
            ]

    async def publish(self, event: ExecutionEvent) -> None:
        """
        Publish an event to all subscribers.

        Args:
            event: The event to publish.
        """
        async with self._lock:
            # Call type-specific handlers
            handlers = self._subscribers.get(event.event_type, []).copy()

        # Call global handlers
        handlers.extend(self._global_handlers)

        # Execute all handlers concurrently
        if handlers:
            await asyncio.gather(
                *[handler(event) for handler in handlers],
                return_exceptions=True,
            )

    def clear(self) -> None:
        """Clear all subscriptions."""
        self._subscribers.clear()
        self._global_handlers.clear()
