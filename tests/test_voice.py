from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect
from twilio.request_validator import RequestValidator

from mars.api import create_app
from mars.core import Mars
from mars.providers import EchoProvider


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

    history = engine.conversations.get("interrupted-session").messages
    assert [message.role for message in history] == ["user"]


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
