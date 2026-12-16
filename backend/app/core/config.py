"""Environment-driven application configuration.

Infrastructure choices (database URL, storage backend, notification provider,
job runner, model directory) are all selected here so they can be replaced per
environment without touching business code. Business-tunable values (prices,
thresholds, templates) live in the database ``app_settings`` table instead, so
the owner can change them from the UI.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="QW_",
        env_file=(str(PROJECT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"
    app_name: str = "Queen Wash"
    api_prefix: str = "/api/v1"

    # --- Security -----------------------------------------------------------
    secret_key: str = Field(
        default="dev-only-insecure-secret-change-me",
        description="Signs session tokens. MUST be overridden outside development.",
    )
    # Fernet key (urlsafe base64, 32 bytes) used to encrypt stream URLs/credentials.
    # When empty a key is derived from secret_key (acceptable for local dev only).
    encryption_key: str = ""
    session_hours: int = 12
    cookie_secure: bool = False  # set True behind HTTPS
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    login_max_failures: int = 5
    login_lockout_minutes: int = 15

    # --- Data ---------------------------------------------------------------
    data_dir: Path = PROJECT_DIR / "data"
    database_url: str = ""  # default: sqlite file inside data_dir
    storage_backend: Literal["local"] = "local"
    storage_dir: Path | None = None
    max_image_upload_mb: int = 25
    max_video_upload_mb: int = 500

    # --- AI / vision -------------------------------------------------------
    models_dir: Path = PROJECT_DIR / "models"
    vision_enabled: bool = True
    vision_threads: int = 4  # onnxruntime intra-op threads

    # --- Background processing ----------------------------------------------
    job_runner: Literal["local-threads"] = "local-threads"
    job_workers: int = 2
    scheduler_enabled: bool = True
    scheduler_interval_seconds: float = 5.0

    # --- Notifications -------------------------------------------------------
    notification_provider: Literal["mock", "whatsapp_cloud"] = "mock"
    whatsapp_api_version: str = "v21.0"
    whatsapp_phone_number_id: str = ""
    whatsapp_access_token: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_verify_token: str = ""

    # --- Edge / external event producers ------------------------------------
    # Allows a future on-site edge box or ANPR camera to post recognition events.
    ingest_api_enabled: bool = True

    log_level: str = "INFO"
    log_json: bool = False

    @field_validator("data_dir", "models_dir", mode="after")
    @classmethod
    def _absolute(cls, v: Path) -> Path:
        return v if v.is_absolute() else (PROJECT_DIR / v).resolve()

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'queen_wash.db').as_posix()}"

    @property
    def resolved_storage_dir(self) -> Path:
        p = self.storage_dir or (self.data_dir / "storage")
        return p if p.is_absolute() else (PROJECT_DIR / p).resolve()

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    def validate_for_runtime(self) -> list[str]:
        """Return a list of configuration problems that must block production start."""
        problems: list[str] = []
        if self.is_production:
            if self.secret_key.startswith("dev-only") or "change-me" in self.secret_key or len(self.secret_key) < 32:
                problems.append("QW_SECRET_KEY must be a random value of at least 32 characters in production (not the example placeholder)")
            if any(o.startswith(("http://localhost", "http://127.0.0.1")) for o in self.cors_origins):
                problems.append("QW_CORS_ORIGINS still lists the development origins (localhost:5173); set it to the real site origin(s) or []")
            if not self.encryption_key:
                problems.append("QW_ENCRYPTION_KEY must be set in production")
            if not self.cookie_secure:
                problems.append("QW_COOKIE_SECURE must be true in production (HTTPS)")
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()
