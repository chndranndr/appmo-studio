from __future__ import annotations

from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_provider: str = "openai"
    openai_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("OPENAI_API_KEY", "OAI_API"),
    )
    openai_model: str = "gpt-4o-mini"
    openai_base_url: str | None = None
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"

    symbolic_engine: str = "auto"
    device: str = "cuda"
    dtype: str = "bfloat16"
    max_vram_gb: float = 6.5
    hf_token: str | None = None
    midigpt_checkpoint: str = "expressive_medium"
    midirwkv_weights_path: str | None = None

    database_url: str = "sqlite:///./data/appmo.db"
    auto_create_tables: bool = True
    generations_dir: Path = Path("./data/generations")

    storage_backend: str = "local"  # "local" | "s3"
    s3_bucket: str | None = None
    s3_endpoint_url: str | None = None
    s3_region: str = "auto"
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_key_prefix: str = "generations"

    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "https://juce.backend",
        "http://juce.backend",
        "juce://juce.backend",
    ]


settings = Settings()
