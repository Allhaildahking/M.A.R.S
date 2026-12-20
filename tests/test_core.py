import json
from dataclasses import dataclass

from mars.core import Mars, Message
from mars.memory import MemoryManager, SQLiteMemoryStore
from mars.providers import EchoProvider
from mars.tools import (
    CreateTaskPlanTool,
    ModelTurn,
    ToolCall,
    ToolPermission,
    ToolResult,
    ToolSpec,
)
from mars.tools.research import WebResearchTool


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


class AgentProvider:
    def __init__(self, turns: list[ModelTurn]) -> None:
        self.turns = iter(turns)
        self.seen_messages: list[list[Message]] = []

    def generate(self, messages: list[Message]) -> str:
        return "fallback"

    def generate_turn(
        self,
        messages: list[Message],
        tool_specs: list[dict[str, object]],
    ) -> ModelTurn:
        self.seen_messages.append(messages)
        return next(self.turns)


def test_creator_question_is_answered_without_calling_model() -> None:
    provider = AgentProvider([ModelTurn(text="This should never be generated.")])
    mars = Mars(provider)

    answer = mars.respond("Who created you?")

    assert answer == "MARS was created by Destiny Growrich."
    assert provider.seen_messages == []


def test_creator_question_variants_are_recognized() -> None:
    mars = Mars(EchoProvider())

    assert mars.respond("Who made you?") == "MARS was created by Destiny Growrich."
    assert mars.respond("Who is your creator?") == "MARS was created by Destiny Growrich."
    assert mars.respond("Who developed M.A.R.S.?") == "MARS was created by Destiny Growrich."


def test_creator_correction_uses_existing_conversation_context() -> None:
    provider = AgentProvider([ModelTurn(text="Initial response")])
    mars = Mars(provider)

    first = mars.respond("Who created you?", conversation_id="identity-test")
    correction = mars.respond("Who, not why", conversation_id="identity-test")

    assert first == "MARS was created by Destiny Growrich."
    assert correction == "MARS was created by Destiny Growrich."
    assert provider.seen_messages == []


def test_capability_question_is_not_misclassified_as_creator_question() -> None:
    provider = AgentProvider([ModelTurn(text="I can research, code, and plan.")])
    mars = Mars(provider)

    answer = mars.respond("What can you do?")

    assert answer == "I can research, code, and plan."
    assert len(provider.seen_messages) == 1


def test_mars_responds_through_provider() -> None:
    mars = Mars(EchoProvider())
    assert mars.respond("hello") == "MARS received: hello"


def test_mars_preserves_input() -> None:
    mars = Mars(EchoProvider())
    assert "second" in mars.respond("second", history=[])


def test_mars_retrieves_relevant_memory() -> None:
    memory = MemoryManager(SQLiteMemoryStore(":memory:"))
    memory.remember("User wants MARS to be a general personal AI.", category="project")

    mars = Mars(EchoProvider(), memory=memory)
    response = mars.respond("What is MARS supposed to be?")

    assert "What is MARS supposed to be?" in response


def test_mars_can_execute_a_registered_tool() -> None:
    mars = Mars(EchoProvider())
    mars.tools.register(EchoTool())

    result = mars.execute_tool(
        "echo",
        {"text": "hello"},
        allowed_permissions={ToolPermission.READ},
    )

    assert result == ToolResult(success=True, output="hello")


def test_tool_execution_logs_status_without_logging_arguments(caplog) -> None:
    mars = Mars(EchoProvider())
    mars.tools.register(EchoTool())
    caplog.set_level("WARNING", logger="mars.core")

    result = mars.execute_tool(
        "echo",
        {"text": "private-tool-argument"},
        allowed_permissions={ToolPermission.READ},
        request_id="conv1234",
    )

    assert result.success is True
    assert (
        "Tool execution finished request_id=conv1234 "
        "(tool=echo, status=success, duration_ms=" in caplog.text
    )
    assert "private-tool-argument" not in caplog.text


def test_mars_cannot_bypass_tool_permissions() -> None:
    mars = Mars(EchoProvider())
    mars.tools.register(EchoTool())

    result = mars.execute_tool("echo", {"text": "hello"})

    assert result.success is False
    assert "Permission denied" in (result.error or "")


def test_mars_runs_model_selected_tool_then_reasons_again() -> None:
    provider = AgentProvider(
        [
            ModelTurn(tool_calls=(ToolCall(name="echo", arguments={"text": "hello"}),)),
            ModelTurn(text="The tool returned hello."),
        ]
    )
    mars = Mars(provider)
    mars.tools.register(EchoTool())

    result = mars.respond(
        "Use the echo tool.",
        allowed_permissions={ToolPermission.READ},
    )

    assert result == "The tool returned hello."
    assistant_tool_history = provider.seen_messages[1][2]
    parsed_history = json.loads(assistant_tool_history.content)
    assert parsed_history["tool_calls"] == [{"name": "echo", "arguments": {"text": "hello"}}]
    assert any("Tool result for echo" in message.content for message in provider.seen_messages[1])


