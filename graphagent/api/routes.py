"""FastAPI routes for GraphAgent API."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from graphagent.core.exceptions import GraphNotFoundError, GraphValidationError
from graphagent.core.models import Graph
from graphagent.executor.context import ExecutionContext
from graphagent.interaction.manager import InteractionManager
from graphagent.interaction.models import InteractionResponse
from graphagent.registry.store import GraphRegistry

# Create router
router = APIRouter(prefix="/api/v1", tags=["graphs", "execution"])

# Global registry instance (will be set via dependency)
_registry: GraphRegistry | None = None
_executor: Any = None  # Will be set via dependency
_interaction_manager: InteractionManager | None = None  # Will be set via dependency


def set_interaction_manager(manager: InteractionManager) -> None:
    """Set the global interaction manager instance."""
    global _interaction_manager
    _interaction_manager = manager


def get_interaction_manager() -> InteractionManager:
    """Get the global interaction manager instance."""
    if _interaction_manager is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Interaction manager not initialized",
        )
    return _interaction_manager


def set_registry(registry: GraphRegistry) -> None:
    """Set the global registry instance."""
    global _registry
    _registry = registry


def set_executor(executor: Any) -> None:
    """Set the global executor instance."""
    global _executor
    _executor = executor


# Request/Response Models
class GraphSaveRequest(BaseModel):
    """Request model for saving a graph."""
    graph: Graph


class GraphSaveResponse(BaseModel):
    """Response model for saving a graph."""
    id: str
    name: str
    message: str


class ExecutionStartRequest(BaseModel):
    """Request model for starting execution."""
    graph_id: str
    initial_state: dict[str, Any] | None = None


class ExecutionStartResponse(BaseModel):
    """Response model for starting execution."""
    execution_id: str
    status: str


class ExecutionStatusResponse(BaseModel):
    """Response model for execution status."""
    execution_id: str
    graph_id: str
    status: str
    current_node: str | None = None
    node_results: dict[str, Any] = {}
    history: list[dict[str, Any]] = []
    error: str | None = None
    started_at: str | None = None
    completed_at: str | None = None


@router.post("/graphs", response_model=GraphSaveResponse, status_code=status.HTTP_201_CREATED)
async def save_graph(request: GraphSaveRequest) -> GraphSaveResponse:
    """
    Save a graph to the registry.

    Creates or updates a graph definition.
    """
    if _registry is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Registry not initialized",
        )

    try:
        graph = _registry.save(request.graph)
        return GraphSaveResponse(
            id=graph.id,
            name=graph.name,
            message=f"Graph '{graph.name}' saved successfully",
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.get("/graphs/{graph_id}", response_model=Graph)
async def get_graph(graph_id: str) -> Graph:
    """
    Load a graph from the registry by ID.

    Args:
        graph_id: The ID of the graph to load.
    """
    if _registry is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Registry not initialized",
        )

    try:
        return _registry.load(graph_id)
    except GraphNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Graph with ID '{graph_id}' not found",
        )


@router.put("/graphs/{graph_id}", response_model=Graph)
async def update_graph(graph_id: str, request: GraphSaveRequest) -> Graph:
    """
    Update an existing graph in the registry.

    Args:
        graph_id: The ID of the graph to update.
        request: The updated graph data.
    """
    if _registry is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Registry not initialized",
        )

    try:
        # Verify the graph exists first
        _registry.load(graph_id)
    except GraphNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Graph with ID '{graph_id}' not found",
        )

    try:
        # Update the graph (the graph_id in URL takes precedence)
        graph = request.graph
        graph.id = graph_id
        return _registry.save(graph)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.delete("/graphs/{graph_id}", status_code=status.HTTP_200_OK)
async def delete_graph(graph_id: str) -> dict[str, Any]:
    """
    Delete a graph from the registry.

    Args:
        graph_id: The ID of the graph to delete.
    """
    if _registry is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Registry not initialized",
        )

    try:
        success = _registry.delete(graph_id)
        if success:
            return {"id": graph_id, "message": f"Graph with ID '{graph_id}' deleted successfully"}
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Failed to delete graph with ID '{graph_id}'",
            )
    except GraphNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Graph with ID '{graph_id}' not found",
        )


@router.get("/graphs", response_model=list[Graph])
async def list_graphs(node_type: str | None = None) -> list[Graph]:
    """
    List all graphs in the registry.

    Args:
        node_type: Optional filter by node type.
    """
    if _registry is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Registry not initialized",
        )

    return _registry.list(node_type=node_type)


@router.post("/execute", response_model=ExecutionStartResponse, status_code=status.HTTP_202_ACCEPTED)
async def start_execution(request: ExecutionStartRequest) -> ExecutionStartResponse:
    """
    Start execution of a graph.

    Args:
        graph_id: ID of the graph to execute.
        initial_state: Optional initial state values.
    """
    if _registry is None or _executor is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Executor not initialized",
        )

    try:
        # Load the graph
        graph = _registry.load(request.graph_id)

        # Start execution
        execution_id = await _executor.execute(
            graph=graph,
            initial_state=request.initial_state,
        )

        return ExecutionStartResponse(
            execution_id=execution_id,
            status="started",
        )
    except GraphNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Graph with ID '{request.graph_id}' not found",
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.get("/execute/{execution_id}/status", response_model=ExecutionStatusResponse)
async def get_execution_status(execution_id: str) -> ExecutionStatusResponse:
    """
    Get the current status of an execution.

    Args:
        execution_id: ID of the execution to query.
    """
    if _executor is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Executor not initialized",
        )

    context = await _executor.get_status(execution_id)

    if context is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution with ID '{execution_id}' not found",
        )

    return ExecutionStatusResponse(
        execution_id=context.execution_id,
        graph_id=context.graph_id,
        status=context.status.value,
        current_node=context.current_node,
        node_results=context.node_results,
        history=context.history,
        error=context.error,
        started_at=context.started_at.isoformat() if context.started_at else None,
        completed_at=context.completed_at.isoformat() if context.completed_at else None,
    )


@router.post("/execute/{execution_id}/pause", status_code=status.HTTP_200_OK)
async def pause_execution(execution_id: str) -> dict[str, Any]:
    """Pause a running execution."""
    if _executor is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Executor not initialized",
        )

    success = await _executor.pause(execution_id)

    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot pause execution '{execution_id}'. It may not be running or not found.",
        )

    return {"execution_id": execution_id, "status": "paused"}


@router.post("/execute/{execution_id}/resume", status_code=status.HTTP_200_OK)
async def resume_execution(execution_id: str) -> dict[str, Any]:
    """Resume a paused execution."""
    if _executor is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Executor not initialized",
        )

    success = await _executor.resume(execution_id)

    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot resume execution '{execution_id}'. It may not be paused or not found.",
        )

    return {"execution_id": execution_id, "status": "resumed"}


@router.post("/execute/{execution_id}/terminate", status_code=status.HTTP_200_OK)
async def terminate_execution(execution_id: str) -> dict[str, Any]:
    """Terminate a running or paused execution."""
    if _executor is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Executor not initialized",
        )

    success = await _executor.terminate(execution_id)

    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot terminate execution '{execution_id}'. It may already be terminated or not found.",
        )

    return {"execution_id": execution_id, "status": "terminated"}


# ============ Interaction Routes ============

@router.get("/interactions/pending")
async def list_pending_interactions(
    target: str | None = None,
    limit: int = 20,
) -> list[dict]:
    """列出待处理的交互请求"""
    manager = get_interaction_manager()
    requests = manager.get_pending_interactions(target=target, limit=limit)
    return [asdict(r) for r in requests]


@router.get("/interactions/history")
async def get_interaction_history(
    execution_id: str | None = None,
    limit: int = 100,
) -> list[dict]:
    """获取交互历史"""
    manager = get_interaction_manager()
    history = manager.get_interaction_history(execution_id=execution_id, limit=limit)
    return [asdict(r) for r in history]


@router.post("/interactions/{request_id}/respond")
async def respond_to_interaction(
    request_id: str,
    response: InteractionResponse,
) -> dict:
    """响应一个交互请求"""
    manager = get_interaction_manager()
    
    # 确保 request_id 匹配
    response.request_id = request_id
    
    success = await manager.submit_response(response)
    
    if success:
        return {"status": "ok", "request_id": request_id}
    else:
        raise HTTPException(
            status_code=404,
            detail=f"Interaction request {request_id} not found or already responded"
        )
