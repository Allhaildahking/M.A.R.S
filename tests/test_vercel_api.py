import hashlib
import hmac
import importlib
import time

fastapi_testclient = importlib.import_module("fastapi.testclient")
mars_api = importlib.import_module("mars.api")
mars_core = importlib.import_module("mars.core")
vercel_api = importlib.import_module("api.index")

TestClient = fastapi_testclient.TestClient
canonical_app = mars_api.app
create_app = mars_api.create_app
Mars = mars_core.Mars
Message = mars_core.Message

SESSION_SECRET = "test-session-secret-" + ("s" * 32)


class HistoryCaptureProvider:
    def __init__(self) -> None:
        self.messages: list[Message] = []

    def generate(self, messages: list[Message]) -> str:
        self.messages = messages
        return "Your name is Destiny."


def _session_token(session_id: str) -> str:
    expires = str(int(time.time()) + 3600)
    signed = f"{session_id}.{expires}"
    signature = hmac.new(
        SESSION_SECRET.encode(),
        signed.encode(),
        hashlib.sha256,
    ).hexdigest()
    return f"{signed}.{signature}"


def _client(provider: HistoryCaptureProvider) -> TestClient:
    app = create_app(
        mars=Mars(provider=provider),
        api_token="test-token",
        session_secret=SESSION_SECRET,
    )
    return TestClient(app)


def test_vercel_entrypoint_uses_the_canonical_fastapi_application() -> None:
    assert vercel_api.app is canonical_app


def test_vercel_chat_passes_history_through_signed_session() -> None:
    provider = HistoryCaptureProvider()
    client = _client(provider)

    response = client.post(
        "/v1/chat",
        json={
            "message": "What's my name?",
            "conversation_id": "browser-session",
            "history": [
                {"role": "user", "content": "My name is Destiny."},
                {"role": "assistant", "content": "Hello, Destiny."},
            ],
        },
        headers={
            "Authorization": "Bearer test-token",
            "X-MARS-Session": _session_token("a" * 64),
        },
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


def test_vercel_api_scopes_the_same_public_conversation_id_to_each_session() -> None:
    provider = HistoryCaptureProvider()
    client = _client(provider)

    first = client.post(
        "/v1/chat",
        json={
            "message": "Remember this private detail.",
            "conversation_id": "shared-browser-id",
        },
        headers={
            "Authorization": "Bearer test-token",
            "X-MARS-Session": _session_token("a" * 64),
        },
    )
    assert first.status_code == 200

    second = client.post(
        "/v1/chat",
        json={
            "message": "What did I say before?",
            "conversation_id": "shared-browser-id",
        },
        headers={
            "Authorization": "Bearer test-token",
            "X-MARS-Session": _session_token("b" * 64),
        },
    )
    assert second.status_code == 200
    assert not any(
        message.content == "Remember this private detail."
        for message in provider.messages
    )


def test_vercel_chat_rejects_oversized_history() -> None:
    client = _client(HistoryCaptureProvider())
    response = client.post(
        "/v1/chat",
        json={
            "message": "Hello",
            "history": [
                {"role": "user", "content": f"message {index}"}
                for index in range(81)
            ],
        },
        headers={
            "Authorization": "Bearer test-token",
            "X-MARS-Session": _session_token("c" * 64),
        },
    )

    assert response.status_code == 422


def test_vercel_api_health_alias_matches_frontend_route() -> None:
    response = TestClient(canonical_app).get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "mars-api"}
