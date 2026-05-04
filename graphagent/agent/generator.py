"""Graph generator for creating graphs from task descriptions."""

from __future__ import annotations

import logging
from typing import Any

from graphagent.core.models import AtomicNode, Edge, Graph, NodeType

logger = logging.getLogger(__name__)


class GraphGenerator:
    """
    Generates Graph YAML from task descriptions.

    Uses templates and/or LLM to generate graph definitions
    for various task types.
    """

    # Template graphs for common intents
    TEMPLATES: dict[str, dict[str, Any]] = {
        "code_development": {
            "name": "Code Development Graph",
            "description": "Graph for code development tasks",
            "nodes": [
                {
                    "id": "analyze",
                    "name": "Analyze Requirements",
                    "type": "atomic",
                    "executor": "direct",
                    "prompt": "Analyze the following code task: {input}",
                },
                {
                    "id": "implement",
                    "name": "Implement Code",
                    "type": "atomic",
                    "executor": "direct",
                    "prompt": "Implement the code based on analysis",
                },
                {
                    "id": "review",
                    "name": "Review Code",
                    "type": "atomic",
                    "executor": "direct",
                    "prompt": "Review the implemented code for quality",
                },
            ],
            "edges": [
                {"source": "analyze", "target": "implement"},
                {"source": "implement", "target": "review"},
            ],
        },
        "research": {
            "name": "Research Graph",
            "description": "Graph for research tasks",
            "nodes": [
                {
                    "id": "search",
                    "name": "Search Information",
                    "type": "atomic",
                    "executor": "direct",
                    "prompt": "Search for relevant information: {input}",
                },
                {
                    "id": "analyze",
                    "name": "Analyze Findings",
                    "type": "atomic",
                    "executor": "direct",
                    "prompt": "Analyze the search results",
                },
                {
                    "id": "synthesize",
                    "name": "Synthesize Report",
                    "type": "atomic",
                    "executor": "direct",
                    "prompt": "Create a synthesized report from analysis",
                },
            ],
            "edges": [
                {"source": "search", "target": "analyze"},
                {"source": "analyze", "target": "synthesize"},
            ],
        },
    }

    def __init__(self):
        """Initialize the graph generator."""
        pass

    async def generate(
        self,
        task_description: str,
        intent: str | None = None,
        **kwargs: Any,
    ) -> Graph | None:
        """
        Generate a graph from a task description.

        Args:
            task_description: Natural language description of the task.
            intent: Optional intent hint to use specific template.
            **kwargs: Additional parameters for generation.

        Returns:
            Generated Graph object, or None if generation fails.
        """
        logger.info(f"Generating graph for task: {task_description[:100]}...")

        # Use template if intent matches
        if intent and intent in self.TEMPLATES:
            return self._generate_from_template(intent, task_description)

        # Try to infer intent and use template
        inferred_intent = self._infer_intent(task_description)
        if inferred_intent in self.TEMPLATES:
            return self._generate_from_template(inferred_intent, task_description)

        # Generate generic graph
        return self._generate_generic(task_description)

    def _infer_intent(self, task_description: str) -> str | None:
        """Infer intent from task description."""
        task_lower = task_description.lower()

        if any(kw in task_lower for kw in ["code", "implement", "function", "class"]):
            return "code_development"
        elif any(kw in task_lower for kw in ["research", "search", "find", "analyze"]):
            return "research"

        return None

    def _generate_from_template(
        self,
        template_name: str,
        task_description: str,
    ) -> Graph:
        """Generate a graph from a template."""
        template = self.TEMPLATES[template_name]

        # Create nodes
        nodes = []
        for node_spec in template["nodes"]:
            node = AtomicNode(
                id=node_spec["id"],
                name=node_spec["name"],
                node_type=NodeType.ATOMIC,
                executor=node_spec.get("executor", "direct"),
                prompt=node_spec.get("prompt", "").format(input=task_description),
            )
            nodes.append(node)

        # Create edges
        edges = []
        for edge_spec in template["edges"]:
            edge = Edge(
                source=edge_spec["source"],
                target=edge_spec["target"],
            )
            edges.append(edge)

        # Create graph
        graph = Graph(
            id=f"generated-{template_name}-{hash(task_description) % 10000}",
            name=template["name"],
            description=template["description"],
            entry_node=nodes[0].id if nodes else "",
            nodes=nodes,
            edges=edges,
        )

        return graph

    def _generate_generic(self, task_description: str) -> Graph:
        """Generate a generic single-node graph."""
        node = AtomicNode(
            id="task",
            name="Execute Task",
            node_type=NodeType.ATOMIC,
            executor="direct",
            prompt=task_description,
        )

        graph = Graph(
            id=f"generated-generic-{hash(task_description) % 10000}",
            name="Generated Task Graph",
            description="Auto-generated graph for the task",
            entry_node="task",
            nodes=[node],
            edges=[],
        )

        return graph

    def dump_yaml(self, graph: Graph) -> str:
        """
        Dump a graph to YAML format.

        Args:
            graph: Graph to serialize.

        Returns:
            YAML string representation.
        """
        from graphagent.compiler.loader import GraphLoader

        return GraphLoader.dumps(graph, format="yaml")
