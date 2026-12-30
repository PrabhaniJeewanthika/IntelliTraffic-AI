"""Application settings, read from the environment or a local .env file.

Secrets have no defaults on purpose: the app refuses to start without them.
Run `python -m app.cli init-env` to create a .env with random values.
"""

import base64
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'var' / 'intellitraffic.db').as_posix()}"
    data_dir: Path = BACKEND_DIR / "var"

    jwt_secret: SecretStr = Field(min_length=32)
    evidence_key: SecretStr  # base64, 32 bytes
    payment_webhook_secret: SecretStr = Field(min_length=32)

    access_token_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_days: int = Field(default=7, ge=1, le=30)
    max_failed_logins: int = 5
    lockout_minutes: int = 15

    cors_origins: list[str] = ["http://localhost:5173"]
    allowed_hosts: list[str] = ["localhost", "127.0.0.1", "testserver"]

    max_upload_mb: int = Field(default=300, ge=1, le=4096)
    max_video_minutes: int = Field(default=20, ge=1, le=240)
    max_active_jobs: int = Field(default=10, ge=1)

    mock_gateway_enabled: bool = True
    fine_due_days: int = Field(default=14, ge=1)
    evidence_retention_days: int = Field(default=365, ge=1)

    # Local time zone of the cameras and of printed documents.
    local_timezone: str = "Asia/Colombo"

    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str = "no-reply@intellitraffic.example"

    # Detection engine
    detector: Literal["yolo", "synthetic"] = "yolo"
    yolo_weights: Path = BACKEND_DIR / "var" / "models" / "yolo11n.onnx"
    plate_weights: Path | None = None
    helmet_weights: Path | None = None
    seat_belt_weights: Path | None = None
    phone_weights: Path | None = None
    target_fps: float = Field(default=12.0, gt=0, le=60)

    @field_validator("evidence_key")
    @classmethod
    def _valid_key(cls, value: SecretStr) -> SecretStr:
        try:
            raw = base64.b64decode(value.get_secret_value(), validate=True)
        except ValueError as exc:
            raise ValueError("evidence_key must be base64") from exc
        if len(raw) != 32:
            raise ValueError("evidence_key must decode to 32 bytes")
        return value

    @model_validator(mode="after")
    def _production_rules(self) -> "Settings":
        if self.environment == "production":
            if self.database_url.startswith("sqlite"):
                raise ValueError("production needs MySQL, not SQLite")
            if "*" in self.cors_origins or "*" in self.allowed_hosts:
                raise ValueError("wildcard origins and hosts are not allowed in production")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def evidence_dir(self) -> Path:
        return self.data_dir / "evidence"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
