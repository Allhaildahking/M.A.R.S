from dataclasses import dataclass

import pytest

from mars.tools import ToolPermission, ToolRegistry, ToolResult, ToolSpec


@dataclass
class EchoTool:
    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="echo",
            description="Echo text back to MARS.",
            permission=ToolPermission.READ,
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}},
        )

    def execute(self, arguments: dict[str, object]) -> ToolResult:
        return ToolResult(success=True, output=arguments["text"])


def test_tool_can_be_registered_and_retrieved() -> None:
    registry = ToolRegistry()
    tool = EchoTool()
    registry.register(tool)
    assert registry.get("echo") is tool
    assert registry.list_specs() == [tool.spec]


def test_duplicate_tool_names_are_rejected() -> None:
    registry = ToolRegistry()
    registry.register(EchoTool())
    with pytest.raises(ValueError, match="Tool already registered: echo"):
        registry.register(EchoTool())


def test_unknown_tool_is_rejected() -> None:
    with pytest.raises(KeyError, match="Unknown tool: missing"):
        ToolRegistry().get("missing")


def test_executing_unknown_tool_returns_error_result() -> None:
    result = ToolRegistry().execute(
        "missing", {}, allowed_permissions={ToolPermission.READ}
    )
    assert result.success is False
    assert result.error == "Unknown tool: missing"


def test_permission_is_required_before_execution() -> None:
    registry = ToolRegistry()
    registry.register(EchoTool())
    result = registry.execute("echo", {"text": "hello"})
    assert result.success is False
    assert "Permission denied" in (result.error or "")


def test_authorized_tool_executes() -> None:
    registry = ToolRegistry()
    registry.register(EchoTool())
    result = registry.execute(
        "echo",
        {"text": "hello"},
        allowed_permissions={ToolPermission.READ},
    )
    assert result == ToolResult(success=True, output="hello")



def test_tool_arguments_are_validated_before_execution() -> None:
    registry = ToolRegistry()
    registry.register(EchoTool())

    result = registry.execute(
        "echo",
        {"text": 123},
        allowed_permissions={ToolPermission.READ},
    )

    assert result.success is False
    assert "arguments.text must be string" in (result.error or "")


@dataclass
class ExplodingTool:
    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="explode",
            description="Raises an internal exception.",
            permission=ToolPermission.READ,
            input_schema={"type": "object"},
        )

    def execute(self, arguments: dict[str, object]) -> ToolResult:
        raise RuntimeError("private database path must not leak")


def test_tool_failures_do_not_leak_internal_exception_messages(caplog) -> None:
    registry = ToolRegistry()
    registry.register(ExplodingTool())

    result = registry.execute(
        "explode",
        {},
        allowed_permissions={ToolPermission.READ},
    )

    assert result.success is False
    assert result.error == "Tool 'explode' failed due to an internal error."
    assert "RuntimeError" in caplog.text
    assert "private database path must not leak" not in caplog.text
