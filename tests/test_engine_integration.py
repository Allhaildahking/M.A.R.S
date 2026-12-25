from mars.core import Mars
from mars.memory import MemoryManager, SQLiteMemoryStore
from mars.providers import EchoProvider
from mars.tools import TaskPlanStore, ToolPermission, ToolRegistry, register_planning_tools


def test_explicit_memory_request_is_saved_and_available_to_chat() -> None:
    memory = MemoryManager(SQLiteMemoryStore(":memory:"))
    mars = Mars(EchoProvider(), memory=memory, auto_remember=True)

    answer = mars.respond("Remember that MARS is my personal AI workspace.")

    assert answer == "MARS received: Remember that MARS is my personal AI workspace."
    recalled = memory.recall("personal AI workspace")
    assert len(recalled) == 1
    assert recalled[0].content == "MARS is my personal AI workspace."


def test_task_planning_tools_persist_and_retrieve_plan_state() -> None:
    store = TaskPlanStore(":memory:")
    registry = ToolRegistry()
    register_planning_tools(registry, task_store=store)
    arguments = {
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
                "description": "Compare the evidence.",
                "depends_on": ["collect"],
            },
        ],
    }

    created = registry.execute(
        "create_task_plan",
        arguments,
        allowed_permissions={ToolPermission.READ},
    )
    assert created.success is True
    assert created.output["execution_policy"] == "approval_gated"
    plan_id = created.output["id"]

    fetched = registry.execute(
        "get_task_plan",
        {"plan_id": plan_id},
        allowed_permissions={ToolPermission.READ},
    )
    listed = registry.execute(
        "list_task_plans",
        {"limit": 10},
        allowed_permissions={ToolPermission.READ},
    )

    assert fetched.success is True
    assert fetched.output["steps"][1]["depends_on"] == ["collect"]
    assert len(listed.output) == 1
    assert listed.output[0]["id"] == plan_id
    assert listed.output[0]["steps"][1]["status"] == "pending"


def test_persisted_task_tools_remain_read_permission_only() -> None:
    registry = ToolRegistry()
    register_planning_tools(registry, task_store=TaskPlanStore(":memory:"))

    result = registry.execute(
        "list_task_plans",
        {},
        allowed_permissions={ToolPermission.WRITE},
    )

    assert result.success is False
    assert "Permission denied" in (result.error or "")



class ScriptedProvider:
    def __init__(self, turns):
        self.turns = iter(turns)
        self.seen_messages = []

    def generate(self, messages):
        return "fallback"

    def generate_turn(self, messages, tool_specs):
        self.seen_messages.append(messages)
        return next(self.turns)


def test_chat_composes_memory_research_tools_and_persistent_tasks() -> None:
    from mars.tools import ModelTurn, ToolCall
    from mars.tools.research import WebResearchTool

    provider = ScriptedProvider(
        [
            ModelTurn(text="I will use that preference."),
            ModelTurn(
                tool_calls=(
                    ToolCall(
                        name="web_research",
                        arguments={"query": "official MARS project docs", "max_sources": 1},
                    ),
                )
            ),
            ModelTurn(
                tool_calls=(
                    ToolCall(
                        name="create_task_plan",
                        arguments={
                            "goal": "Prepare a sourced MARS brief",
                            "steps": [
                                {
                                    "id": "review",
                                    "title": "Review sources",
                                    "description": "Review the retrieved project evidence.",
                                }
                            ],
                        },
                    ),
                )
            ),
            ModelTurn(text="I researched the topic and saved a one-step task plan."),
            ModelTurn(text="Your preferred brief style is concise."),
        ]
    )
    memory = MemoryManager(SQLiteMemoryStore(":memory:"))
    task_store = TaskPlanStore(":memory:")
    registry = ToolRegistry()
    registry.register(
        WebResearchTool(
            searcher=lambda query, limit: [
                {
                    "title": "Official project docs",
                    "href": "https://example.com/mars",
                    "body": "Project overview",
                }
            ],
            fetcher=lambda url: {
                "title": "Official project docs",
                "url": url,
                "content": "Full readable project evidence.",
            },
        )
    )
    register_planning_tools(registry, task_store=task_store)
    mars = Mars(
        provider,
        memory=memory,
        auto_remember=True,
        tools=registry,
    )

    mars.respond(
        "Remember that my preferred brief style is concise.",
        conversation_id="integrated-session",
    )
    answer = mars.respond(
        "Research the MARS project and create a task plan.",
        conversation_id="integrated-session",
        allowed_permissions={ToolPermission.READ},
    )
    follow_up = mars.respond(
        "What is my preferred brief style?",
        conversation_id="integrated-session",
        allowed_permissions={ToolPermission.READ},
    )

    assert "saved a one-step task plan" in answer
    assert follow_up == "Your preferred brief style is concise."
    assert any(
        "Full readable project evidence." in message.content
        for message in provider.seen_messages[2]
    )
    assert any(
        "approval_gated" in message.content
        for message in provider.seen_messages[3]
    )
    memory_context = [
        message.content
        for message in provider.seen_messages[4]
        if message.role == "system" and "Relevant persistent memory" in message.content
    ]
    assert memory_context
    saved_plans = task_store.list_plans()
    assert len(saved_plans) == 1
    assert saved_plans[0]["goal"] == "Prepare a sourced MARS brief"
