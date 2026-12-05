from __future__ import annotations

from app.core.models import ChunkStages, RetrievalCandidate, StageScore


def reciprocal_rank_fusion(
    keyword_results: list[RetrievalCandidate],
    dense_results: list[RetrievalCandidate],
    rrf_k: int = 60,
    keyword_weight: float = 1.0,
    dense_weight: float = 1.0,
) -> list[RetrievalCandidate]:
    """Merge keyword and dense candidates using weighted Reciprocal Rank Fusion."""
    merged: dict[str, RetrievalCandidate] = {}
    fused_scores: dict[str, float] = {}

    for item in keyword_results:
        kw_rank = item.stages.keyword.rank
        if kw_rank is None:
            continue
        merged[item.chunk_id] = item.model_copy(deep=True)
        fused_scores[item.chunk_id] = keyword_weight / (rrf_k + kw_rank)

    for item in dense_results:
        dense_rank = item.stages.dense.rank
        if dense_rank is None:
            continue
        score_add = dense_weight / (rrf_k + dense_rank)
        if item.chunk_id in merged:
            existing = merged[item.chunk_id]
            existing.stages.dense = item.stages.dense.model_copy()
            fused_scores[item.chunk_id] += score_add
        else:
            merged[item.chunk_id] = item.model_copy(deep=True)
            fused_scores[item.chunk_id] = score_add

    ranked_ids = sorted(
        merged.keys(),
        key=lambda cid: (-fused_scores[cid], cid),
    )

    output: list[RetrievalCandidate] = []
    for idx, cid in enumerate(ranked_ids, start=1):
        cand = merged[cid]
        cand.stages = ChunkStages(
            keyword=cand.stages.keyword,
            dense=cand.stages.dense,
            fused=StageScore(rank=idx, score=round(fused_scores[cid], 8)),
            rerank=cand.stages.rerank,
        )
        output.append(cand)

    return output
