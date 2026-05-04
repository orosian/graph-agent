"""Graph loader for YAML/JSON files."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from graphagent.core.models import Graph
from graphagent.core.exceptions import GraphValidationError


class GraphLoader:
    """
    Loads Graph objects from YAML or JSON files.

    Uses Pydantic for validation and parsing.
    """

    @classmethod
    def load(cls, file_path: str | Path) -> Graph:
        """
        Load a graph from a file.

        Args:
            file_path: Path to the graph YAML or JSON file.

        Returns:
            Loaded Graph object.

        Raises:
            GraphValidationError: If file cannot be loaded or parsed.
        """
        path = Path(file_path)

        if not path.exists():
            raise GraphValidationError(f"Graph file not found: {path}")

        try:
            with open(path, "r", encoding="utf-8") as f:
                if path.suffix in {".json", ".yaml", ".yml"}:
                    data = yaml.safe_load(f) if path.suffix != ".json" else None
                    if data is None:
                        import json
                        f.seek(0)
                        data = json.load(f)
                else:
                    # Default to YAML
                    data = yaml.safe_load(f)

            return Graph.model_validate(data)
        except Exception as e:
            raise GraphValidationError(f"Failed to load graph from {path}: {e}") from e

    @classmethod
    def loads(cls, content: str, format: str = "yaml") -> Graph:
        """
        Load a graph from a string.

        Args:
            content: YAML or JSON string content.
            format: Content format ('yaml' or 'json').

        Returns:
            Loaded Graph object.

        Raises:
            GraphValidationError: If content cannot be parsed.
        """
        try:
            if format == "json":
                import json
                data = json.loads(content)
            else:
                data = yaml.safe_load(content)

            return Graph.model_validate(data)
        except Exception as e:
            raise GraphValidationError(f"Failed to parse graph content: {e}") from e

    @classmethod
    def dumps(cls, graph: Graph, format: str = "yaml") -> str:
        """
        Serialize a graph to a string.

        Args:
            graph: Graph object to serialize.
            format: Output format ('yaml' or 'json').

        Returns:
            Serialized graph string.
        """
        data = graph.model_dump(mode="json")

        if format == "json":
            import json
            return json.dumps(data, indent=2)
        else:
            return yaml.dump(data, default_flow_style=False, sort_keys=False)
