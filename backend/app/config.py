"""Application configuration loaded strictly from environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """Typed environment settings; never hardcode keys or passwords."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    mongodb_uri: str = ""
    mongodb_db: str = "hydratransit_ai"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    admin_password: str = ""
    auth_secret: str = ""
    port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000"
    environment: str = "development"
    rate_limit_chat_per_min: int = 20
    rate_limit_login_per_min: int = 5
    rate_limit_user_auth_per_min: int = 10
    rate_limit_otp_per_min: int = 5
    data_disclaimer: str = "sample data - verify before travel"
    app_base_url: str = "http://127.0.0.1:8000"

    # SMTP Email Configuration (for OTP verification, journey reminders, disruption alerts)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    smtp_use_tls: bool = True

    # HTTPS Email API Providers (recommended on Render Free where outbound SMTP ports 25/465/587 are blocked)
    brevo_api_key: str = ""
    resend_api_key: str = ""
    email_from: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins cleanly."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
