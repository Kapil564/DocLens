from __future__ import annotations

from typing import AsyncIterator, Protocol, Sequence

from app.core.models import (
    Chunk,
    ParsedDocument,
    RawDocument,
    RetrievalCandidate,
    SearchFilters,
)


class DocumentLoader(Protocol):
    """Loads raw documents from a source (filesystem, sitemap, CMS API)."""

    def load(self) -> list[RawDocument]:
        """Return all raw documents discovered at the configured source."""
        ...


class DocumentParser(Protocol):
    """Cleans and normalizes a RawDocument into a ParsedDocument."""

    def parse(self, raw: RawDocument) -> ParsedDocument:
        """Normalize text, extract metadata, and compute content_hash."""
        ...


class Chunker(Protocol):
    """Splits a ParsedDocument into retrieval-sized Chunks."""

    def chunk(self, doc: ParsedDocument) -> list[Chunk]:
        """Return ordered chunks with heading metadata."""
        ...


class EmbeddingProvider(Protocol):
    """Produces dense vector embeddings for documents and queries."""

    @property
    def dimension(self) -> int:
        """Return vector dimension produced by this provider."""
        ...

    @property
    def model_name(self) -> str:
        """Return identifier of the underlying embedding model."""
        ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed a batch of passage texts."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Embed a single search query."""
        ...


class RerankerProvider(Protocol):
    """Rescores retrieval candidates using cross-encoder or similar model."""

    @property
    def model_name(self) -> str:
        """Return identifier of the reranker model."""
        ...

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        """Return relevance scores aligned 1:1 with passages."""
        ...


class DocumentStore(Protocol):
    """Persistence and retrieval interface for documents and chunks."""

    def apply_migrations(self, sql_path: str) -> None:
        """Execute SQL schema migrations idempotently."""
        ...

    def get_document_hashes(self) -> dict[str, str]:
        """Return mapping of doc_id -> content_hash currently stored."""
        ...

    def upsert_document(self, doc: ParsedDocument, chunks: list[Chunk]) -> None:
        """Atomically insert/replace a document and all of its chunks."""
        ...

    def delete_documents(self, doc_ids: Sequence[str]) -> int:
        """Delete documents (and cascade-delete chunks) for removed doc_ids."""
        ...

    def keyword_search(
        self,
        query: str,
        roles: Sequence[str],
        top_k: int,
        filters: SearchFilters | None = None,
    ) -> list[RetrievalCandidate]:
        """Return keyword-ranked candidates filtered by allowed_roles."""
        ...

    def dense_search(
        self,
        query_embedding: Sequence[float],
        roles: Sequence[str],
        top_k: int,
        filters: SearchFilters | None = None,
    ) -> list[RetrievalCandidate]:
        """Return dense-vector-ranked candidates filtered by allowed_roles."""
        ...


class LLMProvider(Protocol):
    """Swappable LLM interface (used in Phase 2 generation & Phase 3 evaluation)."""

    @property
    def model_name(self) -> str:
        """Return identifier of the LLM."""
        ...

    async def stream_generate(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        """Stream generated response tokens."""
        ...
