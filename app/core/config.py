"""Backend settings. Importing configuration never opens a database."""

import os
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy.engine import URL, make_url

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)

    app_env: Literal["development", "test", "production"] = "development"
    frontend_origin: str = "http://localhost:5173"
    database_url: str = "sqlite:///kassenklar.db"
    otp_hmac_secret: SecretStr | None = None
    email_provider: Literal["memory", "smtp"] = "memory"
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_tls: Literal["starttls", "implicit"] = "starttls"
    smtp_username: SecretStr | None = None
    smtp_password: SecretStr | None = None
    email_from: str = ""

    @field_validator("otp_hmac_secret", mode="before")
    @classmethod
    def validate_key(cls, value):
        if not value:
            return None
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if len(value) != 64 or any(c not in "0123456789abcdefABCDEF" for c in value):
            raise ValueError("OTP_HMAC_SECRET must contain 32 random bytes encoded as hex")
        return value

    @field_validator("frontend_origin")
    @classmethod
    def validate_origin(cls, value: str) -> str:
        url = AnyHttpUrl(value)
        if url.username or url.password or url.path != "/" or url.query or url.fragment:
            raise ValueError("FRONTEND_ORIGIN must be an HTTP(S) origin without a path")
        return str(url).rstrip("/")

    def sqlite_url(self) -> URL:
        if self.app_env == "test":
            # Never inherit a file-backed connection from the developer's environment.
            return make_url("sqlite:///:memory:")
        url = make_url(self.database_url)
        if url.drivername != "sqlite" or not url.database or url.host or url.username or url.query:
            raise ValueError("DATABASE_URL must be a SQLite file URL or sqlite:///:memory:")
        if url.database == ":memory:":
            return url
        return url.set(database=str((PROJECT_ROOT / url.database).resolve()))


def load_settings() -> Settings:
    values = {} if os.getenv("APP_ENV") == "test" else dotenv_values(PROJECT_ROOT / ".env")
    values.update(os.environ)
    return Settings.model_validate({
        key: values[key.upper()] for key in Settings.model_fields if key.upper() in values
    })


settings = load_settings()
