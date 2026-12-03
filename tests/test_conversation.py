from mars.conversation import ConversationStore


class FakeClock:
    def __init__(self) -> None:
        self.value = 100.0

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


def test_conversation_store_expires_idle_sessions() -> None:
    clock = FakeClock()
    store = ConversationStore(idle_ttl_seconds=10, clock=clock)
    conversation = store.get_or_create("session-1")
    clock.advance(9)
    assert store.get("session-1") is conversation
    clock.advance(10)

    try:
        store.get("session-1")
    except KeyError as error:
        assert "Unknown conversation" in str(error)
    else:
        raise AssertionError("Expected idle conversation to expire")


def test_conversation_store_evicts_least_recently_used_session() -> None:
    clock = FakeClock()
    store = ConversationStore(max_conversations=2, idle_ttl_seconds=100, clock=clock)
    store.get_or_create("first")
    clock.advance(1)
    store.get_or_create("second")
    clock.advance(1)
    store.get("first")
    clock.advance(1)
    store.get_or_create("third")

    try:
        store.get("second")
    except KeyError:
        pass
    else:
        raise AssertionError("Expected least recently used session to be evicted")
    assert store.get("first").id == "first"
    assert store.get("third").id == "third"


def test_conversation_store_delete_is_idempotent() -> None:
    store = ConversationStore()
    store.get_or_create("session-1")
    store.delete("session-1")
    store.delete("session-1")

    try:
        store.get("session-1")
    except KeyError:
        pass
    else:
        raise AssertionError("Expected deleted conversation to be unavailable")


def test_conversation_store_rejects_invalid_limits() -> None:
    for options in (
        {"max_conversations": 0},
        {"idle_ttl_seconds": 0},
        {"idle_ttl_seconds": -1},
    ):
        try:
            ConversationStore(**options)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Expected invalid options to fail: {options}")

def test_conversation_bounds_stored_messages_on_complete_turn_boundaries() -> None:
    from mars.core import Message

    conversation = ConversationStore().get_or_create("bounded")
    conversation.max_messages = 4
    for index in range(6):
        role = "user" if index % 2 == 0 else "assistant"
        conversation.add(Message(role=role, content=str(index)))

    assert [message.content for message in conversation.messages] == ["2", "3", "4", "5"]

def test_user_corrections_survive_old_transcript_eviction() -> None:
    from mars.core import Message

    conversation = ConversationStore().get_or_create("correction-pinned")
    conversation.max_messages = 4
    correction = Message(role="user", content="No, keep the interface dark and minimal.")
    conversation.add(correction)
    for index in range(8):
        role = "user" if index % 2 == 0 else "assistant"
        conversation.add(Message(role=role, content=f"turn {index}"))

    history = conversation.history()

    assert history[0] is correction
    assert sum(item is correction for item in history) == 1
    assert history[-1].content == "turn 7"


def test_sqlite_conversation_store_survives_store_recreation(tmp_path) -> None:
    from mars.conversation import SQLiteConversationStore
    from mars.core import Message

    database = str(tmp_path / "mars-conversations.db")
    first_store = SQLiteConversationStore(database)
    conversation = first_store.get_or_create("durable-session")
    conversation.add(Message(role="user", content="Remember this decision."))
    conversation.add(Message(role="assistant", content="I will keep the decision in context."))

    restarted_store = SQLiteConversationStore(database)
    restored = restarted_store.get("durable-session")

    assert [item.content for item in restored.messages] == [
        "Remember this decision.",
        "I will keep the decision in context.",
    ]


def test_sqlite_store_persists_pinned_corrections_after_eviction(tmp_path) -> None:
    from mars.conversation import SQLiteConversationStore
    from mars.core import Message

    database = str(tmp_path / "mars-conversations.db")
    store = SQLiteConversationStore(database)
    conversation = store.get_or_create("pinned-session")
    conversation.max_messages = 4
    correction = Message(role="user", content="No, keep the interface dark.")
    conversation.add(correction)
    for index in range(8):
        role = "user" if index % 2 == 0 else "assistant"
        conversation.add(Message(role=role, content=f"turn {index}"))

    restored = SQLiteConversationStore(database).get("pinned-session")
    history = restored.history()

    assert history[0].content == "No, keep the interface dark."
    assert history[-1].content == "turn 7"
    assert sum(item.content == "No, keep the interface dark." for item in history) == 1


def test_sqlite_store_deletes_persisted_conversations(tmp_path) -> None:
    from mars.conversation import SQLiteConversationStore
    from mars.core import Message

    database = str(tmp_path / "mars-conversations.db")
    store = SQLiteConversationStore(database)
    store.get_or_create("deleted-session").add(
        Message(role="user", content="This should be deleted.")
    )
    store.delete("deleted-session")

    try:
        SQLiteConversationStore(database).get("deleted-session")
    except KeyError:
        pass
    else:
        raise AssertionError("Deleted conversation should not be restored")
