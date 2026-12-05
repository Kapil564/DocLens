from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Sequence

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.core.models import (
    Chunk,
    ChunkStages,
    ParsedDocument,
    RetrievalCandidate,
    SearchFilters,
    StageScore,
)

_SAFE_TERM_RE = re.compile(r"[A-Za-z0-9]{2,}")
_CODE_TOKEN_RE = re.compile(r"\b(?:[A-Z]{2,}[_-][A-Z0-9_-]+|[A-Z]+-\d+|\d{3,5})\b")


def _build_or_tsquery(query: str) -> str:
    """Build a safe OR-joined prefix/exact tsquery string for multi-word recall."""
    terms = _SAFE_TERM_RE.findall(query)
    if not terms:
        return ""
    # Deduplicate preserving order, cap at 12 terms
    seen: set[str] = set()
    unique: list[str] = []
    for t in terms:
        tl = t.lower()
        if tl not in seen:
            seen.add(tl)
            unique.append(tl)
        if len(unique) >= 12:
            break
    return " | ".join(unique)


class PostgresDocumentStore:
    """PostgreSQL + pgvector persistence and hybrid retrieval store."""

    def __init__(self, database_url: str, enable_paradedb_bm25: bool = False) -> None:
        self.database_url = database_url
        self.enable_paradedb_bm25 = enable_paradedb_bm25
        self._pool: ConnectionPool | None = None

    def _configure_conn(self, conn: psycopg.Connection) -> None:
        register_vector(conn)

    @property
    def pool(self) -> ConnectionPool:
        if self._pool is None:
            self._pool = ConnectionPool(
                conninfo=self.database_url,
                min_size=1,
                max_size=10,
                open=True,
                configure=self._configure_conn,
                kwargs={"row_factory": dict_row, "prepare_threshold": None},
            )
        return self._pool

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()
            self._pool = None

    def apply_migrations(self, sql_path: str | Path = "migrations/001_init.sql") -> None:
        sql = Path(sql_path).read_text(encoding="utf-8")
        with psycopg.connect(self.database_url, autocommit=True) as conn:
            conn.execute(sql)

    def get_document_hashes(self) -> dict[str, str]:
        with self.pool.connection() as conn:
            rows = conn.execute("SELECT doc_id, content_hash FROM documents").fetchall()
        return {row["doc_id"]: row["content_hash"] for row in rows}

    def upsert_document(self, doc: ParsedDocument, chunks: list[Chunk]) -> None:
        with self.pool.connection() as conn:
            with conn.transaction():
                conn.execute(
                    """
                    INSERT INTO documents (doc_id, source_url, title, version, allowed_roles, content_hash, metadata, updated_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, NOW())
                    ON CONFLICT (doc_id) DO UPDATE SET
                        source_url = EXCLUDED.source_url,
                        title = EXCLUDED.title,
                        version = EXCLUDED.version,
                        allowed_roles = EXCLUDED.allowed_roles,
                        content_hash = EXCLUDED.content_hash,
                        metadata = EXCLUDED.metadata,
                        updated_at = NOW();
                    """,
                    (
                        doc.doc_id,
                        doc.source_url,
                        doc.title,
                        doc.version,
                        doc.allowed_roles,
                        doc.content_hash,
                        json.dumps(doc.metadata, default=str),
                    ),
                )
                conn.execute("DELETE FROM chunks WHERE doc_id = %s;", (doc.doc_id,))

                for ch in chunks:
                    if ch.embedding is None:
                        raise ValueError(f"Chunk {ch.chunk_id} is missing embedding")
                    conn.execute(
                        """
                        INSERT INTO chunks (
                            chunk_id, doc_id, chunk_index, source_url, title, section,
                            heading_path, version, allowed_roles, content, token_count,
                            content_hash, metadata, embedding, search_tsv
                        )
                        VALUES (
                            %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s::jsonb, %s,
                            setweight(to_tsvector('english', %s), 'A')
                            || setweight(to_tsvector('english', %s), 'B')
                            || setweight(to_tsvector('english', %s), 'C')
                        );
                        """,
                        (
                            ch.chunk_id,
                            ch.doc_id,
                            ch.chunk_index,
                            ch.source_url,
                            ch.title,
                            ch.section,
                            ch.heading_path,
                            ch.version,
                            ch.allowed_roles,
                            ch.content,
                            ch.token_count,
                            ch.content_hash,
                            json.dumps(ch.metadata, default=str),
                            ch.embedding,
                            ch.title,
                            ch.section,
                            ch.content,
                        ),
                    )

    def delete_documents(self, doc_ids: Sequence[str]) -> int:
        if not doc_ids:
            return 0
        with self.pool.connection() as conn:
            with conn.transaction():
                cur = conn.execute(
                    "DELETE FROM documents WHERE doc_id = ANY(%s);",
                    (list(doc_ids),),
                )
                return cur.rowcount or 0

    def record_feedback(
        self,
        feedback_id: str,
        request_id: str,
        query: str,
        rating: str,
        comment: str | None = None,
        selected_chunk_ids: Sequence[str] = (),
    ) -> None:
        with self.pool.connection() as conn:
            with conn.transaction():
                conn.execute(
                    """
                    INSERT INTO feedback (feedback_id, request_id, query, rating, comment, selected_chunk_ids)
                    VALUES (%s, %s, %s, %s, %s, %s);
                    """,
                    (feedback_id, request_id, query, rating, comment, list(selected_chunk_ids)),
                )

    def _build_filter_sql(
        self,
        roles: Sequence[str],
        filters: SearchFilters | None,
    ) -> tuple[str, list]:
        role_list = list(roles) if roles else ["public"]
        clauses = ["allowed_roles && %s::text[]"]
        params: list = [role_list]
        if filters:
            if filters.version:
                clauses.append("version = %s")
                params.append(filters.version)
            if filters.doc_id:
                clauses.append("doc_id = %s")
                params.append(filters.doc_id)
            if filters.section_prefix:
                clauses.append("section ILIKE %s")
                params.append(f"{filters.section_prefix}%")
        return " AND ".join(clauses), params

    def keyword_search(
        self,
        query: str,
        roles: Sequence[str],
        top_k: int,
        filters: SearchFilters | None = None,
    ) -> list[RetrievalCandidate]:
        where_sql, filter_params = self._build_filter_sql(roles, filters)

        if self.enable_paradedb_bm25:
            return self._paradedb_bm25_search(query, where_sql, filter_params, top_k)

        or_tsq = _build_or_tsquery(query)
        code_tokens = _CODE_TOKEN_RE.findall(query)
        primary_code = code_tokens[0] if code_tokens else ""

        # Combine strict websearch FTS, disjunctive OR FTS, pg_trgm word_similarity (for typos),
        # and exact code/error identifier matching.
        sql = f"""
            WITH scored AS (
                SELECT
                    chunk_id, doc_id, source_url, title, section, heading_path,
                    version, allowed_roles, content, token_count, metadata,
                    (
                        2.0 * COALESCE(ts_rank_cd(search_tsv, websearch_to_tsquery('english', %s), 32), 0.0)
                        + CASE
                            WHEN %s <> '' THEN COALESCE(ts_rank_cd(search_tsv, to_tsquery('english', %s), 32), 0.0)
                            ELSE 0.0
                          END
                        + 0.45 * GREATEST(
                            COALESCE(word_similarity(%s, title || ' ' || section), 0.0),
                            COALESCE(word_similarity(%s, content), 0.0)
                          )
                        + CASE
                            WHEN %s <> '' AND (content ILIKE %s OR title ILIKE %s) THEN 1.5
                            ELSE 0.0
                          END
                    ) AS kw_score,
                    (
                        search_tsv @@ websearch_to_tsquery('english', %s)
                        OR (%s <> '' AND search_tsv @@ to_tsquery('english', %s))
                        OR word_similarity(%s, title || ' ' || section) > 0.25
                        OR word_similarity(%s, content) > 0.25
                        OR (%s <> '' AND (content ILIKE %s OR title ILIKE %s))
                    ) AS matched
                FROM chunks
                WHERE {where_sql}
            )
            SELECT
                chunk_id, doc_id, source_url, title, section, heading_path,
                version, allowed_roles, content, token_count, metadata, kw_score
            FROM scored
            WHERE matched AND kw_score > 0
            ORDER BY kw_score DESC, chunk_id ASC
            LIMIT %s;
        """

        like_pattern = f"%{primary_code}%" if primary_code else ""
        params = [
            query,
            or_tsq,
            or_tsq,
            query,
            query,
            primary_code,
            like_pattern,
            like_pattern,
            query,
            or_tsq,
            or_tsq,
            query,
            query,
            primary_code,
            like_pattern,
            like_pattern,
            *filter_params,
            top_k,
        ]

        with self.pool.connection() as conn:
            rows = conn.execute(sql, params).fetchall()

        return [
            self._row_to_candidate(
                row,
                stages=ChunkStages(
                    keyword=StageScore(rank=idx + 1, score=float(row["kw_score"]))
                ),
            )
            for idx, row in enumerate(rows)
        ]

    def _paradedb_bm25_search(
        self,
        query: str,
        where_sql: str,
        filter_params: list,
        top_k: int,
    ) -> list[RetrievalCandidate]:
        """True BM25 path when ParadeDB pg_search extension is enabled."""
        sql = f"""
            SELECT
                chunk_id, doc_id, source_url, title, section, heading_path,
                version, allowed_roles, content, token_count, metadata,
                paradedb.score(chunk_id) AS kw_score
            FROM chunks
            WHERE {where_sql}
              AND chunk_id @@@ paradedb.parse(%s)
            ORDER BY kw_score DESC, chunk_id ASC
            LIMIT %s;
        """
        with self.pool.connection() as conn:
            rows = conn.execute(sql, [*filter_params, query, top_k]).fetchall()

        return [
            self._row_to_candidate(
                row,
                stages=ChunkStages(
                    keyword=StageScore(rank=idx + 1, score=float(row["kw_score"]))
                ),
            )
            for idx, row in enumerate(rows)
        ]

    def dense_search(
        self,
        query_embedding: Sequence[float],
        roles: Sequence[str],
        top_k: int,
        filters: SearchFilters | None = None,
    ) -> list[RetrievalCandidate]:
        where_sql, filter_params = self._build_filter_sql(roles, filters)
        vec_list = [float(x) for x in query_embedding]

        sql = f"""
            SELECT
                chunk_id, doc_id, source_url, title, section, heading_path,
                version, allowed_roles, content, token_count, metadata,
                1.0 - (embedding <=> %s::vector) AS dense_score
            FROM chunks
            WHERE {where_sql}
            ORDER BY embedding <=> %s::vector ASC, chunk_id ASC
            LIMIT %s;
        """

        with self.pool.connection() as conn:
            with conn.transaction():
                # Raise ef_search and enable iterative scan (pgvector 0.8+) so selective role filters
                # do not under-return candidates from the HNSW graph.
                conn.execute("SET LOCAL hnsw.ef_search = 100;")
                try:
                    conn.execute("SET LOCAL hnsw.iterative_scan = relaxed_order;")
                except psycopg.Error:
                    pass
                rows = conn.execute(sql, [vec_list, *filter_params, vec_list, top_k]).fetchall()

        return [
            self._row_to_candidate(
                row,
                stages=ChunkStages(
                    dense=StageScore(rank=idx + 1, score=float(row["dense_score"]))
                ),
            )
            for idx, row in enumerate(rows)
        ]

    @staticmethod
    def _row_to_candidate(row: dict, stages: ChunkStages) -> RetrievalCandidate:
        return RetrievalCandidate(
            chunk_id=row["chunk_id"],
            doc_id=row["doc_id"],
            source_url=row["source_url"],
            title=row["title"],
            section=row["section"],
            heading_path=list(row["heading_path"] or []),
            version=row["version"],
            allowed_roles=list(row["allowed_roles"] or ["public"]),
            content=row["content"],
            token_count=int(row["token_count"]),
            metadata=dict(row["metadata"] or {}),
            stages=stages,
        )
