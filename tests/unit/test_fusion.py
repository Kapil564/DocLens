from __future__ import annotations

from app.core.models import ChunkStages, RetrievalCandidate, StageScore
from app.retrieval.fusion import reciprocal_rank_fusion


def _cand(cid: str, kw_rank: int | None = None, kw_score: float | None = None,
          dense_rank: int | None = None, dense_score: float | None = None) -> RetrievalCandidate:
    return RetrievalCandidate(
        chunk_id=cid,
        doc_id=cid.split("#")[0],
        source_url=f"/docs/{cid}",
        title="Doc",
        section="Sec",
        heading_path=["Doc", "Sec"],
        version="v2",
        allowed_roles=["public"],
        content=f"content for {cid}",
        token_count=10,
        stages=ChunkStages(
            keyword=StageScore(rank=kw_rank, score=kw_score),
            dense=StageScore(rank=dense_rank, score=dense_score),
        ),
    )


def test_rrf_combines_ranks_and_boosts_consensus() -> None:
    kw = [
        _cand("a#0", kw_rank=1, kw_score=0.9),
        _cand("b#0", kw_rank=2, kw_score=0.7),
    ]
    dense = [
        _cand("c#0", dense_rank=1, dense_score=0.88),
        _cand("b#0", dense_rank=2, dense_score=0.82),
    ]

    fused = reciprocal_rank_fusion(kw, dense, rrf_k=60)
    ids = [c.chunk_id for c in fused]

    # b#0 appears at rank 2 in BOTH lists -> 2/(60+2) = 0.032258 > 1/(60+1) = 0.016393
    assert ids[0] == "b#0"
    assert fused[0].stages.keyword.rank == 2
    assert fused[0].stages.dense.rank == 2
    assert fused[0].stages.fused.rank == 1
    assert abs(fused[0].stages.fused.score - (2.0 / 62.0)) < 1e-6

    # Deterministic tie break between a#0 and c#0 (both rank 1 in one list)
    assert set(ids[1:]) == {"a#0", "c#0"}
    assert ids[1] == "a#0"
    assert ids[2] == "c#0"
