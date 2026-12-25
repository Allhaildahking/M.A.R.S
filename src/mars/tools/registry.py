"""Tool registration, lookup, and permission enforcement.

Copyright (c) 2026 Destiny Growrich. All rights reserved.
Project: MARS (Multifunctional Autonomous Reasoning System)
Provenance marker: MARS-DG-2026
"""

import logging
from typing import Any

from .models import Tool, ToolPermission, ToolResult, ToolSpec

logger = logging.getLogger(__name__)


def _validate_value(value: Any, schema: dict[str, Any], path: str = "arguments") -> None:
    """Validate the JSON Schema subset used by registered MARS tools."""
    expected = schema.get("type")
    checks = {
        "object": lambda item: isinstance(item, dict),
        "array": lambda item: isinstance(item, list),
        "string": lambda item: isinstance(item, str),
        "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
        "number": lambda item: isinstance(item, (int, float)) and not isinstance(item, bool),
        "boolean": lambda item: isinstance(item, bool),
        "null": lambda item: item is None,
    }
    if expected in checks and not checks[expected](value):
        raise ValueError(f"{path} must be {expected}.")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{path} must be one of the allowed values.")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            raise ValueError(f"{path} is shorter than the allowed minimum.")
        if len(value) > schema.get("maxLength", float("inf")):
            raise ValueError(f"{path} exceeds the allowed maximum length.")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value < schema.get("minimum", float("-inf")):
            raise ValueError(f"{path} is below the allowed minimum.")
        if value > schema.get("maximum", float("inf")):
            raise ValueError(f"{path} exceeds the allowed maximum.")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            raise ValueError(f"{path} has too few items.")
        if len(value) > schema.get("maxItems", float("inf")):
            raise ValueError(f"{path} has too many items.")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                _validate_value(item, item_schema, f"{path}[{index}]")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                raise ValueError(f"{path}.{key} is required.")
        if schema.get("additionalProperties") is False and set(value) - set(properties):
            raise ValueError(f"{path} contains an unsupported field.")
        for key, item in value.items():
            child_schema = properties.get(key)
            if isinstance(child_schema, dict):
                _validate_value(item, child_schema, f"{path}.{key}")


class ToolRegistry:
    """Central registry for authorized MARS capabilities."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        name = tool.spec.name.strip()
        if not name:
            raise ValueError("Tool name cannot be empty.")
        if name in self._tools:
            raise ValueError(f"Tool already registered: {name}")
        self._tools[name] = tool

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError as error:
            raise KeyError(f"Unknown tool: {name}") from error

    def list_specs(self) -> list[ToolSpec]:
        return [tool.spec for tool in self._tools.values()]

    def execute(
        self,
        name: str,
        arguments: dict[str, object],
        *,
        allowed_permissions: set[ToolPermission] | None = None,
    ) -> ToolResult:
        tool = self._tools.get(name)
        if tool is None:
            # Model-requested tool names are untrusted input; report the problem
            # back to the reasoning loop instead of failing the whole request.
            return ToolResult(success=False, error=f"Unknown tool: {name}")
        try:
            _validate_value(arguments, tool.spec.input_schema)
        except (TypeError, ValueError) as error:
            return ToolResult(success=False, error=f"Invalid arguments for '{name}': {error}")
        required = tool.spec.permission
        allowed = allowed_permissions or set()
        if required not in allowed:
            return ToolResult(
                success=False,
                error=f"Permission denied for tool '{name}': {required.value}",
            )

        try:
            return tool.execute(arguments)
        except Exception as error:
            logger.error(
                "Tool execution failed (tool=%s, error_type=%s)",
                name,
                type(error).__name__,
            )
            return ToolResult(
                success=False,
                error=f"Tool '{name}' failed due to an internal error.",
            )
