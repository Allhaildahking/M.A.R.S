import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from twilio.request_validator import RequestValidator

from mars.api import create_app
from mars.conversation import Conversation
from mars.core import Mars, Message
from mars.providers import EchoProvider
from mars.voice import VoiceSessionRegistry, _split_spoken_text


def signed_headers(url: str, token: str = "test-twilio-token") -> dict[str, str]:
    signature = RequestValidator(token).compute_signature(url, {})
    return {"X-Twilio-Signature": signature}


def test_incoming_call_returns_conversation_relay_twiml(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test")
    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))

    response = client.post(
        "/voice/incoming",
        headers=signed_headers("https://voice.example.test/voice/incoming"),
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/xml")
    assert '<ConversationRelay url="wss://voice.example.test/voice/ws"' in response.text
    assert 'applicationReconnect="true"' in response.text


def test_incoming_call_rejects_invalid_signature(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test")
    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))

    response = client.post(
        "/voice/incoming",
        headers={"X-Twilio-Signature": "invalid"},
    )

    assert response.status_code == 403


def test_conversation_relay_websocket_answers_final_prompt(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test")
    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))
    headers = signed_headers("wss://voice.example.test/voice/ws")

    with client.websocket_connect("/voice/ws", headers=headers) as websocket:
        websocket.send_json({"type": "setup", "sessionId": "voice-test-session"})
        websocket.send_json({
            "type": "prompt",
            "voicePrompt": "What is MARS?",
            "last": True,
        })
        reply = websocket.receive_json()

    assert reply["type"] == "text"
    assert reply["last"] is True
    assert reply["interruptible"] is True
    assert "What is MARS?" in reply["token"]


def test_interrupt_removes_unheard_assistant_turn(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test")
    engine = Mars(provider=EchoProvider())
    client = TestClient(create_app(mars=engine))
    headers = signed_headers("wss://voice.example.test/voice/ws")

    with client.websocket_connect("/voice/ws", headers=headers) as websocket:
        websocket.send_json({"type": "setup", "sessionId": "interrupted-session"})
        websocket.send_json({
            "type": "prompt",
            "voicePrompt": "Tell me something.",
            "last": True,
        })
        websocket.receive_json()
        websocket.send_json({
            "type": "interrupt",
            "utteranceUntilInterrupt": "MARS received",
            "durationUntilInterruptMs": 250,
        })
        websocket.send_json({
            "type": "prompt",
            "voicePrompt": "Continue.",
            "last": True,
        })
        websocket.receive_json()

    history = engine.conversations.get("interrupted-session").messages
    assert [message.role for message in history] == [
        "user", "assistant", "user", "assistant"
    ]
    assert history[1].content == "MARS received"



def test_end_event_clears_voice_conversation(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test")
    engine = Mars(provider=EchoProvider())
    client = TestClient(create_app(mars=engine))
    headers = signed_headers("wss://voice.example.test/voice/ws")

    with client.websocket_connect("/voice/ws", headers=headers) as websocket:
        websocket.send_json({"type": "setup", "sessionId": "ended-session"})
        websocket.send_json({
            "type": "prompt",
            "voicePrompt": "What is MARS?",
            "last": True,
        })
        websocket.receive_json()
        assert engine.conversations.get("ended-session").messages
        websocket.send_json({"type": "end"})

    with pytest.raises(KeyError, match="Unknown conversation"):
        engine.conversations.get("ended-session")


def test_voice_session_registry_bounds_and_expires_sessions() -> None:
    registry = VoiceSessionRegistry(max_sessions=1, idle_ttl_seconds=10)
    assert not registry.start("")
    assert registry.start("call-1", now=100)
    assert registry.start("call-1", now=105)  # Reconnect reuses the existing call.
    assert not registry.start("call-2", now=105)
    assert registry.prune(now=115) == 1
    assert registry.start("call-2", now=115)


def test_voice_session_registry_trims_old_complete_turns() -> None:
    registry = VoiceSessionRegistry(max_history_messages=4)
    conversation = Conversation(
        id="call-1",
        messages=[
            Message(role="user", content="old question"),
            Message(role="assistant", content="old answer"),
            Message(role="user", content="recent question"),
            Message(role="assistant", content="recent answer"),
            Message(role="user", content="latest question"),
            Message(role="assistant", content="latest answer"),
        ],
    )
    assert registry.trim_history(conversation) == 2
    assert [message.content for message in conversation.messages] == [
        "recent question",
        "recent answer",
        "latest question",
        "latest answer",
    ]


def test_incoming_call_rejects_non_origin_public_url(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test/untrusted-path")
    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))

    response = client.post(
        "/voice/incoming",
        headers=signed_headers("https://voice.example.test/voice/incoming"),
    )

    assert response.status_code == 503


def test_conversation_relay_websocket_rejects_invalid_signature(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test")
    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/voice/ws",
            headers={"X-Twilio-Signature": "not-a-valid-signature"},
        ):
            pass



def test_incoming_call_fails_closed_when_auth_token_is_missing(monkeypatch) -> None:
    monkeypatch.delenv("TWILIO_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test")
    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))

    response = client.post("/voice/incoming")

    assert response.status_code == 503


