from urllib.request import Request

from mars.voice_memory import SupabaseVoiceMemoryStore


def configured_store() -> SupabaseVoiceMemoryStore:
    return SupabaseVoiceMemoryStore(
        project_url="https://example.supabase.co",
        service_role_key="server-only-key",
        session_secret="s" * 32,
    )


def test_caller_hash_is_stable_and_does_not_retain_number() -> None:
    store = configured_store()
    first = store._caller_hash("+14155550123")
    second = store._caller_hash("+14155550123")
    assert first == second
    assert first is not None and len(first) == 64
    assert "+14155550123" not in first


def test_store_requires_all_server_credentials() -> None:
    store = SupabaseVoiceMemoryStore(
        project_url="https://example.supabase.co",
        service_role_key="",
        session_secret="s" * 32,
    )
    assert store.configured is False
    assert store._caller_hash("+14155550123") is None


def test_store_rejects_invalid_phone_number() -> None:
    assert configured_store()._caller_hash("555-0100") is None


def test_remember_upserts_only_hashed_identity(monkeypatch) -> None:
    store = configured_store()
    requests: list[Request] = []

    def fake_request(method: str, path: str, payload: dict[str, str] | None = None):
        requests.append(Request(f"https://example.supabase.co/rest/v1/{path}", method=method))
        return [] if method == "GET" else []

    monkeypatch.setattr(store, "_request", fake_request)
    assert store.remember("+14155550123", "  I prefer concise answers.  ") is True
    assert len(requests) == 2
    assert "14155550123" not in requests[-1].full_url
    assert "on_conflict=caller_hash" in requests[-1].full_url


def test_load_reads_only_active_memory(monkeypatch) -> None:
    store = configured_store()
    captured: list[str] = []

    def fake_request(method: str, path: str, payload: dict[str, str] | None = None):
        captured.append(path)
        return [{"memory_text": "Prefers short answers."}]

    monkeypatch.setattr(store, "_request", fake_request)
    assert store.load("+14155550123") == "Prefers short answers."
    assert "expires_at=gt." in captured[0]


def test_forget_uses_only_the_hashed_caller_identity(monkeypatch) -> None:
    store = configured_store()
    captured: list[str] = []

    def fake_request(method: str, path: str, payload: dict[str, str] | None = None):
        captured.append(path)
        return []

    monkeypatch.setattr(store, "_request", fake_request)
    assert store.forget("+14155550123") is True
    assert "14155550123" not in captured[0]
