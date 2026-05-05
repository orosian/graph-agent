"""FastAPI application factory."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from graphagent.api.routes import router, set_executor, set_registry, set_interaction_manager
from graphagent.interaction.manager import InteractionManager
from graphagent.interaction.adapters.hermes import HermesAgentAdapter
from graphagent.events.bus import EventBus
from graphagent.executor.adapter import DirectExecutor
from graphagent.executor.langgraph_engine import LangGraphExecutor
from graphagent.push.adapters.feishu import FeishuAdapter
from graphagent.push.gateway import PushGateway
from graphagent.registry.store import GraphRegistry


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application lifespan manager."""
    # Startup
    registry = GraphRegistry()
    event_bus = EventBus()
    executor_adapter = DirectExecutor()
    push_gateway = PushGateway()
    interaction_manager = InteractionManager(event_bus=event_bus, push_gateway=push_gateway)
    hermes_adapter = HermesAgentAdapter(api_url="http://localhost:8080")
    interaction_manager.register_agent(hermes_adapter)
    executor = LangGraphExecutor(executor_adapter, event_bus, interaction_manager)

    # Register routes with shared instances
    set_registry(registry)
    set_executor(executor)
    set_interaction_manager(interaction_manager)

    # Store in app state for access
    app.state.registry = registry
    app.state.event_bus = event_bus
    app.state.executor = executor
    app.state.push_gateway = push_gateway

    # Optionally register Feishu adapter if webhook URL is configured
    feishu_webhook = None  # Could be loaded from environment
    if feishu_webhook:
        feishu_adapter = FeishuAdapter(webhook_url=feishu_webhook)
        push_gateway.register_adapter("feishu", feishu_adapter)

        # Subscribe push gateway to events
        event_bus.subscribe_all(push_gateway.push)

    yield

    # Shutdown
    pass


def create_app() -> FastAPI:
    """
    Create and configure the FastAPI application.

    Returns:
        Configured FastAPI application instance.
    """
    app = FastAPI(
        title="GraphAgent API",
        description="Graph-First AI Agent orchestration framework",
        version="0.1.0",
        lifespan=lifespan,
    )

    # Add CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include routers
    app.include_router(router)

    # Health check endpoint
    @app.get("/health")
    async def health_check() -> dict[str, str]:
        """Health check endpoint."""
        return {"status": "healthy"}

    return app


# Create app instance for uvicorn
app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
