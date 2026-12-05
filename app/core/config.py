from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "hybrid-rag-docs"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    log_level: str = "INFO"
    api_host: str = "127.0.0.1"
    api_port: int = 8000

    # Database
    database_url: str = "postgresql://postgres:postgres@127.0.0.1:5432/postgres"
    enable_paradedb_bm25: bool = False

    # Ingestion & Chunking
    docs_source_type: Literal["markdown", "sitemap", "cms"] = "markdown"
    docs_path: str = "data/docs"
    chunk_max_tokens: int = Field(default=450, ge=64, le=2048)
    chunk_min_tokens: int = Field(default=80, ge=16, le=512)
    chunk_overlap_tokens: int = Field(default=50, ge=0, le=256)

    # Embeddings
    embedding_provider: Literal["fastembed", "openai", "hash"] = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = Field(default=384, ge=32, le=4096)
    embedding_batch_size: int = Field(default=32, ge=1, le=256)

    # Reranker
    reranker_provider: Literal["fastembed", "none"] = "fastembed"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    reranker_enabled: bool = True
    reranker_top_k: int = Field(default=8, ge=1, le=100)

    # Retrieval & RRF
    retrieval_keyword_top_k: int = Field(default=30, ge=1, le=200)
    retrieval_dense_top_k: int = Field(default=30, ge=1, le=200)
    rrf_k: int = Field(default=20, ge=1, le=500)
    rrf_keyword_weight: float = Field(default=1.15, ge=0.1, le=5.0)
    rrf_dense_weight: float = Field(default=1.0, ge=0.1, le=5.0)
    default_top_k: int = Field(default=5, ge=1, le=50)

    # Security & Access Control
    default_user_roles: list[str] = Field(default_factory=lambda: ["public"])
    self_hosted_only: bool = True
    max_query_length: int = Field(default=500, ge=16, le=4000)
    pii_redaction_enabled: bool = True

    # Phase 2 Generation & Guardrails
    llm_provider: Literal["local_grounded", "openai"] = "local_grounded"
    llm_model: str = "local-grounded-extractive-v1"
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_timeout_s: float = Field(default=8.0, ge=0.1, le=60.0)
    llm_max_tokens: int = Field(default=700, ge=64, le=4096)
    ask_top_k: int = Field(default=5, ge=1, le=20)
    ask_mode: Literal["keyword", "dense", "hybrid", "hybrid_rerank"] = "hybrid"
    refusal_min_fused_score: float = Field(default=0.04, ge=0.0, le=1.0)
    refusal_min_dense_score: float = Field(default=0.54, ge=0.0, le=1.0)
    refusal_min_term_coverage: float = Field(default=0.55, ge=0.0, le=1.0)

    # Optional Hosted API (Phase 2 / Swappable)
    openai_api_key: str = ""
    openai_base_url: str = ""


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