def test_conversation_relay_ignores_non_final_prompts(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test")
    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))
    headers = signed_headers("wss://voice.example.test/voice/ws")

    with client.websocket_connect("/voice/ws", headers=headers) as websocket:
        websocket.send_json({"type": "setup", "sessionId": "partial-prompt-session"})
        websocket.send_json({
            "type": "prompt",
            "voicePrompt": "This is only a partial transcript.",
            "last": False,
        })
        websocket.send_json({
            "type": "prompt",
            "voicePrompt": "This is the final transcript.",
            "last": True,
        })
        reply = websocket.receive_json()

    assert "This is the final transcript." in reply["token"]



class LongResponseProvider:
    def generate(self, messages) -> str:
        return "A useful research finding. " * 300


def test_voice_gateway_caps_spoken_response_length(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test")
    client = TestClient(create_app(mars=Mars(provider=LongResponseProvider())))
    headers = signed_headers("wss://voice.example.test/voice/ws")

    with client.websocket_connect("/voice/ws", headers=headers) as websocket:
        websocket.send_json({"type": "setup", "sessionId": "long-response-session"})
        websocket.send_json({
            "type": "prompt",
            "voicePrompt": "Summarize the research.",
            "last": True,
        })
        replies = []
        while True:
            reply = websocket.receive_json()
            replies.append(reply)
            if reply["last"]:
                break

    spoken = "".join(item["token"] for item in replies)
    assert len(spoken) <= 3240
    assert "I can continue if you'd like." in spoken
    assert all(item["last"] is False for item in replies[:-1])
    assert replies[-1]["last"] is True


def test_voice_gateway_rejects_oversized_caller_prompt(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test")
    engine = Mars(provider=EchoProvider())
    client = TestClient(create_app(mars=engine))
    headers = signed_headers("wss://voice.example.test/voice/ws")

    with client.websocket_connect("/voice/ws", headers=headers) as websocket:
        websocket.send_json({"type": "setup", "sessionId": "long-prompt-session"})
        websocket.send_json({
            "type": "prompt",
            "voicePrompt": "research " * 500,
            "last": True,
        })
        reply = websocket.receive_json()

    assert "split it into smaller questions" in reply["token"]
    with pytest.raises(KeyError, match="Unknown conversation"):
        engine.conversations.get("long-prompt-session")


def test_conversation_relay_reconnect_preserves_call_context(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test")
    engine = Mars(provider=EchoProvider())
    client = TestClient(create_app(mars=engine))
    headers = signed_headers("wss://voice.example.test/voice/ws")

    with client.websocket_connect("/voice/ws", headers=headers) as websocket:
        websocket.send_json({"type": "setup", "sessionId": "reconnect-session"})
        websocket.send_json({
            "type": "prompt",
            "voicePrompt": "We selected the dark interface.",
            "last": True,
        })
        websocket.receive_json()

    with client.websocket_connect("/voice/ws", headers=headers) as websocket:
        websocket.send_json({
            "type": "setup",
            "sessionId": "reconnect-session",
            "connectionType": "reconnect",
        })
        websocket.send_json({
            "type": "prompt",
            "voicePrompt": "What did we select?",
            "last": True,
        })
        reply = websocket.receive_json()

    assert reply["type"] == "text"
    history = engine.conversations.get("reconnect-session").messages
    assert history[0].content == "We selected the dark interface."
    assert history[-2].content == "What did we select?"


def test_conversation_relay_recovers_after_malformed_event(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test")
    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))
    headers = signed_headers("wss://voice.example.test/voice/ws")

    with client.websocket_connect("/voice/ws", headers=headers) as websocket:
        websocket.send_json({"type": "setup", "sessionId": "malformed-event-session"})
        websocket.send_text("{not valid json")
        websocket.send_json({
            "type": "prompt",
            "voicePrompt": "Are you still there?",
            "last": True,
        })
        reply = websocket.receive_json()

    assert reply["type"] == "text"
    assert "Are you still there?" in reply["token"]


def test_incoming_call_accepts_signed_twilio_form_payload(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test")
    url = "https://voice.example.test/voice/incoming"
    form = {
        "CallSid": "CA1234567890",
        "From": "+15551234567",
        "To": "+15557654321",
        "CallStatus": "ringing",
    }
    signature = RequestValidator("test-twilio-token").compute_signature(url, form)
    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))

    response = client.post(
        "/voice/incoming",
        data=form,
        headers={"X-Twilio-Signature": signature},
    )

    assert response.status_code == 200
    assert "<ConversationRelay" in response.text


def test_websocket_signature_includes_query_string(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test")
    url = "wss://voice.example.test/voice/ws?transport=relay"
    headers = signed_headers(url)
    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))

    with client.websocket_connect("/voice/ws?transport=relay", headers=headers) as websocket:
        websocket.send_json({"type": "setup", "sessionId": "query-signed-session"})
        websocket.send_json({
            "type": "prompt",
            "voicePrompt": "Signed query is accepted.",
            "last": True,
        })
        reply = websocket.receive_json()

    assert "Signed query is accepted." in reply["token"]


