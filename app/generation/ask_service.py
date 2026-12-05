from __future__ import annotations

import asyncio
import time
import uuid
from typing import AsyncIterator

from app.core.config import Settings
from app.core.interfaces import EmbeddingProvider, LLMProvider
from app.core.models import (
    AskRequest,
    AskResponse,
    SearchRequest,
    SearchResultItem,
)
from app.generation.citations import validate_citations
from app.generation.guardrails import (
    InputGuardrailError,
    detect_conflicts_and_outdated,
    get_pii_safe_logger,
    redact_pii,
    sanitize_document_text,
    validate_user_query,
)
from app.generation.llm_client import LLMProviderError
from app.generation.prompts import SYSTEM_PROMPT, build_grounded_prompt
from app.generation.refusal import assess_evidence
from app.retrieval.pipeline import HybridSearchPipeline

logger = get_pii_safe_logger(__name__)

REFUSAL_MESSAGE = (
    "I don't know based on the available documentation. "
    "The indexed docs accessible to your role do not contain sufficient evidence to answer this question."
)
FALLBACK_MESSAGE = (
    "Answer generation timed out or failed; showing the highest-ranked documentation sources instead."
)


class AskService:
    """Grounded Q&A service with guardrails, citation validation, refusal gate, and search fallback."""

    def __init__(
        self,
        pipeline: HybridSearchPipeline,
        embedder: EmbeddingProvider,
        llm: LLMProvider,
        settings: Settings,
    ) -> None:
        self.pipeline = pipeline
        self.embedder = embedder
        self.llm = llm
        self.settings = settings

    async def ask_stream(self, request: AskRequest) -> AsyncIterator[tuple[str, dict]]:
        """Execute /ask pipeline and emit SSE (event, data) tuples."""
        t0 = time.perf_counter()
        request_id = str(uuid.uuid4())
        timings: dict[str, float] = {}

        clean_query = validate_user_query(request.query, max_length=self.settings.max_query_length)
        if self.settings.pii_redaction_enabled:
            logger.info("ask_request id=%s roles=%s query=%s", request_id, request.roles, clean_query)

        # 1. Retrieve filtered candidates
        t_ret = time.perf_counter()
        search_resp = self.pipeline.search(
            SearchRequest(
                query=clean_query,
                top_k=request.top_k,
                mode=request.mode,
                roles=request.roles,
                filters=request.filters,
            )
        )
        timings["retrieval"] = round((time.perf_counter() - t_ret) * 1000.0, 2)

        # 2. Sanitize retrieved documents against planted prompt injections & detect outdated/conflicting docs
        sanitized_sources: list[SearchResultItem] = []
        injection_warnings: list[str] = []
        for item in search_resp.results:
            clean_text, warnings = sanitize_document_text(item.content)
            for w in warnings:
                tag = f"{item.chunk_id}:{w}"
                if tag not in injection_warnings:
                    injection_warnings.append(tag)
            sanitized_sources.append(item.model_copy(update={"content": clean_text}))

        ordered_sources, conflicts = detect_conflicts_and_outdated(sanitized_sources)

        yield (
            "sources",
            {
                "request_id": request_id,
                "sources": [s.model_dump(mode="json") for s in ordered_sources],
                "conflicts": [c.model_dump(mode="json") for c in conflicts],
                "injection_warnings": injection_warnings,
            },
        )

        # 3. Evidence / "I don't know" refusal gate
        t_ref = time.perf_counter()
        evidence = assess_evidence(clean_query, ordered_sources, self.embedder, self.settings)
        timings["evidence_check"] = round((time.perf_counter() - t_ref) * 1000.0, 2)

        if not evidence.sufficient:
            timings["total"] = round((time.perf_counter() - t0) * 1000.0, 2)
            yield ("token", {"delta": REFUSAL_MESSAGE})
            resp = AskResponse(
                request_id=request_id,
                query=clean_query,
                status="refused",
                answer=REFUSAL_MESSAGE,
                citations=[],
                citation_valid=True,
                invalid_citations=[],
                refusal_reason=evidence.reason,
                conflicts=conflicts,
                injection_warnings=injection_warnings,
                sources=ordered_sources,
                timings_ms=timings,
            )
            yield ("done", resp.model_dump(mode="json"))
            return

        # 4. Stream grounded LLM answer with timeout + fallback-to-search
        user_prompt = build_grounded_prompt(clean_query, ordered_sources, conflicts)
        t_gen = time.perf_counter()
        chunks_buf: list[str] = []

        try:
            async with asyncio.timeout(self.settings.llm_timeout_s):
                async for delta in self.llm.stream_generate(
                    system_prompt=SYSTEM_PROMPT,
                    user_prompt=user_prompt,
                    max_tokens=self.settings.llm_max_tokens,
                ):
                    if "ttft" not in timings:
                        timings["ttft"] = round((time.perf_counter() - t0) * 1000.0, 2)
                    chunks_buf.append(delta)
                    yield ("token", {"delta": delta})
        except (TimeoutError, asyncio.TimeoutError, LLMProviderError) as exc:
            logger.warning("ask_llm_fallback id=%s err=%s", request_id, redact_pii(str(exc)))
            timings["generation"] = round((time.perf_counter() - t_gen) * 1000.0, 2)
            timings["total"] = round((time.perf_counter() - t0) * 1000.0, 2)
            yield ("token", {"delta": FALLBACK_MESSAGE})
            resp = AskResponse(
                request_id=request_id,
                query=clean_query,
                status="fallback_search",
                answer=FALLBACK_MESSAGE,
                citations=[],
                citation_valid=True,
                invalid_citations=[],
                refusal_reason=f"llm_fallback:{type(exc).__name__}",
                conflicts=conflicts,
                injection_warnings=injection_warnings,
                sources=ordered_sources,
                timings_ms=timings,
            )
            yield ("done", resp.model_dump(mode="json"))
            return

        timings["generation"] = round((time.perf_counter() - t_gen) * 1000.0, 2)
        raw_answer = "".join(chunks_buf).strip()
        is_llm_refusal = raw_answer.lower().startswith("i don't know")

        # 5. Deterministic citation validation against retrieved chunk IDs
        val = validate_citations(raw_answer, ordered_sources, is_refusal=is_llm_refusal)
        timings["total"] = round((time.perf_counter() - t0) * 1000.0, 2)

        if is_llm_refusal or (not val.cleaned_answer):
            resp = AskResponse(
                request_id=request_id,
                query=clean_query,
                status="refused",
                answer=REFUSAL_MESSAGE if not val.cleaned_answer else val.cleaned_answer,
                citations=[],
                citation_valid=True,
                invalid_citations=val.invalid_citations,
                refusal_reason="llm_ungrounded_or_refused",
                conflicts=conflicts,
                injection_warnings=injection_warnings,
                sources=ordered_sources,
                timings_ms=timings,
            )
        else:
            resp = AskResponse(
                request_id=request_id,
                query=clean_query,
                status="answered",
                answer=val.cleaned_answer,
                citations=val.citations,
                citation_valid=val.citation_valid,
                invalid_citations=val.invalid_citations,
                refusal_reason=None,
                conflicts=conflicts,
                injection_warnings=injection_warnings,
                sources=ordered_sources,
                timings_ms=timings,
            )

        yield ("done", resp.model_dump(mode="json"))

    async def ask(self, request: AskRequest) -> AskResponse:
        """Non-streaming helper returning the final validated AskResponse."""
        final_payload: dict | None = None
        async for event, payload in self.ask_stream(request):
            if event == "done":
                final_payload = payload
        if final_payload is None:
            raise InputGuardrailError("Ask stream terminated without producing a final response.")
        return AskResponse.model_validate(final_payload)
