from __future__ import annotations

import asyncio
import json
import math
import re
from dataclasses import dataclass
from typing import AsyncIterator

import httpx

from app.core.config import Settings
from app.core.interfaces import EmbeddingProvider, LLMProvider

_DOC_BLOCK_RE = re.compile(
    r'<doc\s+id="([^"]+)"\s+title="([^"]*)"\s+section="([^"]*)"\s+version="([^"]*)"\s+deprecated="([^"]*)">\n(.*?)\n</doc>',
    re.DOTALL,
)
_USER_Q_RE = re.compile(r"User Question:\s*(.+?)\nProvide a concise", re.DOTALL)
_CONFLICT_RE = re.compile(r"<conflict_notes>\n(.*?)\n</conflict_notes>", re.DOTALL)
_WORD_RE = re.compile(r"[a-z0-9_/-]{2,}")
_CODE_TOKEN_RE = re.compile(r"\b(?:[A-Z]{2,}[_-][A-Z0-9_-]+|[A-Z]+-\d+)\b")


class LLMProviderError(RuntimeError):
    """Raised when an upstream LLM call fails."""


class LLMTimeoutError(LLMProviderError):
    """Raised when an upstream LLM call exceeds its timeout budget."""


@dataclass
class _ParsedDocBlock:
    chunk_id: str
    title: str
    section: str
    version: str
    deprecated: bool
    content: str


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _extract_candidate_sentences(block: _ParsedDocBlock) -> list[str]:
    """Convert markdown paragraphs and table rows into clean factual statements."""
    statements: list[str] = []
    lines = block.content.split("\n")
    in_code = False
    code_buf: list[str] = []

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("[Doc:") and line.endswith("]"):
            continue
        if line == "[FILTERED_UNTRUSTED_DIRECTIVE]":
            continue
        if line.startswith("```"):
            if in_code:
                if code_buf:
                    snippet = " ".join(code_buf[:4])
                    statements.append(f"Example (`{block.section}`): `{snippet}`")
                code_buf = []
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code_buf.append(line)
            continue
        if line.startswith("#") or line.startswith("> Note:"):
            if line.startswith("> Note:"):
                statements.append(line.lstrip("> ").strip())
            continue
        # Convert Markdown table row to readable factual line (skip separator |---|)
        if line.startswith("|") and line.endswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(set(c) <= {"-", ":"} for c in cells if c):
                continue
            if any(c.lower() in {"error code", "plan tier", "language", "area", "region code", "role"} for c in cells):
                continue
            joined = " — ".join(c for c in cells if c)
            if joined:
                statements.append(joined)
            continue
        # Split prose paragraph into sentences
        clean_line = line.lstrip("-* ").strip()
        for sent in re.split(r"(?<=[.!?])\s+", clean_line):
            s = sent.strip()
            if len(s) >= 20:
                statements.append(s)

    return statements


class OpenAICompatibleLLMProvider:
    """Async streaming OpenAI-compatible chat completions client (OpenAI, vLLM, Ollama)."""

    def __init__(
        self,
        api_key: str,
        model_name: str,
        base_url: str = "https://api.openai.com/v1",
        timeout_s: float = 8.0,
        temperature: float = 0.0,
    ) -> None:
        self._api_key = api_key or "not-required"
        self._model_name = model_name
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s
        self._temperature = temperature

    @property
    def model_name(self) -> str:
        return self._model_name

    async def stream_generate(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 700,
    ) -> AsyncIterator[str]:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model_name,
            "temperature": self._temperature,
            "max_tokens": max_tokens,
            "stream": True,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout_s) as client:
                async with client.stream(
                    "POST",
                    f"{self._base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                ) as resp:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", errors="ignore")
                        raise LLMProviderError(f"LLM API HTTP {resp.status_code}: {body[:200]}")
                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        chunk = json.loads(data_str)
                        choices = chunk.get("choices") or []
                        if choices:
                            delta = choices[0].get("delta", {}).get("content")
                            if delta:
                                yield delta
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"LLM request timed out after {self._timeout_s}s") from exc
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"LLM HTTP error: {exc}") from exc


