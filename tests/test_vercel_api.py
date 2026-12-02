import os

from fastapi.testclient import TestClient

from api import index as vercel_api
from mars.core import Mars, Message


class HistoryCaptureProvider:
    def __init__(self) -> None:
        self.messages: list[Message] = []

    def generate(self, messages: list[Message]) -> str:
        self.messages = messages
        return "Your name is Destiny."


def test_vercel_chat_passes_client_history_to_the_model(monkeypatch) -> None:
    provider = HistoryCaptureProvider()
    monkeypatch.setenv("MARS_API_TOKEN", "test-token")
    monkeypatch.setattr(vercel_api, "mars", Mars(provider=provider))
    monkeypatch.setattr(vercel_api, "provider_name", "test")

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
    assert response.json()["response"] == "Your name is Destiny."
    assert any(
        message.role == "user" and message.content == "My name is Destiny."
        for message in provider.messages
    )
    assert any(
        message.role == "assistant" and message.content == "Hello, Destiny."
        for message in provider.messages
    )


def test_vercel_chat_rejects_oversized_history(monkeypatch) -> None:
    monkeypatch.setenv("MARS_API_TOKEN", "test-token")
    response = TestClient(vercel_api.app).post(
        "/v1/chat",
        json={
            "message": "Hello",
            "history": [
                {"role": "user", "content": f"message {index}"}
                for index in range(25)
            ],
        },
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 422
