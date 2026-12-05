from __future__ import annotations

import math
import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from app.core.config import Settings
from app.core.interfaces import EmbeddingProvider
from app.core.models import SearchResultItem

_STOPWORDS = frozenset(
    {
        "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
        "do", "does", "did", "can", "could", "should", "would", "will", "may",
        "what", "which", "who", "whom", "whose", "where", "when", "why", "how",
        "in", "on", "at", "by", "for", "with", "from", "to", "of", "into",
        "about", "between", "and", "or", "if", "then", "than", "that", "this",
        "these", "those", "it", "its", "my", "our", "your", "their", "we", "you",
        "i", "me", "us", "they", "them", "there", "here", "happens", "happened",
        "differ", "affect", "use", "used", "using", "set", "get", "make", "need",
        "support", "handle", "work", "works", "nimbuscloud", "nimbus", "does",
        "agreements", "agreement", "business", "associate", "default", "local",
    }
)

_WORD_RE = re.compile(r"[a-z0-9_/-]{2,}")
_RAW_WORD_RE = re.compile(r"[A-Za-z0-9_.-]{2,}")
_CODE_RE = re.compile(r"\b(?:[A-Z]{2,}[_-][A-Z0-9_-]+|[A-Z]+-\d+)\b")


@dataclass
class EvidenceAssessment:
    sufficient: bool
    reason: str | None
    confidence: float
    term_coverage: float
    top_dense_sim: float
    top_fused_score: float


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _extract_distinctive_terms(query: str) -> list[str]:
    tokens = [t.strip("-_/") for t in _WORD_RE.findall(query.lower())]
    return [t for t in tokens if len(t) >= 2 and t not in _STOPWORDS]


def _extract_named_entities(query: str) -> list[str]:
    """Extract mid-sentence capitalized terms, acronyms, and tech identifiers."""
    words = _RAW_WORD_RE.findall(query)
    entities: list[str] = []
    for idx, w in enumerate(words):
        lw = w.lower()
        if lw in _STOPWORDS or lw in {"http", "api", "sdk", "cli"}:
            continue
        has_upper = any(c.isupper() for c in w)
        has_digit = any(c.isdigit() for c in w)
        # Skip sentence-initial ordinary capitalized word unless it's an acronym/camelCase/has digits
        if idx == 0 and w.istitle() and not has_digit:
            continue
        if has_upper or has_digit:
            entities.append(lw)
    return entities


def _term_present_in_corpus(term: str, corpus_tokens: set[str], corpus_text: str) -> bool:
    variants = [term]
    if term.endswith("s") and len(term) >= 3:
        variants.append(term[:-1])
    for v in variants:
        if v in corpus_tokens:
            return True
        if len(v) >= 5 and v in corpus_text:
            return True
    if len(term) >= 5:
        stem = term[:5]
        if any(ct.startswith(stem) for ct in corpus_tokens):
            return True
    if len(term) >= 4:
        for ct in corpus_tokens:
            if abs(len(ct) - len(term)) <= 2 and SequenceMatcher(None, term, ct).ratio() >= 0.78:
                return True
    return False