class ExtractiveGroundedLLMProvider:
    """Zero-egress, deterministic grounded synthesizer with strict [chunk_id] citations."""

    def __init__(self, embedder: EmbeddingProvider, model_name: str = "local-grounded-extractive-v1") -> None:
        self._embedder = embedder
        self._model_name = model_name

    @property
    def model_name(self) -> str:
        return self._model_name

    async def stream_generate(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 700,
    ) -> AsyncIterator[str]:
        blocks = [
            _ParsedDocBlock(
                chunk_id=m.group(1),
                title=m.group(2),
                section=m.group(3),
                version=m.group(4),
                deprecated=(m.group(5).lower() == "true"),
                content=m.group(6),
            )
            for m in _DOC_BLOCK_RE.finditer(user_prompt)
        ]
        q_match = _USER_Q_RE.search(user_prompt)
        query = q_match.group(1).strip() if q_match else ""
        conflict_match = _CONFLICT_RE.search(user_prompt)

        if not blocks or not query:
            text = "I don't know based on the available documentation."
            for token in text.split(" "):
                yield token + " "
                await asyncio.sleep(0)
            return

        q_vec = self._embedder.embed_query(query)
        q_terms = set(_WORD_RE.findall(query.lower()))
        q_codes = [c.lower() for c in _CODE_TOKEN_RE.findall(query)]

        candidates: list[tuple[float, int, str, str]] = []
        all_texts: list[str] = []
        raw_meta: list[tuple[int, _ParsedDocBlock, str]] = []

        for doc_rank, blk in enumerate(blocks):
            for sent in _extract_candidate_sentences(blk):
                raw_meta.append((doc_rank, blk, sent))
                all_texts.append(f"{blk.title} - {blk.section}: {sent}")

        if not all_texts:
            text = f"Based on {blocks[0].title}, see section {blocks[0].section} [{blocks[0].chunk_id}]."
            for word in text.split(" "):
                yield word + " "
                await asyncio.sleep(0)
            return

        s_vecs = self._embedder.embed_documents(all_texts)
        for (doc_rank, blk, sent), s_vec in zip(raw_meta, s_vecs, strict=True):
            sim = _cosine(q_vec, s_vec)
            s_lower = sent.lower()
            s_terms = set(_WORD_RE.findall(s_lower))
            overlap = len(q_terms & s_terms) / max(1, len(q_terms))
            code_bonus = 0.35 if any(c in s_lower for c in q_codes) else 0.0
            deprecated_penalty = -0.25 if blk.deprecated else 0.0
            rank_bonus = max(0.0, 0.12 - 0.02 * doc_rank)
            score = sim + 0.45 * overlap + code_bonus + rank_bonus + deprecated_penalty
            candidates.append((score, doc_rank, blk.chunk_id, sent))

        candidates.sort(key=lambda x: (-x[0], x[1], x[2]))

        # Select up to 3 diverse high-scoring sentences across distinct docs first, then fill
        chosen: list[tuple[str, str]] = []
        seen_docs: set[str] = set()
        seen_sents: set[str] = set()

        for _, _, cid, sent in candidates:
            doc_id = cid.split("#")[0]
            norm = sent.lower()[:80]
            if norm in seen_sents or doc_id in seen_docs:
                continue
            chosen.append((sent, cid))
            seen_docs.add(doc_id)
            seen_sents.add(norm)
            if len(chosen) >= 3:
                break

        if len(chosen) < 3:
            for _, _, cid, sent in candidates:
                norm = sent.lower()[:80]
                if norm in seen_sents:
                    continue
                chosen.append((sent, cid))
                seen_sents.add(norm)
                if len(chosen) >= 3:
                    break

        parts: list[str] = []
        for sent, cid in chosen:
            clean_s = sent.rstrip(".")
            parts.append(f"{clean_s} [{cid}].")

        if conflict_match:
            first_note = conflict_match.group(1).strip().splitlines()[0].lstrip("- ").strip()
            # Cite the first non-deprecated chunk (or first chunk) for the deprecation/conflict note
            ref_cid = next((b.chunk_id for b in blocks if not b.deprecated), blocks[0].chunk_id)
            parts.append(f"Note: {first_note} [{ref_cid}].")

        final_answer = " ".join(parts)
        words = final_answer.split(" ")
        for idx, word in enumerate(words):
            suffix = "" if idx == len(words) - 1 else " "
            yield word + suffix
            await asyncio.sleep(0)


def build_llm_provider(settings: Settings, embedder: EmbeddingProvider) -> LLMProvider:
    """Construct configured LLM provider."""
    if settings.llm_provider == "local_grounded":
        return ExtractiveGroundedLLMProvider(embedder=embedder, model_name=settings.llm_model)
    if settings.llm_provider == "openai":
        if settings.self_hosted_only and (
            not settings.llm_base_url or "api.openai.com" in settings.llm_base_url
        ):
            raise PermissionError(
                "SELF_HOSTED_ONLY=true forbids sending retrieved docs to external OpenAI API."
            )
        api_key = settings.llm_api_key or settings.openai_api_key
        base_url = settings.llm_base_url or settings.openai_base_url or "https://api.openai.com/v1"
        return OpenAICompatibleLLMProvider(
            api_key=api_key,
            model_name=settings.llm_model,
            base_url=base_url,
            timeout_s=settings.llm_timeout_s,
        )
    raise ValueError(f"Unsupported llm_provider: {settings.llm_provider}")
