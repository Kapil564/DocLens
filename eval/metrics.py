from __future__ import annotations

import math
from typing import Sequence


def recall_at_k(retrieved_doc_ids: Sequence[str], expected_doc_ids: Sequence[str], k: int) -> float:
    """Fraction of expected docs present in the top-k unique retrieved doc_ids."""
    if not expected_doc_ids:
        return 0.0
    top_k_unique = _dedup_preserve_order(retrieved_doc_ids)[:k]
    hits = sum(1 for doc_id in expected_doc_ids if doc_id in top_k_unique)
    return hits / len(expected_doc_ids)


def hit_at_k(retrieved_doc_ids: Sequence[str], expected_doc_ids: Sequence[str], k: int) -> float:
    """1.0 if at least one expected doc appears in top-k unique retrieved doc_ids."""
    if not expected_doc_ids:
        return 0.0
    top_k_unique = set(_dedup_preserve_order(retrieved_doc_ids)[:k])
    return 1.0 if any(doc_id in top_k_unique for doc_id in expected_doc_ids) else 0.0


def mrr(retrieved_doc_ids: Sequence[str], expected_doc_ids: Sequence[str]) -> float:
    """Mean Reciprocal Rank at doc level over deduplicated retrieved doc_ids."""
    if not expected_doc_ids:
        return 0.0
    expected = set(expected_doc_ids)
    for rank, doc_id in enumerate(_dedup_preserve_order(retrieved_doc_ids), start=1):
        if doc_id in expected:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(retrieved_doc_ids: Sequence[str], expected_doc_ids: Sequence[str], k: int = 10) -> float:
    """Binary-relevance nDCG@k evaluated over unique retrieved doc_ids."""
    if not expected_doc_ids:
        return 0.0
    expected = set(expected_doc_ids)
    top_k_unique = _dedup_preserve_order(retrieved_doc_ids)[:k]
    dcg = 0.0
    for idx, doc_id in enumerate(top_k_unique, start=1):
        if doc_id in expected:
            dcg += 1.0 / math.log2(idx + 1)

    ideal_hits = min(len(expected), k)
    idcg = sum(1.0 / math.log2(idx + 1) for idx in range(1, ideal_hits + 1))
    return dcg / idcg if idcg > 0 else 0.0


def percentile(values: Sequence[float], pct: float) -> float:
    """Linear-interpolated percentile (0-100)."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    k = (len(ordered) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return ordered[int(k)]
    return ordered[f] + (ordered[c] - ordered[f]) * (k - f)


def _dedup_preserve_order(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out
