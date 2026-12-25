from mars.memory import MemoryFormation, MemoryManager, SQLiteMemoryStore


def test_memory_persists_and_can_be_recalled() -> None:
    store = SQLiteMemoryStore(":memory:")
    memory = MemoryManager(store)

    saved = memory.remember(
        "User wants MARS to be a general personal AI.",
        category="project",
    )

    results = memory.recall("general personal AI")

    assert saved.id is not None
    assert len(results) == 1
    assert results[0].content == saved.content
    assert results[0].category == "project"


def test_empty_memory_is_rejected() -> None:
    store = SQLiteMemoryStore(":memory:")

    try:
        store.add("   ")
    except ValueError as error:
        assert str(error) == "Memory content cannot be empty."
    else:
        raise AssertionError("Expected empty memory to be rejected.")


def test_recent_memories_are_newest_first() -> None:
    store = SQLiteMemoryStore(":memory:")
    memory = MemoryManager(store)

    memory.remember("first")
    memory.remember("second")

    assert [item.content for item in memory.recent()] == ["second", "first"]


def test_duplicate_memories_are_not_saved_twice() -> None:
    memory = MemoryManager(SQLiteMemoryStore(":memory:"))

    first = memory.remember("MARS is a personal AI.", category="project")
    second = memory.remember("  mars is a personal ai.  ", category="general")

    assert first.id == second.id
    assert len(memory.recent()) == 1
    assert memory.recent()[0].category == "project"


def test_memory_can_be_forgotten() -> None:
    memory = MemoryManager(SQLiteMemoryStore(":memory:"))
    saved = memory.remember("MARS should remember this.")

    forgotten = memory.forget("remember this")

    assert [item.id for item in forgotten] == [saved.id]
    assert memory.recall("remember this") == []


def test_explicit_memory_request_is_extracted() -> None:
    formation = MemoryFormation()

    candidate = formation.extract("Remember that Thesis is my future.")

    assert candidate is not None
    assert candidate.content == "Thesis is my future."
    assert candidate.category == "explicit"


def test_normal_message_is_not_extracted() -> None:
    formation = MemoryFormation()

    assert formation.extract("Let's work on the MARS memory system.") is None


def test_explicit_memory_is_saved() -> None:
    memory = MemoryManager(SQLiteMemoryStore(":memory:"))

    saved = memory.remember_if_explicit(
        "Remember that MARS should use Trade-Oracle for trading."
    )

    assert saved is not None
    assert saved.content == "MARS should use Trade-Oracle for trading."
    assert saved.category == "explicit"



def test_concurrent_duplicate_memory_writes_are_serialized() -> None:
    from concurrent.futures import ThreadPoolExecutor

    memory = MemoryManager(SQLiteMemoryStore(":memory:"))

    with ThreadPoolExecutor(max_workers=8) as executor:
        saved = list(
            executor.map(
                lambda _: memory.remember("MARS should keep this preference.", "preference"),
                range(24),
            )
        )

    assert len({item.id for item in saved}) == 1
    assert len(memory.recent()) == 1



def test_memory_survives_store_restart(tmp_path) -> None:
    database_path = str(tmp_path / "memory.sqlite3")
    with SQLiteMemoryStore(database_path) as store:
        MemoryManager(store).remember("MARS should retain this project decision.", "project")

    with SQLiteMemoryStore(database_path) as reopened:
        recalled = MemoryManager(reopened).recall("project decision")

    assert len(recalled) == 1
    assert recalled[0].content == "MARS should retain this project decision."

def test_memory_isolation_between_signed_sessions() -> None:
    from mars.session_scope import data_scope

    store = SQLiteMemoryStore(":memory:")
    with data_scope("signed-session-a"):
        saved = store.add("private project detail", "project")
        assert store.search("private project detail") == [saved]

    with data_scope("signed-session-b"):
        assert store.search("private project detail") == []
        assert store.list_recent() == []
        assert store.delete(saved.id) is False

    with data_scope("signed-session-a"):
        assert store.search("private project detail") == [saved]