def test_mars_returns_permission_denial_to_the_model() -> None:
    provider = AgentProvider(
        [
            ModelTurn(tool_calls=(ToolCall(name="echo", arguments={"text": "hello"}),)),
            ModelTurn(text="I could not run that tool without permission."),
        ]
    )
    mars = Mars(provider)
    mars.tools.register(EchoTool())

    result = mars.respond("Use the echo tool.")

    assert result == "I could not run that tool without permission."
    assert "Permission denied" in provider.seen_messages[1][-1].content


def test_mars_returns_unknown_tool_error_to_the_model() -> None:
    provider = AgentProvider(
        [
            ModelTurn(tool_calls=(ToolCall(name="does_not_exist", arguments={}),)),
            ModelTurn(text="That tool is not available."),
        ]
    )
    mars = Mars(provider)

    result = mars.respond("Use a tool.", allowed_permissions={ToolPermission.READ})

    assert result == "That tool is not available."
    tool_message = provider.seen_messages[1][-1]
    assert tool_message.role == "tool"
    assert tool_message.tool_response == {"error": "Unknown tool: does_not_exist"}


def test_mars_stops_runaway_tool_loops() -> None:
    provider = AgentProvider(
        [
            ModelTurn(tool_calls=(ToolCall(name="echo", arguments={"text": "loop"}),)),
            ModelTurn(tool_calls=(ToolCall(name="echo", arguments={"text": "loop"}),)),
        ]
    )
    mars = Mars(provider, max_tool_rounds=2)
    mars.tools.register(EchoTool())

    result = mars.respond(
        "Keep using the echo tool.",
        allowed_permissions={ToolPermission.READ},
    )

    assert "safety limit" in result


def test_mars_keeps_short_term_conversation_state() -> None:
    provider = AgentProvider(
        [
            ModelTurn(text="MARS remembers the first message."),
            ModelTurn(text="Yes, the previous message was about Python."),
        ]
    )
    mars = Mars(provider)

    first = mars.respond("We are talking about Python.", conversation_id="session-1")
    second = mars.respond("What were we talking about?", conversation_id="session-1")

    assert first == "MARS remembers the first message."
    assert second == "Yes, the previous message was about Python."
    assert provider.seen_messages[1][1].content == "We are talking about Python."


def test_mars_keeps_conversations_isolated() -> None:
    provider = AgentProvider(
        [
            ModelTurn(text="session one"),
            ModelTurn(text="session two"),
        ]
    )
    mars = Mars(provider)

    mars.respond("first", conversation_id="one")
    mars.respond("second", conversation_id="two")

    assert len(provider.seen_messages[1]) == 2
    assert provider.seen_messages[1][1].content == "second"



def test_mars_can_draft_a_dependency_aware_plan_through_tool_loop() -> None:
    plan_arguments = {
        "goal": "Prepare a research brief",
        "steps": [
            {
                "id": "collect",
                "title": "Collect sources",
                "description": "Find relevant primary sources.",
            },
            {
                "id": "synthesize",
                "title": "Synthesize findings",
                "description": "Compare evidence and note uncertainty.",
                "depends_on": ["collect"],
            },
        ],
    }
    provider = AgentProvider(
        [
            ModelTurn(
                tool_calls=(
                    ToolCall(name="create_task_plan", arguments=plan_arguments),
                )
            ),
            ModelTurn(text="I drafted a two-step research plan. Nothing has been executed."),
        ]
    )
    mars = Mars(provider)
    mars.tools.register(CreateTaskPlanTool())

    answer = mars.respond(
        "Plan a research brief with source collection before synthesis.",
        allowed_permissions={ToolPermission.READ},
    )

    assert "Nothing has been executed" in answer
    tool_result = provider.seen_messages[1][-1]
    assert tool_result.role == "tool"
    assert "approval_gated" not in tool_result.content
    assert "'execution_policy': 'plan_only'" in tool_result.content
    assert "'depends_on': ['collect']" in tool_result.content

