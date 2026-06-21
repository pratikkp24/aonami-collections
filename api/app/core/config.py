"""Runtime configuration (env-driven)."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database
    database_url: str = (
        "postgresql+psycopg://aonami:aonami@localhost:5433/aonami_collections"
    )

    # Provider selection: "mock" (default, no keys) or "real" (raises NotImplementedError).
    provider_mode: str = "mock"

    # Connector framework (Phase 2C): "sandbox" (default, keyless) or "live".
    connector_mode: str = "sandbox"
    # Passphrase used to derive the Fernet key for credential encryption at rest.
    connector_secret_key: str = "dev-only-connector-secret-change-in-prod"

    # Decision-cycle cadence (minutes) for the live worker.
    cycle_interval_minutes: int = 5

    # Mock-adapter engagement probabilities per channel (used by the simulation).
    mock_seed: int = 42

    # CORS for the Vite dev server.
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    api_title: str = "Aonami Collections API"
    api_version: str = "0.1.0"


settings = Settings()
