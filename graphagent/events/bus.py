"""Event bus for pub/sub messaging."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import defaultdict
from dataclasses import dataclass
from typing import Awaitable, Callable

from graphagent.events.models import ExecutionEvent


logger = logging.getLogger(__name__)

# Type for event handlers
EventHandler = Callable[[ExecutionEvent], Awaitable[None]]


@dataclass
class Subscription:
    """Represents a subscription to the event bus."""

    subscription_id: str
    handler: EventHandler
    event_types: list[str]
    execution_ids: list[str] | None  # None means all executions


class EventBus:
    """
    In-memory pub/sub event bus.

    Implements the Observer pattern for execution events.
    Allows components to subscribe to specific event types and execution IDs.
    """

    def __init__(self):
        """Initialize the event bus."""
        self._subscriptions: dict[str, Subscription] = {}
        self._event_type_to_ids: dict[str, set[str]] = defaultdict(set)
        self._global_subscription_ids: set[str] = set()
        self._lock = asyncio.Lock()

    def subscribe(
        self,
        handler: EventHandler,
        event_types: list[str] | None = None,
        execution_ids: list[str] | None = None,
    ) -> str:
        """
        Subscribe to events.

        Args:
            handler: Async callback function to handle the event.
            event_types: List of event types to subscribe to. None subscribes to all event types.
            execution_ids: List of execution IDs to filter. None means all executions.

        Returns:
            subscription_id: Unique identifier for this subscription.
        """
        subscription_id = str(uuid.uuid4())

        subscription = Subscription(
            subscription_id=subscription_id,
            handler=handler,
            event_types=event_types if event_types else [],
            execution_ids=execution_ids,
        )

        self._subscriptions[subscription_id] = subscription

        if event_types:
            for event_type in event_types:
                self._event_type_to_ids[event_type].add(subscription_id)
        else:
            # None event_types means subscribe to all events
            self._global_subscription_ids.add(subscription_id)

        logger.debug(
            f"Subscribed handler to event_types={event_types}, "
            f"execution_ids={execution_ids}, subscription_id={subscription_id}"
        )

        return subscription_id

    def subscribe_all(self, handler: EventHandler) -> str:
        """
        Subscribe to all events (global handler).

        Args:
            handler: Async callback function to handle any event.

        Returns:
            subscription_id: Unique identifier for this subscription.
        """
        return self.subscribe(handler, event_types=None, execution_ids=None)

    def unsubscribe(self, subscription_id: str) -> None:
        """
        Unsubscribe by subscription ID.

        Args:
            subscription_id: ID of the subscription to remove.
        """
        subscription = self._subscriptions.pop(subscription_id, None)

        if subscription is None:
            logger.warning(f"Subscription {subscription_id} not found")
            return

        # Remove from event type index
        for event_type in subscription.event_types:
            self._event_type_to_ids[event_type].discard(subscription_id)

        # Remove from global handlers
        self._global_subscription_ids.discard(subscription_id)

        logger.debug(f"Unsubscribed subscription_id={subscription_id}")

    def unsubscribe_all(self, handler: EventHandler) -> None:
        """
        Unsubscribe from all events (legacy method for backward compatibility).

        Args:
            handler: Handler to remove from all subscriptions.
        """
        # Find all subscriptions with this handler
        subscription_ids_to_remove = [
            sid for sid, sub in self._subscriptions.items() if sub.handler == handler
        ]

        for sid in subscription_ids_to_remove:
            self.unsubscribe(sid)

    async def publish(self, event: ExecutionEvent) -> None:
        """
        Publish an event to all subscribers.

        Args:
            event: The event to publish.
        """
        async with self._lock:
            # Collect matching subscriptions
            subscription_ids: set[str] = set()

            # Add global subscriptions (subscribed to all event types)
            subscription_ids.update(self._global_subscription_ids)

            # Add event-type specific subscriptions
            if event.event_type in self._event_type_to_ids:
                subscription_ids.update(self._event_type_to_ids[event.event_type])

            # Filter by execution_ids if specified
            handlers: list[EventHandler] = []
            for sid in subscription_ids:
                sub = self._subscriptions.get(sid)
                if sub is None:
                    continue

                # Check execution_ids filter
                if sub.execution_ids is not None:
                    if event.execution_id not in sub.execution_ids:
                        continue

                handlers.append(sub.handler)

        # Execute all handlers concurrently
        if handlers:
            await asyncio.gather(
                *[handler(event) for handler in handlers],
                return_exceptions=True,
            )

    def clear(self) -> None:
        """Clear all subscriptions."""
        self._subscriptions.clear()
        self._event_type_to_ids.clear()
        self._global_subscription_ids.clear()
