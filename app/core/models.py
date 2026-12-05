from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class RawDocument(BaseModel):
    """Unparsed source document emitted by a DocumentLoader."""

    doc_id: str
    source_url: str
    raw_text: str
    frontmatter: dict[str, Any] = Field(default_factory=dict)
    default_title: str = ""
    version: str = "v1"
    allowed_roles: list[str] = Field(default_factory=lambda: ["public"])


class ParsedDocument(BaseModel):
    """Cleaned document ready for heading-aware chunking."""

    doc_id: str
    source_url: str
    title: str
    body: str
    version: str = "v1"
    allowed_roles: list[str] = Field(default_factory=lambda: ["public"])
    content_hash: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class Chunk(BaseModel):
    """Chunked document unit stored for dense and keyword retrieval."""

    chunk_id: str
    doc_id: str
    chunk_index: int
    source_url: str
    title: str
    section: str = ""
    heading_path: list[str] = Field(default_factory=list)
    version: str = "v1"
    allowed_roles: list[str] = Field(default_factory=lambda: ["public"])
    content: str
    token_count: int
    content_hash: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    embedding: list[float] | None = None


class StageScore(BaseModel):
    """Rank and score recorded at a single retrieval stage."""

    rank: int | None = None
    score: float | None = None


class ChunkStages(BaseModel):
    """Per-stage retrieval diagnostics for a returned chunk."""

    keyword: StageScore = Field(default_factory=StageScore)
    dense: StageScore = Field(default_factory=StageScore)
    fused: StageScore = Field(default_factory=StageScore)
    rerank: StageScore = Field(default_factory=StageScore)


class RetrievalCandidate(BaseModel):
    """Internal candidate passed across keyword, dense, fusion, and rerank stages."""

    chunk_id: str
    doc_id: str
    source_url: str
    title: str
    section: str
    heading_path: list[str] = Field(default_factory=list)
    version: str
    allowed_roles: list[str] = Field(default_factory=lambda: ["public"])
    content: str
    token_count: int
    metadata: dict[str, Any] = Field(default_factory=dict)
    stages: ChunkStages = Field(default_factory=ChunkStages)


class SearchFilters(BaseModel):
    """Optional structured filters applied at retrieval time."""

    version: str | None = None
    doc_id: str | None = None
    section_prefix: str | None = None


class SearchRequest(BaseModel):
    """Request payload for POST /search."""

    query: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=50)
    mode: Literal["keyword", "dense", "hybrid", "hybrid_rerank"] = "hybrid_rerank"
    roles: list[str] = Field(default_factory=lambda: ["public"])
    filters: SearchFilters | None = None


class SearchResultItem(BaseModel):
    """Single ranked chunk returned by POST /search."""

    rank: int
    chunk_id: str
    doc_id: str
    source_url: str
    title: str
    section: str
    heading_path: list[str]
    version: str
    allowed_roles: list[str]
    content: str
    score: float
    metadata: dict[str, Any] = Field(default_factory=dict)
    stages: ChunkStages


class SearchTimingsMs(BaseModel):
    """Stage-level latency breakdown in milliseconds."""

    embed: float = 0.0
    keyword: float = 0.0
    dense: float = 0.0
    fusion: float = 0.0
    rerank: float = 0.0
    total: float = 0.0


class SearchResponse(BaseModel):
    """Response payload for POST /search."""

    request_id: str
    query: str
    mode: Literal["keyword", "dense", "hybrid", "hybrid_rerank"]
    roles: list[str]
    total_returned: int
    timings_ms: SearchTimingsMs
    results: list[SearchResultItem]


class IngestionReport(BaseModel):
    """Summary of an incremental ingestion run."""

    scanned: int = 0
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    deleted: int = 0
    chunks_written: int = 0
    errors: list[str] = Field(default_factory=list)
    timestamp: datetime | None = None


class AskRequest(BaseModel):
    """Request payload for POST /ask."""

    query: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=20)
    mode: Literal["keyword", "dense", "hybrid", "hybrid_rerank"] = "hybrid"
    roles: list[str] = Field(default_factory=lambda: ["public"])
    filters: SearchFilters | None = None
    stream: bool = True


class Citation(BaseModel):
    """Validated citation pointing to a retrieved chunk."""

    chunk_id: str
    doc_id: str
    source_url: str
    title: str
    section: str
    version: str


class ConflictNotice(BaseModel):
    """Notice emitted when retrieved chunks contain deprecated/older versions or conflicting statements."""

    topic: str
    versions_found: list[str] = Field(default_factory=list)
    deprecated_chunk_ids: list[str] = Field(default_factory=list)
    message: str


class AskResponse(BaseModel):
    """Structured response payload for POST /ask (also emitted in SSE done event)."""

    request_id: str
    query: str
    status: Literal["answered", "refused", "fallback_search"]
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    citation_valid: bool = True
    invalid_citations: list[str] = Field(default_factory=list)
    refusal_reason: str | None = None
    conflicts: list[ConflictNotice] = Field(default_factory=list)
    injection_warnings: list[str] = Field(default_factory=list)
    sources: list[SearchResultItem] = Field(default_factory=list)
    timings_ms: dict[str, float] = Field(default_factory=dict)


class FeedbackRequest(BaseModel):
    """User thumbs-up/down feedback payload."""

    request_id: str = Field(..., min_length=1, max_length=128)
    query: str = Field(..., min_length=1, max_length=500)
    rating: Literal["up", "down"]
    comment: str | None = Field(default=None, max_length=1000)
    selected_chunk_ids: list[str] = Field(default_factory=list)


class FeedbackResponse(BaseModel):
    """Stored feedback confirmation."""

    feedback_id: str
    request_id: str
    rating: Literal["up", "down"]
    status: str = "recorded"
