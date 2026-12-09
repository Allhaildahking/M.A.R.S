from fastapi.testclient import TestClient

from api import index as vercel_api
from mars.api import create_app
from mars.core import Mars, Message


class HistoryCaptureProvider:
    def __init__(self) -> None:
        self.messages: list[Message] = []

    def generate(self, messages: list[Message]) -> str:
        self.messages = messages
        return "Your name is Destiny."


def test_vercel_chat_passes_client_history_to_the_model(monkeypatch) -> None:
    provider = HistoryCaptureProvider()
    app = create_app(mars=Mars(provider=provider), api_token="test-token")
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
        headers={"Authorization": "Bearer test-token"},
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
    app = create_app(mars=Mars(provider=HistoryCaptureProvider()), api_token="test-token")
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
