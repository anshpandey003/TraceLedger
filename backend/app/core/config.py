from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "TraceLedger API"
    app_version: str = "0.1.0"
    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    environment: str = "development"
    database_url: str = (
        "postgresql+psycopg://traceledger:traceledger"
        "@localhost:5432/traceledger"
    )
    gemini_api_key: str

    document_storage_backend: Literal["local", "supabase"] = "local"
    local_document_storage_dir: str = "backend/.storage/documents"

    supabase_url: str | None = None
    supabase_secret_key: str | None = None
    supabase_bucket: str = "documents"

    model_config = SettingsConfigDict(
        env_file="backend/.env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()