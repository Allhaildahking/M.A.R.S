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
