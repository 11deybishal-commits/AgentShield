from functools import lru_cache
from typing import List
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "AgentShield"
    app_env: str = Field(default="development")
    log_level: str = Field(default="INFO")

    # Gemini AI
    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="gemini-3.5-flash-lite")

    # Database & Caching
    database_url: str = Field(default="sqlite:///./agentshield.db")
    redis_url: str = Field(default="memory://")

    # Auth & Security
    jwt_secret_key: str = Field(default="agentshield-local-dev-secret-change-in-production-9f8e7d6c")
    jwt_algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=480)

    # Runtime limits
    execution_timeout_seconds: int = Field(default=30)
    default_cache_ttl_seconds: int = Field(default=300)
    rate_limit_requests_per_minute: int = Field(default=60)

    # CORS
    cors_origins: str = Field(default="http://localhost:3000,http://127.0.0.1:3000")

    # Optional Langfuse
    langfuse_public_key: str = Field(default="")
    langfuse_secret_key: str = Field(default="")
    langfuse_host: str = Field(default="")

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, v: str) -> str:
        url = (v or "").strip()
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+psycopg2://", 1)
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+psycopg2://", 1)
        return url

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        valid = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = v.upper()
        if upper not in valid:
            raise ValueError(f"LOG_LEVEL must be one of {valid}")
        return upper

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_gemini_configured(self) -> bool:
        key = (self.gemini_api_key or "").strip()
        return bool(key) and not key.startswith("your_")

    @property
    def runtime_mode(self) -> str:
        return "live_gemini" if self.is_gemini_configured else "mock_simulation"

    @property
    def masked_gemini_key(self) -> str:
        if not self.is_gemini_configured:
            return "Not configured (Mock Simulation Mode)"
        k = self.gemini_api_key.strip()
        if len(k) <= 8:
            return "****"
        return f"{k[:4]}...{k[-4:]}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
