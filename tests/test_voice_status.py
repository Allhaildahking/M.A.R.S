from fastapi.testclient import TestClient

from mars.api import create_app
from mars.core import Mars
from mars.providers import EchoProvider


def test_voice_health_reports_ready_without_exposing_secrets(monkeypatch) -> None:
    secret = "never-return-this-token"
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", secret)
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://mars-api.example.test")
    monkeypatch.setenv("TWILIO_PHONE_NUMBER", "+14155550123")

    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))
    response = client.get("/voice/health")

    assert response.status_code == 200
    assert response.json() == {
        "ok": True,
        "service": "mars-voice",
        "ready": True,
        "twilio_auth_token_configured": True,
        "public_base_url_valid": True,
        "phone_number_configured": True,
        "phone_number": "+14155550123",
        "memory_configured": False,
    }
    assert secret not in response.text


def test_voice_health_reports_missing_token(monkeypatch) -> None:
    monkeypatch.delenv("TWILIO_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://mars-api.example.test")
    monkeypatch.setenv("TWILIO_PHONE_NUMBER", "+14155550123")
    monkeypatch.setenv("MARS_SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("MARS_SUPABASE_SERVICE_ROLE_KEY", "service-key")
    monkeypatch.setenv("MARS_SESSION_SECRET", "s" * 32)

    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))
    response = client.get("/voice/health")

    assert response.status_code == 200
    assert response.json()["ready"] is False
    assert response.json()["twilio_auth_token_configured"] is False
    assert response.json()["memory_configured"] is True


def test_voice_health_requires_valid_phone_number(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://mars-api.example.test")
    monkeypatch.setenv("TWILIO_PHONE_NUMBER", "555-0100")

    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))
    response = client.get("/voice/health")

    assert response.status_code == 200
    assert response.json()["ready"] is False
    assert response.json()["phone_number_configured"] is False
    assert response.json()["phone_number"] is None


def test_voice_health_rejects_non_origin_public_url(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-token")
    monkeypatch.setenv("MARS_PUBLIC_BASE_URL", "https://mars-api.example.test/path")
    monkeypatch.setenv("TWILIO_PHONE_NUMBER", "+14155550123")

    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))
    response = client.get("/voice/health")

    assert response.status_code == 200
    assert response.json()["ready"] is False
    assert response.json()["public_base_url_valid"] is False


def test_voice_health_rejects_http_and_url_credentials(monkeypatch) -> None:
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-token")
    monkeypatch.setenv("TWILIO_PHONE_NUMBER", "+14155550123")
    client = TestClient(create_app(mars=Mars(provider=EchoProvider())))

    for public_url in (
        "http://mars-api.example.test",
        "https://user:password@mars-api.example.test",
        "https://mars-api.example.test?debug=true",
        "https://mars-api.example.test#fragment",
    ):
        monkeypatch.setenv("MARS_PUBLIC_BASE_URL", public_url)
        response = client.get("/voice/health")
        assert response.status_code == 200
        assert response.json()["ready"] is False
        assert response.json()["public_base_url_valid"] is False
