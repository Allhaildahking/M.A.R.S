import hashlib
import hmac
import importlib
import time

from fastapi.testclient import TestClient

from mars.api import create_app
from mars.core import Mars, Message

vercel_api = importlib.import_module("api.index")


SESSION_SECRET = "test-session-secret-that-is-at-least-32-bytes"


def session_headers() -> dict[str, str]:
    session_id = "c" * 64
    expiry = str(int(time.time()) + 30 * 86400)
    signed_value = f"{session_id}.{expiry}"
    signature = hmac.new(
        SESSION_SECRET.encode(),
        signed_value.encode(),
        hashlib.sha256,
    ).hexdigest()
    return {
        "Authorization": "Bearer test-token",
        "X-MARS-Session": f"{signed_value}.{signature}",
        "X-MARS-Client-IP": "192.0.2.11",
    }


class HistoryCaptureProvider:
    def __init__(self) -> None:
        self.messages: list[Message] = []

    def generate(self, messages: list[Message]) -> str:
        self.messages = messages
        return "Your name is Destiny."


def test_vercel_chat_passes_client_history_to_the_model(monkeypatch) -> None:
    provider = HistoryCaptureProvider()
    app = create_app(
        mars=Mars(provider=provider),
        api_token="test-token",
        session_secret=SESSION_SECRET,
    )
    monkeypatch.setattr(vercel_api, "app", app)

    response = TestClient(vercel_api.app).post(
        "/v1/chat",
        json={
            "message": "What's my name?",
            "conversation_id": "browser-session",
            "history": [
                {"role": "user", "content": "My name is Destiny."},
                {"role": "assistant", "content": "Hello, Destiny."},
            ],
        },
        headers=session_headers(),
    )

    assert response.status_code == 200
    assert response.json()["answer"] == "Your name is Destiny."
    assert any(
        message.role == "user" and message.content == "My name is Destiny."
        for message in provider.messages
    )
    assert any(
        message.role == "assistant" and message.content == "Hello, Destiny."
        for message in provider.messages
    )


def test_vercel_chat_rejects_oversized_history(monkeypatch) -> None:
    app = create_app(
        mars=Mars(provider=HistoryCaptureProvider()),
        api_token="test-token",
        session_secret=SESSION_SECRET,
    )
    monkeypatch.setattr(vercel_api, "app", app)
    response = TestClient(vercel_api.app).post(
        "/v1/chat",
        json={
            "message": "Hello",
            "history": [
                {"role": "user", "content": f"message {index}"}
                for index in range(81)
            ],
        },
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 422
