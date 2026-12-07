from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../../infra/.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    auth_mode: Literal["dev_bypass", "supabase_jwt"] = "dev_bypass"

    # Database & Redis
    database_url: str = "postgresql+asyncpg://bottleos:bottleos_dev@localhost:5432/bottleos"
    redis_url: str = "redis://localhost:6379/0"

    # LLM Gateway (Stage 1 BYOK: Gemini & OpenAI both supported)
    llm_default_provider: Literal["gemini", "openai", "mock"] = "gemini"
    gemini_api_key: str = ""
    gemini_model_pro: str = "gemini-2.5-pro"
    gemini_model_flash: str = "gemini-2.5-flash"

    openai_api_key: str = ""
    openai_base_url: str = ""
    openai_model_pro: str = "gpt-4o"
    openai_model_flash: str = "gpt-4o-mini"

    # Search Provider (Primary: Serper.dev, Optional Fallback: Tavily)
    search_default_provider: Literal["serper", "tavily", "mock"] = "serper"
    serper_api_key: str = ""
    tavily_api_key: str = ""

    # S3 / Cloudflare R2
    s3_endpoint_url: str = ""
    s3_bucket_name: str = "bottleos-media"
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""

    # Supabase Auth
    supabase_url: str = ""
    supabase_jwt_secret: str = ""

    # CORS
    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8081",
    ]


@lru_cache
def get_settings() -> Settings:
    return Settings()
