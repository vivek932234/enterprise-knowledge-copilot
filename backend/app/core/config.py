"""Application settings loaded and validated from environment variables.

Database and Redis connection URLs are constructed via structured builders
(``sqlalchemy.engine.URL.create`` and percent-encoded Redis URL parts) so
special characters in passwords never cause parsing failures or secret leaks.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import URL, make_url

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"

EnvironmentType = Literal["development", "staging", "production", "test"]
StorageBackendType = Literal["local", "s3"]


class Settings(BaseSettings):
    """Typed, validated application configuration."""

    model_config = SettingsConfigDict(
        env_file=str(DEFAULT_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "Enterprise_Knowledge_Copilot"
    app_version: str = "0.1.0"
    environment: EnvironmentType = "development"
    debug: bool = False
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"

    # PostgreSQL (component-based config avoids manual URL string assembly)
    postgres_host: str = "localhost"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = "enterprise_copilot"
    postgres_user: str = "copilot_user"
    postgres_password: SecretStr | None = None
    database_url: SecretStr | None = None

    # Optional restricted read-only DB role for the SQL Agent (Phase 6)
    sql_agent_db_user: str | None = None
    sql_agent_db_password: SecretStr | None = None
    sql_agent_database_url: SecretStr | None = None

    # Database pooling
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_timeout: int = Field(default=30, ge=1, le=120)

    # Redis & Celery
    redis_host: str = "localhost"
    redis_port: int = Field(default=6379, ge=1, le=65535)
    redis_db: int = Field(default=0, ge=0, le=15)
    redis_password: SecretStr | None = None
    redis_url: SecretStr | None = None

    # Security & JWT
    jwt_secret_key: SecretStr | None = None
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=30, ge=1, le=1440)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=90)
    rate_limit_per_minute: int = Field(default=60, ge=1, le=10000)

    # CORS (NoDecode lets Pydantic Settings accept comma-separated strings from env)
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://localhost:3000"]
    )

    # Google Gemini
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-2.5-flash"

    # Embeddings & RAG
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimension: int = Field(default=384, ge=64, le=4096)
    reranker_model: str = "BAAI/bge-reranker-base"
    chunk_size: int = Field(default=800, ge=64, le=8192)
    chunk_overlap: int = Field(default=120, ge=0, le=2048)
    max_retrieval_results: int = Field(default=8, ge=1, le=100)

    # Langfuse (gracefully disabled when credentials are unavailable)
    langfuse_enabled: bool = False
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str | None = None

    # Storage
    storage_backend: StorageBackendType = "local"
    storage_path: str = "./storage"
    max_upload_size_mb: int = Field(default=50, ge=1, le=500)
    s3_bucket_name: str | None = None
    s3_region: str | None = None
    s3_endpoint_url: str | None = None
    aws_access_key_id: SecretStr | None = None
    aws_secret_access_key: SecretStr | None = None

    # OCR
    tesseract_cmd: str | None = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        """Accept either a comma-separated string or a list of origins."""
        if value is None or value == "":
            return ["http://localhost:5173", "http://localhost:3000"]
        if isinstance(value, str):
            origins = [item.strip() for item in value.split(",") if item.strip()]
            return origins
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("CORS_ORIGINS must be a comma-separated string or list.")

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = value.upper()
        if upper not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of {sorted(allowed)}.")
        return upper

    @field_validator(
        "database_url",
        "sql_agent_database_url",
        "redis_url",
        "postgres_password",
        "sql_agent_db_password",
        "redis_password",
        "jwt_secret_key",
        "gemini_api_key",
        "langfuse_secret_key",
        "aws_access_key_id",
        "aws_secret_access_key",
        mode="before",
    )
    @classmethod
    def empty_secret_to_none(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator(
        "sql_agent_db_user",
        "langfuse_public_key",
        "langfuse_host",
        "s3_bucket_name",
        "s3_region",
        "s3_endpoint_url",
        "tesseract_cmd",
        mode="before",
    )
    @classmethod
    def empty_str_to_none(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @model_validator(mode="after")
    def validate_security_and_constraints(self) -> Settings:
        """Validate required configuration invariants at startup."""
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be strictly smaller than CHUNK_SIZE.")

        if "*" in self.cors_origins:
            raise ValueError("CORS_ORIGINS must not contain '*' when credentials are enabled.")

        if self.environment != "test":
            has_db_url = self.database_url is not None
            has_db_password = self.postgres_password is not None
            if not has_db_url and not has_db_password:
                raise ValueError(
                    "Database configuration missing: set POSTGRES_PASSWORD or DATABASE_URL."
                )

        if self.environment in {"staging", "production"}:
            if self.jwt_secret_key is None or len(self.jwt_secret_key.get_secret_value()) < 32:
                raise ValueError(
                    "JWT_SECRET_KEY must be set to at least 32 characters in staging/production."
                )

        if self.storage_backend == "s3" and not self.s3_bucket_name:
            raise ValueError("S3_BUCKET_NAME is required when STORAGE_BACKEND=s3.")

        return self

    def _build_database_url(self, drivername: str) -> URL:
        """Build a SQLAlchemy URL object safely without string concatenation."""
        if self.database_url is not None:
            parsed = make_url(self.database_url.get_secret_value())
            return parsed.set(drivername=drivername)

        password = (
            self.postgres_password.get_secret_value()
            if self.postgres_password is not None
            else None
        )
        return URL.create(
            drivername=drivername,
            username=self.postgres_user,
            password=password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @property
    def async_database_url(self) -> URL:
        """Async SQLAlchemy URL (`postgresql+asyncpg`)."""
        return self._build_database_url("postgresql+asyncpg")

    @property
    def sync_database_url(self) -> URL:
        """Sync SQLAlchemy URL (`postgresql+psycopg`) for Alembic & workers."""
        return self._build_database_url("postgresql+psycopg")

    @property
    def safe_database_url_display(self) -> str:
        """Password-redacted database URL safe for logging and diagnostics."""
        return self.sync_database_url.render_as_string(hide_password=True)

    @property
    def resolved_redis_url(self) -> str:
        """Build a properly percent-encoded Redis URL for Redis/Celery clients."""
        if self.redis_url is not None:
            return self.redis_url.get_secret_value()
        if self.redis_password is not None:
            encoded_password = quote(self.redis_password.get_secret_value(), safe="")
            return f"redis://:{encoded_password}@{self.redis_host}:{self.redis_port}/{self.redis_db}"
        return f"redis://{self.redis_host}:{self.redis_port}/{self.redis_db}"

    @property
    def is_gemini_configured(self) -> bool:
        return self.gemini_api_key is not None

    @property
    def is_langfuse_active(self) -> bool:
        """Langfuse is active only when explicitly enabled AND credentials exist."""
        return (
            self.langfuse_enabled
            and bool(self.langfuse_public_key)
            and self.langfuse_secret_key is not None
            and bool(self.langfuse_host)
        )

    @property
    def is_jwt_configured(self) -> bool:
        return (
            self.jwt_secret_key is not None
            and len(self.jwt_secret_key.get_secret_value()) >= 32
        )

    def get_secret_values(self) -> list[str]:
        """Return non-empty secret values solely for log redaction filters."""
        candidates: list[SecretStr | None] = [
            self.postgres_password,
            self.database_url,
            self.sql_agent_db_password,
            self.sql_agent_database_url,
            self.redis_password,
            self.redis_url,
            self.jwt_secret_key,
            self.gemini_api_key,
            self.langfuse_secret_key,
            self.aws_access_key_id,
            self.aws_secret_access_key,
        ]
        values: list[str] = []
        for item in candidates:
            if item is not None:
                raw = item.get_secret_value()
                if len(raw) >= 6:
                    values.append(raw)
        return values


@lru_cache
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    return Settings()
