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
