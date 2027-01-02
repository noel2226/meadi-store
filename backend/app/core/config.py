from pathlib import Path
from typing import Literal

from email_validator import EmailNotValidError, validate_email
from pydantic import EmailStr, Field, HttpUrl, SecretStr, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import make_url
from sqlalchemy.exc import ArgumentError


DEFAULT_BOOK_COVER_DIR = Path(__file__).resolve().parents[2] / "uploads" / "book-covers"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    database_url: str = Field(repr=False)
    book_cover_dir: Path = DEFAULT_BOOK_COVER_DIR
    app_env: Literal["development", "production"] = "production"
    cors_origins: list[str] = Field(default_factory=lambda data: (
        ["http://localhost:3000"] if data["app_env"] == "development" else ["https://meadistore.com"]
    ))
    admin_cors_origins: list[str] = Field(default_factory=lambda data: (
        ["http://localhost:3000", "http://localhost:3001"] if data["app_env"] == "development" else []
    ))
    auth_login_limit: int = Field(default=10, ge=1, le=1000)
    auth_login_window_seconds: int = Field(default=900, ge=60, le=86400)
    auth_registration_limit: int = Field(default=5, ge=1, le=100)
    auth_registration_window_seconds: int = Field(default=3600, ge=60, le=86400)
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_security: Literal["starttls", "ssl"] = "starttls"
    smtp_username: str | None = Field(default=None, repr=False)
    smtp_password: SecretStr | None = None
    smtp_from_email: EmailStr | None = None
    reset_code_secret: SecretStr | None = Field(default=None, min_length=32)
    newsletter_token_secret: SecretStr | None = Field(default=None, min_length=32)
    storefront_base_url: HttpUrl | None = None

    # The single administrator's credentials, provided privately via .env.
    # All three are optional: when unset, no administrator is configured.
    admin_username: str | None = None
    admin_email: str | None = None
    admin_password: SecretStr | None = Field(default=None, min_length=15, max_length=128, repr=False)

    @field_validator("smtp_host", "smtp_username", "smtp_password", "smtp_from_email", "reset_code_secret",
                     "newsletter_token_secret", "storefront_base_url", mode="before")
    @classmethod
    def empty_mail_setting(cls, value):
        return None if value == "" else value

    @field_validator("admin_password", mode="before")
    @classmethod
    def empty_admin_password(cls, value):
        return None if value == "" else value

    @field_validator("admin_username", mode="before")
    @classmethod
    def normalize_admin_username(cls, value):
        if value is None or value == "":
            return None
        username = value.strip().lower()
        if not 1 <= len(username) <= 64:
            raise ValueError("ADMIN_USERNAME must be between 1 and 64 characters.")
        if any(character.isspace() for character in username):
            raise ValueError("ADMIN_USERNAME must not contain whitespace.")
        return username

    @field_validator("admin_email", mode="before")
    @classmethod
    def normalize_admin_email(cls, value):
        if value is None or value == "":
            return None
        try:
            address = validate_email(value.strip(), check_deliverability=False).normalized.lower()
        except EmailNotValidError:
            raise ValueError("ADMIN_EMAIL must be a valid email address.") from None
        if len(address) > 254:
            raise ValueError("ADMIN_EMAIL exceeds 254 characters.")
        return address

    @model_validator(mode="after")
    def require_complete_admin_credentials(self):
        configured = (
            self.admin_username is not None,
            self.admin_email is not None,
            self.admin_password is not None,
        )
        if any(configured) and not all(configured):
            raise ValueError("ADMIN_USERNAME, ADMIN_EMAIL and ADMIN_PASSWORD must be configured together.")
        if self.app_env == "production" and self.storefront_base_url and self.storefront_base_url.scheme != "https":
            raise ValueError("STOREFRONT_BASE_URL must use HTTPS in production.")
        return self

    @property
    def recovery_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_from_email and self.reset_code_secret
                    and bool(self.smtp_username) == bool(self.smtp_password))

    @property
    def newsletter_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_from_email and self.newsletter_token_secret
                    and self.storefront_base_url
                    and bool(self.smtp_username) == bool(self.smtp_password))

    @field_validator("cors_origins", "admin_cors_origins")
    @classmethod
    def validate_origins(cls, values: list[str], info: ValidationInfo) -> list[str]:
        origins = []
        for value in values:
            url = HttpUrl(value)
            if ("*" in value or url.username is not None or url.password is not None
                    or url.path != "/" or url.query is not None or url.fragment is not None):
                raise ValueError("Configure exact HTTP(S) origins with no path, credentials or wildcard.")
            if info.field_name == "admin_cors_origins" and info.data["app_env"] == "production" and url.scheme != "https":
                raise ValueError("Production dashboard origins must use HTTPS.")
            origins.append(str(url).rstrip("/"))
        return origins

    @field_validator("database_url")
    @classmethod
    def require_postgresql(cls, value: str) -> str:
        message = "DATABASE_URL must be a PostgreSQL URL using the psycopg driver."
        try:
            url = make_url(value)
        except (ArgumentError, ValueError):
            raise ValueError(message) from None
        if url.drivername not in {"postgresql", "postgresql+psycopg"}:
            raise ValueError(message)
        if url.drivername == "postgresql":
            return value.replace("postgresql://", "postgresql+psycopg://", 1)
        return value