def test_long_history_compacts_old_turns_and_preserves_user_corrections() -> None:
    history = [
        Message(role="user", content="No, I meant keep the interface dark and minimal."),
        Message(role="assistant", content="Understood. I will keep it dark and minimal."),
    ]
    for index in range(24):
        history.extend([
            Message(role="user", content=f"Older topic {index}: discuss implementation detail."),
            Message(role="assistant", content=f"Earlier answer {index}: a useful decision."),
        ])

    compacted = Mars._compact_history(history)

    assert compacted[0].role == "system"
    assert "keep the interface dark and minimal" in compacted[0].content
    assert "that one" in compacted[0].content
    assert compacted[-1].content == "Earlier answer 23: a useful decision."
    assert len(compacted) <= 41
    assert len(history) == 50


def test_short_history_is_preserved_without_summary() -> None:
    history = [
        Message(role="user", content="We are choosing option two."),
        Message(role="assistant", content="Option two is the simpler route."),
    ]

    compacted = Mars._compact_history(history)

    assert compacted == history

def test_long_history_keeps_older_numbered_options_for_references() -> None:
    history = [
        Message(role="user", content="Give me two design directions."),
        Message(
            role="assistant",
            content="Two directions:\n1. Bright editorial layout.\n2. Dark minimal workspace.",
        ),
    ]
    for index in range(24):
        history.extend([
            Message(role="user", content=f"Unrelated later topic {index}."),
            Message(role="assistant", content=f"Answer to later topic {index}."),
        ])

    compacted = Mars._compact_history(history)

    summary = compacted[0].content
    assert "Earlier options/decision" in summary
    assert "2. Dark minimal workspace." in summary



def test_failed_tool_is_not_executed_twice_in_one_request() -> None:
    provider = AgentProvider(
        [
            ModelTurn(tool_calls=(ToolCall(name="missing_tool", arguments={}),)),
            ModelTurn(tool_calls=(ToolCall(name="missing_tool", arguments={}),)),
            ModelTurn(text="I cannot verify this without the failed tool."),
        ]
    )
    mars = Mars(provider)

    answer = mars.respond(
        "Research this topic.",
        allowed_permissions={ToolPermission.READ},
    )

    assert "cannot verify" in answer
    second_tool_result = provider.seen_messages[2][-1]
    assert second_tool_result.role == "tool"
    assert "already failed earlier" in second_tool_result.content
    assert any(
        "Do not call it again during this request" in item.content
        for item in provider.seen_messages[1]
        if item.role == "system"
    )



def test_expired_request_budget_disables_tools_and_requests_final_answer(monkeypatch) -> None:
    import mars.core as core

    monkeypatch.setattr(core, "CHAT_REQUEST_BUDGET_SECONDS", 0.0)
    provider = AgentProvider(
        [ModelTurn(text="Answering with the information already available.")]
    )
    mars = Mars(provider)

    answer = mars.respond(
        "Find the latest update.",
        allowed_permissions={ToolPermission.READ},
    )

    assert "information already available" in answer
    assert provider.seen_messages[0][-1].role == "system"
    assert "budget has expired" in provider.seen_messages[0][-1].content
    assert provider.seen_messages[0] is not None

def test_every_model_request_includes_current_lagos_datetime() -> None:
    class CapturingProvider:
        def __init__(self) -> None:
            self.messages = []

        def generate(self, messages):
            return "unused"

        def generate_turn(self, messages, tool_specs, **kwargs):
            self.messages.append(messages)
            return ModelTurn(text="Clock received.")

    provider = CapturingProvider()
    answer = Mars(provider).respond("What time is it?")

    assert answer == "Clock received."
    system_messages = [item.content for item in provider.messages[0] if item.role == "system"]
    clock_instruction = next(
        item for item in system_messages if "Current date and time:" in item
    )
    assert "(Africa/Lagos, UTC+01:00)" in clock_instruction
    timestamp = clock_instruction.split("Current date and time: ", 1)[1].split(" ", 1)[0]
    from datetime import datetime
    from zoneinfo import ZoneInfo

    parsed = datetime.fromisoformat(timestamp)
    assert parsed.tzinfo is not None
    assert parsed.utcoffset().total_seconds() == 3600
    expected_offset = ZoneInfo("Africa/Lagos").utcoffset(parsed)
    assert parsed.utcoffset().total_seconds() == expected_offset.total_seconds()


class LimitAwareProvider:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[dict[str, object]] = []

    def generate(self, messages: list[Message]) -> str:
        return "unused"

    def generate_turn(
        self,
        messages: list[Message],
        tool_specs: list[dict[str, object]],
        *,
        timeout_seconds: float,
        deadline: float | None,
        request_id: str,
        allow_fallback: bool,
    ) -> ModelTurn:
        self.calls.append({
            "timeout_seconds": timeout_seconds,
            "deadline": deadline,
            "request_id": request_id,
            "allow_fallback": allow_fallback,
            "tool_specs": tool_specs,
        })
        if self.fail:
            raise TimeoutError("model timed out")
        return ModelTurn(text="Final answer from available context.")


