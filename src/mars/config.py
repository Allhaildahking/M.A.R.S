"""Application configuration.

Copyright (c) 2026 Destiny Growrich. All rights reserved.
Project: MARS (Multifunctional Autonomous Reasoning System)
Provenance marker: MARS-DG-2026
"""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    environment: str = os.getenv("MARS_ENV", "development")
    log_level: str = os.getenv("MARS_LOG_LEVEL", "INFO")
    database_url: str = os.getenv(
        "MARS_DATABASE_URL",
        "sqlite:///data/mars.db",
    )
    conversation_db_path: str | None = os.getenv("MARS_CONVERSATION_DB_PATH")
    gemini_api_key: str | None = os.getenv("GEMINI_API_KEY")
    gemini_api_key_2: str | None = os.getenv("GEMINI_API_KEY_2")
    gemini_api_key_3: str | None = os.getenv("GEMINI_API_KEY_3")
    tavily_api_key: str | None = os.getenv("TAVILY_API_KEY")
    api_token: str | None = os.getenv("MARS_API_TOKEN")
    session_secret: str | None = os.getenv("MARS_SESSION_SECRET")
    gemini_model: str = os.getenv("MARS_GEMINI_MODEL", "gemini-3.8-flash")
    gemini_fallback_model: str | None = os.getenv(
        "MARS_GEMINI_FALLBACK_MODEL",
        "gemini-3.5-flash-lite",
    )
    # ddgs remains the default until Gemini grounding is verified in production.
    search_mode: str = os.getenv("MARS_SEARCH_MODE", "ddgs").strip().lower()
    search_model: str = os.getenv("MARS_SEARCH_MODEL") or os.getenv(
        "MARS_GEMINI_MODEL", "gemini-3.8-flash"
    )

    @property
    def gemini_api_keys(self) -> tuple[str, ...]:
        """Return configured Gemini keys in priority order, without duplicates."""
        return tuple(dict.fromkeys(
            key.strip()
            for key in (self.gemini_api_key, self.gemini_api_key_2, self.gemini_api_key_3)
            if key and key.strip()
        ))

    @property
    def gemini_search_models(self) -> tuple[str, ...]:
        """Return the primary and fallback search models in priority order."""
        return tuple(dict.fromkeys(
            model.strip()
            for model in (self.search_model, self.gemini_fallback_model)
            if model and model.strip()
        ))


settings = Settings()