def assess_evidence(
    query: str,
    sources: list[SearchResultItem],
    embedder: EmbeddingProvider,
    settings: Settings,
) -> EvidenceAssessment:
    """Decide whether retrieved chunks contain strong enough evidence to answer."""
    if not sources:
        return EvidenceAssessment(
            sufficient=False,
            reason="no_retrieval_results",
            confidence=0.0,
            term_coverage=0.0,
            top_dense_sim=0.0,
            top_fused_score=0.0,
        )

    joined_text = "\n".join(f"{s.title}\n{s.section}\n{s.content}" for s in sources)
    joined_lower = joined_text.lower()
    corpus_tokens = set(_WORD_RE.findall(joined_lower))

    # 1. Exact error-code check: if query names an ERR_* code, its presence/absence is decisive
    codes = _CODE_RE.findall(query)
    if codes:
        missing = [c for c in codes if c.lower() not in joined_lower]
        if missing:
            return EvidenceAssessment(
                sufficient=False,
                reason=f"missing_exact_code:{missing[0]}",
                confidence=0.1,
                term_coverage=0.0,
                top_dense_sim=0.0,
                top_fused_score=sources[0].score,
            )

    # 2. Top dense similarity via embedder
    q_vec = embedder.embed_query(query)
    top_passages = [f"{s.title} - {s.section}\n{s.content[:600]}" for s in sources[:3]]
    p_vecs = embedder.embed_documents(top_passages)
    top_dense_sim = max((_cosine(q_vec, pv) for pv in p_vecs), default=0.0)

    # 3. Named entity / technology subject check (e.g. HIPAA, Kubernetes, GraphQL, Ruby, macOS)
    entities = _extract_named_entities(query)
    missing_entities = [e for e in entities if not _term_present_in_corpus(e, corpus_tokens, joined_lower)]
    if missing_entities:
        all_missing = len(missing_entities) == len(entities)
        if (len(missing_entities) >= 2 and top_dense_sim < 0.76) or (
            all_missing and top_dense_sim < 0.71
        ) or (len(missing_entities) / len(entities) >= 0.5 and top_dense_sim < 0.70):
            return EvidenceAssessment(
                sufficient=False,
                reason=f"missing_subject_entities:{','.join(missing_entities)}",
                confidence=0.15,
                term_coverage=0.0,
                top_dense_sim=top_dense_sim,
                top_fused_score=sources[0].score,
            )

    # 4. Distinctive query-term coverage (including joined adjacent bigrams like "roll back" -> "rollback")
    distinctive = _extract_distinctive_terms(query)
    if distinctive:
        hits = 0
        for idx, t in enumerate(distinctive):
            present = _term_present_in_corpus(t, corpus_tokens, joined_lower)
            if not present and idx + 1 < len(distinctive):
                present = (t + distinctive[idx + 1]) in joined_lower
            if not present and idx > 0:
                present = (distinctive[idx - 1] + t) in joined_lower
            if present:
                hits += 1
        term_coverage = hits / len(distinctive)
    else:
        term_coverage = 1.0

    top_fused_score = float(sources[0].stages.fused.score or sources[0].score or 0.0)

    # Exact code match guarantees sufficient evidence when code was found
    if codes:
        return EvidenceAssessment(
            sufficient=True,
            reason=None,
            confidence=round(max(0.85, top_dense_sim), 4),
            term_coverage=term_coverage,
            top_dense_sim=top_dense_sim,
            top_fused_score=top_fused_score,
        )

    if top_dense_sim < settings.refusal_min_dense_score and term_coverage < 0.75:
        return EvidenceAssessment(
            sufficient=False,
            reason=f"weak_semantic_evidence(sim={top_dense_sim:.3f},cov={term_coverage:.2f})",
            confidence=top_dense_sim,
            term_coverage=term_coverage,
            top_dense_sim=top_dense_sim,
            top_fused_score=top_fused_score,
        )

    if term_coverage < settings.refusal_min_term_coverage and top_dense_sim < 0.72:
        return EvidenceAssessment(
            sufficient=False,
            reason=f"missing_key_concepts(cov={term_coverage:.2f},sim={top_dense_sim:.3f})",
            confidence=top_dense_sim * term_coverage,
            term_coverage=term_coverage,
            top_dense_sim=top_dense_sim,
            top_fused_score=top_fused_score,
        )

    confidence = round(0.6 * top_dense_sim + 0.4 * term_coverage, 4)
    return EvidenceAssessment(
        sufficient=True,
        reason=None,
        confidence=confidence,
        term_coverage=term_coverage,
        top_dense_sim=top_dense_sim,
        top_fused_score=top_fused_score,
    )
