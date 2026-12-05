from __future__ import annotations

import hashlib
import math
import re
from typing import Sequence

import httpx

from app.core.config import Settings
from app.core.interfaces import EmbeddingProvider

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


class FastEmbedEmbeddingProvider:
    """Local ONNX embedding provider powered by fastembed."""

    def __init__(
        self,
        model_name: str = "BAAI/bge-small-en-v1.5",
        dimension: int = 384,
        batch_size: int = 32,
    ) -> None:
        self._model_name = model_name
        self._dimension = dimension
        self._batch_size = batch_size
        self._model = None

    def _get_model(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=self._model_name)
        return self._model

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def model_name(self) -> str:
        return self._model_name

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._get_model()
        vecs = list(model.passage_embed(list(texts), batch_size=self._batch_size))
        return [v.tolist() for v in vecs]

    def embed_query(self, text: str) -> list[float]:
        model = self._get_model()
        vecs = list(model.query_embed(text))
        return vecs[0].tolist()


class HashEmbeddingProvider:
    """Deterministic unit-norm feature-hashing embedder for fast offline unit tests."""

    def __init__(self, dimension: int = 384) -> None:
        self._dimension = dimension

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def model_name(self) -> str:
        return "deterministic-hash-384"

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self._dimension
        tokens = _TOKEN_RE.findall(text.lower())
        for tok in tokens:
            digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self._dimension
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(x * x for x in vec))
        if norm > 0:
            vec = [x / norm for x in vec]
        else:
            vec[0] = 1.0
        return vec

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class OpenAIEmbeddingProvider:
    """OpenAI-compatible hosted embedding API provider."""

    def __init__(
        self,
        api_key: str,
        model_name: str = "text-embedding-3-small",
        dimension: int = 384,
        base_url: str = "https://api.openai.com/v1",
        timeout_s: float = 15.0,
    ) -> None:
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required for OpenAIEmbeddingProvider")
        self._api_key = api_key
        self._model_name = model_name
        self._dimension = dimension
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def model_name(self) -> str:
        return self._model_name

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        resp = httpx.post(
            f"{self._base_url}/embeddings",
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={
                "model": self._model_name,
                "input": list(texts),
                "dimensions": self._dimension,
            },
            timeout=self._timeout_s,
        )
        resp.raise_for_status()
        data = sorted(resp.json()["data"], key=lambda item: item["index"])
        return [item["embedding"] for item in data]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Construct configured embedding provider."""
    if settings.embedding_provider == "fastembed":
        return FastEmbedEmbeddingProvider(
            model_name=settings.embedding_model,
            dimension=settings.embedding_dim,
            batch_size=settings.embedding_batch_size,
        )
    if settings.embedding_provider == "hash":
        return HashEmbeddingProvider(dimension=settings.embedding_dim)
    if settings.embedding_provider == "openai":
        if settings.self_hosted_only:
            raise PermissionError(
                "SELF_HOSTED_ONLY=true forbids sending text to external OpenAI embeddings API."
            )
        return OpenAIEmbeddingProvider(
            api_key=settings.openai_api_key,
            model_name=settings.embedding_model,
            dimension=settings.embedding_dim,
            base_url=settings.openai_base_url or "https://api.openai.com/v1",
        )
    raise ValueError(f"Unsupported embedding provider: {settings.embedding_provider}")
