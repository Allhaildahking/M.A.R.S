from types import SimpleNamespace

from fastapi.testclient import TestClient

import mars.api as api_module
from mars.api import _build_mars, _build_tool_registry, create_app
from mars.config import Settings
from mars.core import Mars
from mars.providers import EchoProvider, OpenAICompatibleProvider


def make_client() -> TestClient:
    return TestClient(
        create_app(
            mars=Mars(provider=EchoProvider()),
            api_token="test-token",
        )
    )


def test_health_is_available_without_authentication() -> None:
    response = make_client().get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "mars-api"}


def test_chat_requires_bearer_token() -> None:
    response = make_client().post("/v1/chat", json={"message": "Hello MARS"})

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_chat_returns_model_response_with_valid_token() -> None:
    response = make_client().post(
        "/v1/chat",
        json={"message": "Hello MARS", "conversation_id": "test-session"},
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "answer": "MARS received: Hello MARS",
        "conversation_id": "test-session",
    }


def test_chat_creator_question_returns_canonical_identity() -> None:
    response = make_client().post(
        "/v1/chat",
        json={"message": "Who created you?"},
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 200
    assert response.json()["answer"] == "MARS was created by Destiny Growrich."


def test_chat_rejects_blank_message() -> None:
    response = make_client().post(
        "/v1/chat",
        json={"message": "   "},
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 422



def test_default_registry_exposes_research_and_task_planning_tools() -> None:
    names = {spec.name for spec in _build_tool_registry().list_specs()}

    assert {"web_search", "web_fetch", "web_research", "create_task_plan"} <= names

def test_chat_restores_browser_history_after_backend_session_loss() -> None:
    engine = Mars(provider=EchoProvider())
    client = TestClient(create_app(mars=engine, api_token="test-token"))

    response = client.post(
        "/v1/chat",
        json={
            "message": "What was the earlier decision?",
            "conversation_id": "restored-session",
            "history": [
                {"role": "user", "content": "We chose the dark layout."},
                {"role": "assistant", "content": "The dark layout is the selected direction."},
            ],
        },
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 200
    stored = engine.conversations.get("restored-session").messages
    assert stored[0].content == "We chose the dark layout."
    assert stored[1].content == "The dark layout is the selected direction."
    assert stored[2].content == "What was the earlier decision?"


def test_chat_does_not_overwrite_live_backend_history_with_browser_history() -> None:
    engine = Mars(provider=EchoProvider())
    engine.respond("Trusted server-side context.", conversation_id="live-session")
    client = TestClient(create_app(mars=engine, api_token="test-token"))

    response = client.post(
        "/v1/chat",
        json={
            "message": "Continue.",
            "conversation_id": "live-session",
            "history": [{"role": "user", "content": "Untrusted stale browser context."}],
        },
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 200
    stored = engine.conversations.get("live-session").messages
    assert stored[0].content == "Trusted server-side context."
    assert all("Untrusted stale" not in item.content for item in stored)


def test_chat_rejects_oversized_restored_history() -> None:
    response = make_client().post(
        "/v1/chat",
        json={
            "message": "Hello",
            "conversation_id": "oversized-history",
            "history": [{"role": "user", "content": "x"}] * 81,
        },
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 422



def test_default_backend_uses_hosted_provider_without_gemini_key(monkeypatch) -> None:
    monkeypatch.setattr(
        api_module,
        "settings",
        SimpleNamespace(
            model_provider="groq",
            model_api_key="test-provider-key",
            model_base_url="https://api.groq.com/openai/v1",
            model_name="openai/gpt-oss-20b",
            model_timeout_seconds=45,
            conversation_db_path=None,
        ),
    )

    engine = _build_mars()

    assert isinstance(engine.provider, OpenAICompatibleProvider)


def test_provider_specific_key_matches_selected_host(monkeypatch) -> None:
    monkeypatch.delenv("MARS_MODEL_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "groq-secret")
    monkeypatch.setenv("OPENROUTER_API_KEY", "openrouter-secret")
    monkeypatch.setenv("CEREBRAS_API_KEY", "cerebras-secret")
    monkeypatch.setenv("TOGETHER_API_KEY", "together-secret")

    for provider, expected_key in (
        ("groq", "groq-secret"),
        ("openrouter", "openrouter-secret"),
        ("cerebras", "cerebras-secret"),
        ("together", "together-secret"),
    ):
        monkeypatch.setenv("MARS_MODEL_PROVIDER", provider)
        assert Settings().model_api_key == expected_key


def test_explicit_model_api_key_overrides_provider_specific_key(monkeypatch) -> None:
    monkeypatch.setenv("MARS_MODEL_PROVIDER", "openrouter")
    monkeypatch.setenv("MARS_MODEL_API_KEY", "explicit-key")
    monkeypatch.setenv("GROQ_API_KEY", "groq-secret")
    monkeypatch.setenv("OPENROUTER_API_KEY", "openrouter-secret")

    assert Settings().model_api_key == "explicit-key"
