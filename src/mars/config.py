"""Application configuration.

Copyright (c) 2026 Destiny Growrich. All rights reserved.
Project: MARS (Multifunctional Autonomous Reasoning System)
Provenance marker: MARS-DG-2026
"""

import os
from dataclasses import dataclass, field


def _model_api_key(provider: str) -> str | None:
    """Prefer an explicit key, otherwise use only the selected provider's key."""
    explicit_key = os.getenv("MARS_MODEL_API_KEY")
    if explicit_key:
        return explicit_key

    provider_key_names = {
        "groq": "GROQ_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
        "cerebras": "CEREBRAS_API_KEY",
        "together": "TOGETHER_API_KEY",
    }
    key_name = provider_key_names.get(provider)
    return os.getenv(key_name) if key_name else None


@dataclass(frozen=True)
class Settings:
    environment: str = os.getenv(
        "MARS_ENV",
        "production" if os.getenv("MARS_API_TOKEN") else "development",
    )
    log_level: str = os.getenv("MARS_LOG_LEVEL", "INFO")
    database_url: str = os.getenv(
        "MARS_DATABASE_URL",
        "sqlite:///data/mars.db",
    )
    conversation_db_path: str | None = os.getenv("MARS_CONVERSATION_DB_PATH")
    # Hosted OpenAI-compatible inference. Groq is the default; change the base URL
    # and model to use OpenRouter, Cerebras, Together, Fireworks, or another compatible host.
    model_provider: str = field(
        default_factory=lambda: os.getenv("MARS_MODEL_PROVIDER", "groq").strip().lower()
    )
    model_api_key: str | None = field(
        default_factory=lambda: _model_api_key(
            os.getenv("MARS_MODEL_PROVIDER", "groq").strip().lower()
        )
    )
    model_base_url: str = os.getenv(
        "MARS_MODEL_BASE_URL",
        "https://api.groq.com/openai/v1",
    ).rstrip("/")
    model_name: str = os.getenv("MARS_MODEL_NAME", "openai/gpt-oss-20b")
    model_timeout_seconds: float = float(os.getenv("MARS_MODEL_TIMEOUT_SECONDS", "45"))
    gemini_api_key: str | None = os.getenv("GEMINI_API_KEY")
    api_token: str | None = os.getenv("MARS_API_TOKEN")
    session_secret: str | None = os.getenv("MARS_SESSION_SECRET")
    redis_url: str | None = os.getenv("MARS_REDIS_URL")
    gemini_model: str = os.getenv("MARS_GEMINI_MODEL", "gemini-3.8-flash")
    gemini_fallback_model: str | None = os.getenv(
        "MARS_GEMINI_FALLBACK_MODEL",
        "gemini-3.5-flash-lite",
    )


settings = Settings()
