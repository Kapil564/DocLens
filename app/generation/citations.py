from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.models import Citation, SearchResultItem

# Matches inline bracketed chunk IDs like [auth/api-keys#0] or [errors/error-codes#1]
_CITATION_TAG_RE = re.compile(r"\[([A-Za-z0-9_./-]+#\d+)\]")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


@dataclass
class CitationValidationResult:
    cleaned_answer: str
    citations: list[Citation]
    citation_valid: bool
    invalid_citations: list[str]


def extract_citation_ids(text: str) -> list[str]:
    """Extract unique chunk_ids cited in [chunk_id] format preserving appearance order."""
    seen: set[str] = set()
    ordered: list[str] = []
    for cid in _CITATION_TAG_RE.findall(text):
        if cid not in seen:
            seen.add(cid)
            ordered.append(cid)
    return ordered


def validate_citations(
    answer: str,
    sources: list[SearchResultItem],
    is_refusal: bool = False,
) -> CitationValidationResult:
    """Verify every cited [chunk_id] exists in retrieved sources and enforce claim grounding."""
    source_map = {s.chunk_id: s for s in sources}
    cited_ids = extract_citation_ids(answer)

    valid_ids: list[str] = []
    invalid_ids: list[str] = []
    for cid in cited_ids:
        if cid in source_map:
            valid_ids.append(cid)
        else:
            invalid_ids.append(cid)

    if is_refusal:
        return CitationValidationResult(
            cleaned_answer=answer.strip(),
            citations=[],
            citation_valid=len(invalid_ids) == 0,
            invalid_citations=invalid_ids,
        )

    # Strip any hallucinated/invalid citation tags and drop sentences that lost all citations
    cleaned = answer
    for bad_id in invalid_ids:
        cleaned = cleaned.replace(f"[{bad_id}]", "")

    # Ensure every non-empty factual sentence retains at least one valid citation;
    # if an answer had invalid citations, remove ungrounded sentences to guarantee 100% validity.
    if invalid_ids:
        kept_sentences: list[str] = []
        for sent in _SENTENCE_SPLIT_RE.split(cleaned.strip()):
            s = sent.strip()
            if not s:
                continue
            if any(f"[{vid}]" in s for vid in valid_ids):
                kept_sentences.append(s)
        cleaned = " ".join(kept_sentences).strip()

    citations = [
        Citation(
            chunk_id=source_map[cid].chunk_id,
            doc_id=source_map[cid].doc_id,
            source_url=source_map[cid].source_url,
            title=source_map[cid].title,
            section=source_map[cid].section,
            version=source_map[cid].version,
        )
        for cid in valid_ids
    ]

    # Answer is valid only if zero invalid citations remain in cleaned output AND at least one valid citation exists
    remaining_cites = extract_citation_ids(cleaned)
    all_remaining_valid = bool(remaining_cites) and all(cid in source_map for cid in remaining_cites)

    return CitationValidationResult(
        cleaned_answer=cleaned,
        citations=citations,
        citation_valid=all_remaining_valid and len(invalid_ids) == 0,
        invalid_citations=invalid_ids,
    )
