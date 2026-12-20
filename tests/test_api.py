import hashlib
import hmac
import importlib
import time

from fastapi.testclient import TestClient

from mars.api import _build_tool_registry, create_app
from mars.core import Mars
from mars.providers import EchoProvider, GeminiProviderError

session_security = importlib.import_module("mars.session_security")


SESSION_SECRET = "test-session-secret-that-is-at-least-32-bytes"


def session_token(session_id: str = "a" * 64, expires_at: int | None = None) -> str:
    expiry = str(expires_at or int(time.time()) + 30 * 86400)
    signed_value = f"{session_id}.{expiry}"
    signature = hmac.new(
        SESSION_SECRET.encode(),
        signed_value.encode(),
        hashlib.sha256,
    ).hexdigest()
    return f"{signed_value}.{signature}"


def auth_headers(session_id: str = "a" * 64) -> dict[str, str]:
    return {
        "Authorization": "Bearer test-token",
        "X-MARS-Session": session_token(session_id),
        "X-MARS-Client-IP": "192.0.2.10",
    }


def make_client() -> TestClient:
    return TestClient(
        create_app(
            mars=Mars(provider=EchoProvider()),
            api_token="test-token",
            session_secret=SESSION_SECRET,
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
        headers=auth_headers(),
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
        headers=auth_headers(),
    )

    assert response.status_code == 200
    assert response.json()["answer"] == "MARS was created by Destiny Growrich."


def test_chat_rejects_blank_message() -> None:
    response = make_client().post(
        "/v1/chat",
        json={"message": "   "},
        headers=auth_headers(),
    )

    assert response.status_code == 422



def test_default_registry_exposes_research_and_task_planning_tools() -> None:
    names = {spec.name for spec in _build_tool_registry().list_specs()}

    assert {"web_search", "web_fetch", "web_research", "create_task_plan"} <= names

def test_chat_restores_browser_history_after_backend_session_loss() -> None:
    engine = Mars(provider=EchoProvider())
    client = TestClient(
        create_app(mars=engine, api_token="test-token", session_secret=SESSION_SECRET)
    )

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
        headers=auth_headers(),
    )

    assert response.status_code == 200
    restored_scope = session_security.scoped_conversation_id(
        SESSION_SECRET,
        "a" * 64,
        "restored-session",
    )
    stored = engine.conversations.get(restored_scope).messages
    assert stored[0].content == "We chose the dark layout."
    assert stored[1].content == "The dark layout is the selected direction."
    assert stored[2].content == "What was the earlier decision?"


def test_chat_does_not_overwrite_live_backend_history_with_browser_history() -> None:
    engine = Mars(provider=EchoProvider())
    live_scope = session_security.scoped_conversation_id(SESSION_SECRET, "a" * 64, "live-session")
    engine.respond("Trusted server-side context.", conversation_id=live_scope)
    client = TestClient(
        create_app(mars=engine, api_token="test-token", session_secret=SESSION_SECRET)
    )

    response = client.post(
        "/v1/chat",
        json={
            "message": "Continue.",
            "conversation_id": "live-session",
            "history": [{"role": "user", "content": "Untrusted stale browser context."}],
        },
        headers=auth_headers(),
    )

    assert response.status_code == 200
    stored = engine.conversations.get(live_scope).messages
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
        headers=auth_headers(),
    )

    assert response.status_code == 422



def test_chat_rejects_missing_or_invalid_browser_session() -> None:
    client = make_client()
    missing = client.post(
        "/v1/chat",
        json={"message": "Hello"},
        headers={"Authorization": "Bearer test-token"},
    )
    forged = client.post(
        "/v1/chat",
        json={"message": "Hello"},
        headers={
            "Authorization": "Bearer test-token",
            "X-MARS-Session": "a" * 64 + "." + "0" * 10 + "." + "0" * 64,
        },
    )
    expired = client.post(
        "/v1/chat",
        json={"message": "Hello"},
        headers={
            "Authorization": "Bearer test-token",
            "X-MARS-Session": session_token(expires_at=int(time.time()) - 1),
        },
    )

    assert missing.status_code == 401
    assert forged.status_code == 401
    assert expired.status_code == 401


def test_browser_conversation_ids_are_isolated_between_sessions() -> None:
    engine = Mars(provider=EchoProvider())
    client = TestClient(
        create_app(mars=engine, api_token="test-token", session_secret=SESSION_SECRET)
    )
    first_id = "a" * 64
    second_id = "b" * 64
    first = client.post(
        "/v1/chat",
        json={"message": "Private session one.", "conversation_id": "same-id"},
        headers=auth_headers(first_id),
    )
    second = client.post(
        "/v1/chat",
        json={"message": "Session two.", "conversation_id": "same-id"},
        headers=auth_headers(second_id),
    )
    first_scope = session_security.scoped_conversation_id(SESSION_SECRET, first_id, "same-id")
    second_scope = session_security.scoped_conversation_id(SESSION_SECRET, second_id, "same-id")

    assert first.status_code == second.status_code == 200
    assert first_scope != second_scope
    assert "Private session one." in [
        item.content for item in engine.conversations.get(first_scope).messages
    ]
    assert all(
        "Private session one." not in item.content
        for item in engine.conversations.get(second_scope).messages
    )


