"""Tool registration, lookup, and permission enforcement.

Copyright (c) 2026 Destiny Growrich. All rights reserved.
Project: MARS (Multifunctional Autonomous Reasoning System)
Provenance marker: MARS-DG-2026
"""

from jsonschema import Draft202012Validator, ValidationError

from .models import Tool, ToolPermission, ToolResult, ToolSpec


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
        Draft202012Validator.check_schema(tool.spec.input_schema)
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
        required = tool.spec.permission
        allowed = allowed_permissions if allowed_permissions is not None else set()
        if required not in allowed:
            return ToolResult(
                success=False,
                error=f"Permission denied for tool '{name}': {required.value}",
            )

        if not isinstance(arguments, dict):
            return ToolResult(success=False, error=f"Invalid arguments for tool '{name}'.")
        try:
            Draft202012Validator(tool.spec.input_schema).validate(arguments)
        except ValidationError:
            return ToolResult(success=False, error=f"Invalid arguments for tool '{name}'.")
        try:
            return tool.execute(arguments)
        except Exception as error:
            return ToolResult(
                success=False,
                error=f"Tool '{name}' failed: {error}",
            )
