from __future__ import annotations

import time
import uuid

from app.core.config import Settings
from app.core.interfaces import DocumentStore, EmbeddingProvider, RerankerProvider
from app.core.models import (
    RetrievalCandidate,
    SearchRequest,
    SearchResponse,
    SearchResultItem,
    SearchTimingsMs,
    StageScore,
)
from app.retrieval.fusion import reciprocal_rank_fusion


class HybridSearchPipeline:
    """Executes keyword, dense, hybrid (RRF), and cross-encoder rerank retrieval."""

    def __init__(
        self,
        store: DocumentStore,
        embedder: EmbeddingProvider,
        reranker: RerankerProvider,
        settings: Settings,
    ) -> None:
        self.store = store
        self.embedder = embedder
        self.reranker = reranker
        self.settings = settings

    def search(self, request: SearchRequest) -> SearchResponse:
        t_total_start = time.perf_counter()
        timings = SearchTimingsMs()

        roles = [r.strip() for r in request.roles if r.strip() and r.strip() != "*"]
        if not roles:
            roles = list(self.settings.default_user_roles)

        candidates: list[RetrievalCandidate] = []

        if request.mode == "keyword":
            t0 = time.perf_counter()
            candidates = self.store.keyword_search(
                query=request.query,
                roles=roles,
                top_k=max(request.top_k, self.settings.retrieval_keyword_top_k),
                filters=request.filters,
            )
            timings.keyword = _ms_since(t0)

        elif request.mode == "dense":
            t0 = time.perf_counter()
            q_vec = self.embedder.embed_query(request.query)
            timings.embed = _ms_since(t0)

            t1 = time.perf_counter()
            candidates = self.store.dense_search(
                query_embedding=q_vec,
                roles=roles,
                top_k=max(request.top_k, self.settings.retrieval_dense_top_k),
                filters=request.filters,
            )
            timings.dense = _ms_since(t1)

        else:
            # hybrid or hybrid_rerank
            t_kw = time.perf_counter()
            kw_results = self.store.keyword_search(
                query=request.query,
                roles=roles,
                top_k=max(request.top_k, self.settings.retrieval_keyword_top_k),
                filters=request.filters,
            )
            timings.keyword = _ms_since(t_kw)

            t_emb = time.perf_counter()
            q_vec = self.embedder.embed_query(request.query)
            timings.embed = _ms_since(t_emb)

            t_dn = time.perf_counter()
            dense_results = self.store.dense_search(
                query_embedding=q_vec,
                roles=roles,
                top_k=max(request.top_k, self.settings.retrieval_dense_top_k),
                filters=request.filters,
            )
            timings.dense = _ms_since(t_dn)

            t_fus = time.perf_counter()
            candidates = reciprocal_rank_fusion(
                keyword_results=kw_results,
                dense_results=dense_results,
                rrf_k=self.settings.rrf_k,
                keyword_weight=self.settings.rrf_keyword_weight,
                dense_weight=self.settings.rrf_dense_weight,
            )
            timings.fusion = _ms_since(t_fus)

            if request.mode == "hybrid_rerank" and candidates:
                rerank_pool = candidates[: self.settings.reranker_top_k]
                passages = [
                    f"{c.title} | {c.section}\n{c.content[:750]}" for c in rerank_pool
                ]
                t_rr = time.perf_counter()
                scores = self.reranker.score(request.query, passages)
                timings.rerank = _ms_since(t_rr)

                scored_pairs = sorted(
                    zip(rerank_pool, scores, strict=True),
                    key=lambda pair: (-pair[1], pair[0].chunk_id),
                )
                reranked: list[RetrievalCandidate] = []
                for idx, (cand, r_score) in enumerate(scored_pairs, start=1):
                    cand.stages.rerank = StageScore(rank=idx, score=round(float(r_score), 6))
                    reranked.append(cand)
                # Append any tail candidates beyond reranker_top_k if top_k > reranker_top_k
                reranked_ids = {c.chunk_id for c in reranked}
                tail = [c for c in candidates if c.chunk_id not in reranked_ids]
                candidates = reranked + tail

        final = candidates[: request.top_k]
        results: list[SearchResultItem] = []
        for idx, cand in enumerate(final, start=1):
            stage_score = _primary_score(cand, request.mode)
            results.append(
                SearchResultItem(
                    rank=idx,
                    chunk_id=cand.chunk_id,
                    doc_id=cand.doc_id,
                    source_url=cand.source_url,
                    title=cand.title,
                    section=cand.section,
                    heading_path=cand.heading_path,
                    version=cand.version,
                    allowed_roles=cand.allowed_roles,
                    content=cand.content,
                    score=stage_score,
                    metadata=cand.metadata,
                    stages=cand.stages,
                )
            )

        timings.total = _ms_since(t_total_start)
        return SearchResponse(
            request_id=str(uuid.uuid4()),
            query=request.query,
            mode=request.mode,
            roles=roles,
            total_returned=len(results),
            timings_ms=timings,
            results=results,
        )


def _primary_score(cand: RetrievalCandidate, mode: str) -> float:
    if mode == "keyword" and cand.stages.keyword.score is not None:
        return round(cand.stages.keyword.score, 6)
    if mode == "dense" and cand.stages.dense.score is not None:
        return round(cand.stages.dense.score, 6)
    if mode == "hybrid_rerank" and cand.stages.rerank.score is not None:
        return round(cand.stages.rerank.score, 6)
    if cand.stages.fused.score is not None:
        return round(cand.stages.fused.score, 6)
    return 0.0


def _ms_since(start: float) -> float:
    return round((time.perf_counter() - start) * 1000.0, 2)
