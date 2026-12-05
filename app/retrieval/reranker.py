from __future__ import annotations

from typing import Sequence

from app.core.config import Settings
from app.core.interfaces import RerankerProvider


class FastEmbedRerankerProvider:
    """Local ONNX cross-encoder reranker via fastembed TextCrossEncoder."""

    def __init__(self, model_name: str = "BAAI/bge-reranker-base") -> None:
        self._model_name = model_name
        self._model = None

    def _get_model(self):
        if self._model is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            self._model = TextCrossEncoder(model_name=self._model_name)
        return self._model

    @property
    def model_name(self) -> str:
        return self._model_name

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        model = self._get_model()
        return [float(s) for s in model.rerank(query, list(passages))]


class NoOpRerankerProvider:
    """Pass-through reranker used when reranking is disabled."""

    @property
    def model_name(self) -> str:
        return "none"

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        # Preserve incoming order with monotonically decreasing scores
        return [float(len(passages) - i) for i in range(len(passages))]


def build_reranker_provider(settings: Settings) -> RerankerProvider:
    """Construct configured reranker provider."""
    if not settings.reranker_enabled or settings.reranker_provider == "none":
        return NoOpRerankerProvider()
    if settings.reranker_provider == "fastembed":
        return FastEmbedRerankerProvider(model_name=settings.reranker_model)
    raise ValueError(f"Unsupported reranker provider: {settings.reranker_provider}")
