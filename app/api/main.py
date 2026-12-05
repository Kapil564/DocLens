from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from app.api.routes import router
from app.core.config import Settings, get_settings
from app.generation.ask_service import AskService
from app.generation.llm_client import build_llm_provider
from app.retrieval.embeddings import build_embedding_provider
from app.retrieval.pipeline import HybridSearchPipeline
from app.retrieval.postgres_store import PostgresDocumentStore
from app.retrieval.reranker import build_reranker_provider

_WEB_DIR = Path(__file__).resolve().parents[2] / "web"


def create_app(settings: Settings | None = None, llm_override=None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = PostgresDocumentStore(
            database_url=cfg.database_url,
            enable_paradedb_bm25=cfg.enable_paradedb_bm25,
        )
        embedder = build_embedding_provider(cfg)
        reranker = build_reranker_provider(cfg)
        pipeline = HybridSearchPipeline(
            store=store,
            embedder=embedder,
            reranker=reranker,
            settings=cfg,
        )
        llm = llm_override or build_llm_provider(cfg, embedder=embedder)
        ask_service = AskService(
            pipeline=pipeline,
            embedder=embedder,
            llm=llm,
            settings=cfg,
        )
        app.state.settings = cfg
        app.state.store = store
        app.state.pipeline = pipeline
        app.state.ask_service = ask_service
        try:
            yield
        finally:
            store.close()

    app = FastAPI(
        title="Hybrid RAG Docs Search",
        version="0.2.0",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
        return response

    app.include_router(router)
    if _WEB_DIR.exists():
        app.mount("/web", StaticFiles(directory=str(_WEB_DIR)), name="web")
    return app


app = create_app()