def test_chat_rate_limit_returns_retry_after() -> None:
    client = make_client()
    responses = [
        client.post(
            "/v1/chat",
            json={"message": f"Request {index}", "conversation_id": "limited"},
            headers=auth_headers(),
        )
        for index in range(13)
    ]
    assert all(response.status_code == 200 for response in responses[:12])
    assert responses[-1].status_code == 429
    assert int(responses[-1].headers["retry-after"]) > 0


def test_rate_limiter_does_not_allocate_keys_for_rejected_requests() -> None:
    limiter = session_security.ChatRateLimiter(
        session_per_minute=10,
        session_per_day=100,
        ip_per_minute=3,
        ip_per_day=20,
    )
    for index in range(3):
        allowed, _ = limiter.check(f"{index:064x}", "192.0.2.20")
        assert allowed
    key_count = len(limiter._events)
    for index in range(100):
        allowed, retry_after = limiter.check(f"{index + 100:064x}", "192.0.2.20")
        assert not allowed
        assert retry_after > 0
    assert len(limiter._events) == key_count


def test_rate_limiter_fails_closed_when_key_budget_is_full() -> None:
    limiter = session_security.ChatRateLimiter(max_tracked_keys=4)
    assert limiter.check("a" * 64, "192.0.2.30")[0]
    key_count = len(limiter._events)
    allowed, retry_after = limiter.check("b" * 64, "192.0.2.30")
    assert not allowed
    assert retry_after == 60
    assert len(limiter._events) == key_count


def test_rate_limiter_reports_longest_active_cooldown() -> None:
    now = [1000.0]
    limiter = session_security.ChatRateLimiter(
        session_per_minute=1,
        session_per_day=2,
        ip_per_minute=10,
        ip_per_day=1,
        clock=lambda: now[0],
    )
    assert limiter.check("session-id", "192.0.2.40")[0]
    now[0] += 10
    allowed, retry_after = limiter.check("session-id", "192.0.2.40")
    assert not allowed
    assert retry_after == 86400 - 10



def test_chat_uses_unique_request_ids_and_logs_each_completion(caplog) -> None:
    class RequestIdProvider(EchoProvider):
        def __init__(self) -> None:
            self.request_ids: list[str] = []

        def generate_turn(self, messages, tool_specs, **kwargs):
            self.request_ids.append(kwargs["request_id"])
            return super().generate_turn(messages, tool_specs, **kwargs)

    provider = RequestIdProvider()
    client = TestClient(
        create_app(
            mars=Mars(provider=provider),
            api_token="test-token",
            session_secret=SESSION_SECRET,
        )
    )
    caplog.set_level("WARNING", logger="mars.api")

    for _ in range(2):
        response = client.post(
            "/v1/chat",
            json={"message": "Hello", "conversation_id": "same-conversation"},
            headers=auth_headers(),
        )
        assert response.status_code == 200

    assert len(provider.request_ids) == 2
    assert all(len(value) == 8 for value in provider.request_ids)
    assert provider.request_ids[0] != provider.request_ids[1]
    for request_id in provider.request_ids:
        assert f"MARS chat completed request_id={request_id}" in caplog.text
        assert "error_type=none" in caplog.text


def test_chat_returns_503_and_logs_failed_request_completion(caplog) -> None:
    class FailedGeminiProvider(EchoProvider):
        def generate_turn(self, messages, tool_specs, **kwargs):
            raise GeminiProviderError("primary and fallback failed")

    client = TestClient(
        create_app(
            mars=Mars(provider=FailedGeminiProvider()),
            api_token="test-token",
            session_secret=SESSION_SECRET,
        )
    )
    caplog.set_level("WARNING", logger="mars.api")

    response = client.post(
        "/v1/chat",
        json={"message": "Hello", "conversation_id": "gemini-failure"},
        headers=auth_headers(),
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "M.A.R.S. is busy right now. Please try again."
    }
    assert "MARS chat completed request_id=" in caplog.text
    assert "error_type=GeminiProviderError" in caplog.text



def test_default_runtime_accepts_a_secondary_gemini_key(monkeypatch) -> None:
    from types import SimpleNamespace

    import mars.api as api

    monkeypatch.setattr(
        api,
        "settings",
        SimpleNamespace(
            gemini_api_keys=("secondary-key",),
            conversation_db_path=None,
        ),
    )
    monkeypatch.setattr(api, "GeminiProvider", EchoProvider)

    engine = api._build_mars()

    assert isinstance(engine.provider, EchoProvider)
