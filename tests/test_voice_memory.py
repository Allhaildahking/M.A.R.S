from urllib.request import Request

from mars.voice_memory import (
    SupabaseVoiceMemoryStore,
    is_forget_command,
    parse_remember_command,
)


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
    assert len(requests) == 3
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
    assert len(captured) == 2
    assert "expires_at=lte." in captured[0]
    assert "expires_at=gt." in captured[1]


def test_forget_uses_only_the_hashed_caller_identity(monkeypatch) -> None:
    store = configured_store()
    captured: list[str] = []

    def fake_request(method: str, path: str, payload: dict[str, str] | None = None):
        captured.append(path)
        return []

    monkeypatch.setattr(store, "_request", fake_request)
    assert store.forget("+14155550123") is True
    assert len(captured) == 2
    assert "expires_at=lte." in captured[0]
    assert "14155550123" not in captured[1]
    assert "caller_hash=eq." in captured[1]


def test_memory_commands_require_explicit_language() -> None:
    assert (
        parse_remember_command("remember that I prefer short answers")
        == "I prefer short answers"
    )
    assert (
        parse_remember_command("Please remember this: use simple explanations")
        == "use simple explanations"
    )
    assert parse_remember_command("I like short answers") is None
    assert is_forget_command("forget my saved memory") is True
    assert is_forget_command("please forget memory") is True
    assert is_forget_command("what do you remember?") is False


def test_sensitive_memory_is_rejected(monkeypatch) -> None:
    store = configured_store()
    monkeypatch.setattr(store, "load", lambda _number: None)
    monkeypatch.setattr(store, "_request", lambda *_args, **_kwargs: [])
    assert store.remember("+14155550123", "My password is abc123") is False
    assert store.remember("+14155550123", "My API key is secret") is False
    assert store.remember("+14155550123", "I have diabetes") is False
    assert store.remember("+14155550123", "My bank account number is 1234") is False


def test_store_accepts_current_supabase_secret_key(monkeypatch) -> None:
    monkeypatch.setenv("MARS_SUPABASE_SECRET_KEY", "sb_secret_test")
    monkeypatch.delenv("MARS_SUPABASE_SERVICE_ROLE_KEY", raising=False)
    store = SupabaseVoiceMemoryStore(
        project_url="https://example.supabase.co",
        session_secret="s" * 32,
    )
    assert store.configured is True