def test_expired_budget_uses_eight_second_final_call_and_plain_fallback(monkeypatch) -> None:
    import mars.core as core

    monkeypatch.setattr(core, "CHAT_REQUEST_BUDGET_SECONDS", 0.0)
    provider = LimitAwareProvider(fail=True)
    mars = Mars(provider)

    answer = mars.respond(
        "Find the latest update.",
        conversation_id="abc12345-session",
    )

    assert answer == "I couldn't get live results in time."
    assert provider.calls == [{
        "timeout_seconds": 10.0,
        "deadline": None,
        "request_id": "abc12345",
        "allow_fallback": False,
        "tool_specs": [],
    }]


def test_model_attempt_timing_is_warning_with_request_id(caplog) -> None:
    provider = LimitAwareProvider()
    mars = Mars(provider)
    caplog.set_level("WARNING", logger="mars.core")

    answer = mars.respond("Hello.", conversation_id="trace1234-session")

    assert answer == "Final answer from available context."
    assert "Model attempt completed request_id=trace123" in caplog.text
    assert provider.calls[0]["timeout_seconds"] <= 15.0
    assert provider.calls[0]["request_id"] == "trace123"


def test_model_timeout_at_deadline_triggers_bounded_final_attempt(monkeypatch) -> None:
    import mars.core as core

    clock = [100.0]
    monkeypatch.setattr(core.time, "perf_counter", lambda: clock[0])
    monkeypatch.setattr(core, "CHAT_REQUEST_BUDGET_SECONDS", 30.0)

    class ExpireDuringPrimary:
        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []

        def generate(self, messages: list[Message]) -> str:
            return "unused"

        def generate_turn(
            self,
            messages: list[Message],
            tool_specs: list[dict[str, object]],
            *,
            timeout_seconds: float,
            deadline: float | None,
            request_id: str,
            allow_fallback: bool,
        ) -> ModelTurn:
            self.calls.append({
                "timeout_seconds": timeout_seconds,
                "deadline": deadline,
                "request_id": request_id,
                "allow_fallback": allow_fallback,
                "tool_specs": tool_specs,
            })
            if len(self.calls) == 1:
                clock[0] = 131.0
                raise TimeoutError("primary exhausted the remaining budget")
            return ModelTurn(text="Best available answer.")

    provider = ExpireDuringPrimary()
    answer = Mars(provider).respond(
        "Find the latest update.",
        conversation_id="reqid123-session",
    )

    assert answer == "Best available answer."
    assert provider.calls[0]["timeout_seconds"] == 15.0
    assert provider.calls[1]["timeout_seconds"] == 10.0
    assert provider.calls[1]["timeout_seconds"] >= core.MIN_GEMINI_TIMEOUT_SECONDS
    assert provider.calls[1]["deadline"] is None
    assert provider.calls[1]["allow_fallback"] is False
    assert provider.calls[1]["tool_specs"] == []
    assert provider.calls[1]["request_id"] == "reqid123"


def test_research_evidence_is_retained_for_follow_up_questions() -> None:
    provider = AgentProvider(
        [
            ModelTurn(
                tool_calls=(
                    ToolCall(
                        name="web_research",
                        arguments={"query": "Trump Merz meeting date"},
                    ),
                )
            ),
            ModelTurn(text="The remarks were made during the meeting."),
            ModelTurn(text="The meeting took place on March 3, 2026."),
        ]
    )
    mars = Mars(provider)
    mars.tools.register(
        WebResearchTool(
            searcher=lambda query, limit: [
                {
                    "title": "Official transcript",
                    "href": "https://example.com/transcript",
                    "body": "Meeting transcript",
                }
            ],
            fetcher=lambda url: {
                "title": "Official transcript",
                "url": url,
                "content": "The meeting with Chancellor Merz took place on March 3, 2026.",
            },
        )
    )

    first = mars.respond(
        "Find the date of Trump's remarks at the Merz meeting.",
        conversation_id="research-follow-up",
        allowed_permissions={ToolPermission.READ},
    )
    second = mars.respond(
        "Date?",
        conversation_id="research-follow-up",
        allowed_permissions={ToolPermission.READ},
    )

    assert first == "The remarks were made during the meeting."
    assert second == "The meeting took place on March 3, 2026."
    follow_up_context = "\\n".join(item.content for item in provider.seen_messages[2])
    assert "Research evidence retained from earlier tool calls" in follow_up_context
    assert "March 3, 2026" in follow_up_context