def test_spoken_text_is_chunked_at_sentence_boundaries() -> None:
    chunks = _split_spoken_text(
        "First sentence. Second sentence is longer. Third sentence.",
        max_chunk_chars=24,
    )
    assert chunks == ["First sentence.", "Second sentence is", "longer. Third sentence."]


def test_spoken_text_chunks_preserve_all_words_and_limits() -> None:
    source = " ".join(["important"] * 100)
    chunks = _split_spoken_text(source, max_chunk_chars=80)
    assert len(chunks) > 1
    assert all(len(chunk) <= 80 for chunk in chunks)
    assert " ".join(chunks) == source


def test_voice_websocket_marks_only_final_tts_chunk_as_last(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://voice.example.test")
    url = "wss://voice.example.test/voice/ws"
    headers = signed_headers(url)
    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))
    prompt = "word " * 100

    with client.websocket_connect("/voice/ws", headers=headers) as websocket:
        websocket.send_json({"type": "setup", "sessionId": "chunked-session"})
        websocket.send_json({
            "type": "prompt",
            "voicePrompt": prompt,
            "last": True,
        })
        chunks = []
        while True:
            item = websocket.receive_json()
            chunks.append(item)
            if item["last"]:
                break

    assert len(chunks) > 1
    assert all(item["type"] == "text" for item in chunks)
    assert all(item["last"] is False for item in chunks[:-1])
    assert chunks[-1]["last"] is True
    assert "".join(item["token"] for item in chunks).strip() == (
        "MARS received: " + " ".join(prompt.split())
    )


def test_voice_session_caller_and_memory_context_is_cleared_on_finish() -> None:
    sessions = VoiceSessionRegistry()
    assert sessions.start("private-context")
    assert sessions.set_caller_number("private-context", "+14155550123")
    assert sessions.set_memory_text("private-context", "Prefers concise answers.")
    assert sessions.get_caller_number("private-context") == "+14155550123"
    assert sessions.get_memory_text("private-context") == "Prefers concise answers."

    assert sessions.finish("private-context") is True
    assert sessions.get_caller_number("private-context") is None
    assert sessions.get_memory_text("private-context") is None


def test_voice_session_caller_and_memory_context_expires_with_session() -> None:
    sessions = VoiceSessionRegistry(idle_ttl_seconds=5)
    assert sessions.start("expiring-context", now=0)
    sessions.set_caller_number("expiring-context", "+14155550123")
    sessions.set_memory_text("expiring-context", "Temporary note.")

    assert sessions.prune(now=5) == 1
    assert sessions.get_caller_number("expiring-context") is None
    assert sessions.get_memory_text("expiring-context") is None


def test_voice_session_reconnect_preserves_active_caller_context() -> None:
    sessions = VoiceSessionRegistry()
    assert sessions.start("reconnecting-context", now=0)
    sessions.set_caller_number("reconnecting-context", "+14155550123")
    sessions.set_memory_text("reconnecting-context", "Prefers concise answers.")

    assert sessions.start("reconnecting-context", now=10) is True
    assert sessions.get_caller_number("reconnecting-context") == "+14155550123"
    assert sessions.get_memory_text("reconnecting-context") == "Prefers concise answers."
