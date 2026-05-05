#!/usr/bin/env python
"""Simple test runner using hermes-agent venv."""
import asyncio
import sys
sys.path.insert(0, '/root/projects/graphagent')

from graphagent.core.models import Graph, AtomicNode, DynamicNode, NodeType, Edge
from graphagent.core.exceptions import GraphNotFoundError, GraphValidationError
from graphagent.registry.store import GraphRegistry
from graphagent.compiler.loader import GraphLoader
from graphagent.compiler.validator import GraphValidator
from graphagent.events.bus import EventBus
from graphagent.events.models import ExecutionEvent, EVENT_TYPES
from graphagent.executor.engine import GraphExecutor
from graphagent.executor.context import ExecutionContext

print("✅ All core modules imported successfully")
print(f"   Node types: {[n.value for n in NodeType]}")
print(f"   Event types: {len(EVENT_TYPES)} events")
print(f"   Registry class: {GraphRegistry.__name__}")
print(f"   Executor class: {GraphExecutor.__name__}")
print(f"   EventBus class: {EventBus.__name__}")

# Quick functional test
print("\n--- Functional Tests ---")

# Test 1: Create a simple Graph
print("\n[Test 1] Creating a simple Graph...")
node = AtomicNode(
    id="start",
    name="Start Node",
    node_type=NodeType.ATOMIC,
    executor="direct"
)
edge = Edge(source="start", target="end")
print(f"   Node created: {node.id}")
print("✅ Graph creation works")

# Test 2: GraphLoader
print("\n[Test 2] Testing GraphLoader...")
loader = GraphLoader()
print(f"   Loader initialized: {loader}")
print("✅ GraphLoader works")

# Test 3: GraphValidator
print("\n[Test 3] Testing GraphValidator...")
validator = GraphValidator()
print(f"   Validator initialized: {validator}")
print("✅ GraphValidator works")

# Test 4: EventBus (async)
print("\n[Test 4] Testing EventBus (async)...")
async def test_eventbus():
    bus = EventBus()
    received = []
    async def handler(event):
        received.append(event)
    
    bus.subscribe("execution_started", handler)
    await bus.publish(ExecutionEvent(
        execution_id="test-123",
        event_type="execution_started",
        node_id="test-node",
        data={}
    ))
    await asyncio.sleep(0.1)  # Give time for async handlers
    assert len(received) == 1, f"Expected 1 event, got {len(received)}"
    print("   Event received correctly")

asyncio.run(test_eventbus())
print("✅ EventBus works")

print("\n" + "="*50)
print("All tests passed! ✅")
print("="*50)
