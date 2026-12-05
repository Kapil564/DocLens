from __future__ import annotations

import json
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse

from app.core.models import (
    AskRequest,
    AskResponse,
    FeedbackRequest,
    FeedbackResponse,
    SearchRequest,
    SearchResponse,
)
from app.generation.ask_service import AskService
from app.generation.guardrails import InputGuardrailError, redact_pii
from app.retrieval.pipeline import HybridSearchPipeline

router = APIRouter()
_WEB_DIR = Path(__file__).resolve().parents[2] / "web"


def get_pipeline(request: Request) -> HybridSearchPipeline:
    pipeline = getattr(request.app.state, "pipeline", None)
    if pipeline is None:
        raise HTTPException(status_code=503, detail="Search pipeline not initialized")
    return pipeline


def get_ask_service(request: Request) -> AskService:
    svc = getattr(request.app.state, "ask_service", None)
    if svc is None:
        raise HTTPException(status_code=503, detail="Ask service not initialized")
    return svc


@router.get("/", include_in_schema=False)
def index() -> FileResponse:
    index_path = _WEB_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Search UI not found")
    return FileResponse(index_path)


@router.get("/health")
def health(request: Request) -> dict:
    store = getattr(request.app.state, "store", None)
    if store is None:
        return {"status": "degraded", "db": "uninitialized"}
    try:
        hashes = store.get_document_hashes()
        return {"status": "ok", "documents_indexed": len(hashes)}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database unhealthy: {exc}") from exc


@router.post("/search", response_model=SearchResponse)
def search(
    payload: SearchRequest,
    request: Request,
    pipeline: HybridSearchPipeline = Depends(get_pipeline),
) -> SearchResponse:
    settings = request.app.state.settings
    if len(payload.query) > settings.max_query_length:
        raise HTTPException(
            status_code=422,
            detail=f"Query exceeds max_query_length ({settings.max_query_length})",
        )
    return pipeline.search(payload)


@router.post("/ask", response_model=None)
async def ask(
    payload: AskRequest,
    request: Request,
    ask_service: AskService = Depends(get_ask_service),
):
    settings = request.app.state.settings
    if len(payload.query) > settings.max_query_length:
        raise HTTPException(
            status_code=422,
            detail=f"Query exceeds max_query_length ({settings.max_query_length})",
        )

    if not payload.stream:
        try:
            return await ask_service.ask(payload)
        except InputGuardrailError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    async def event_generator():
        try:
            async for event_name, data in ask_service.ask_stream(payload):
                yield f"event: {event_name}\ndata: {json.dumps(data)}\n\n"
        except InputGuardrailError as exc:
            err = {"detail": str(exc)}
            yield f"event: error\ndata: {json.dumps(err)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/feedback", response_model=FeedbackResponse)
def feedback(payload: FeedbackRequest, request: Request) -> FeedbackResponse:
    store = getattr(request.app.state, "store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Store not initialized")
    settings = request.app.state.settings
    fb_id = str(uuid.uuid4())
    safe_query = redact_pii(payload.query) if settings.pii_redaction_enabled else payload.query
    safe_comment = (
        redact_pii(payload.comment)
        if (payload.comment and settings.pii_redaction_enabled)
        else payload.comment
    )
    store.record_feedback(
        feedback_id=fb_id,
        request_id=payload.request_id,
        query=safe_query,
        rating=payload.rating,
        comment=safe_comment,
        selected_chunk_ids=payload.selected_chunk_ids,
    )
    return FeedbackResponse(feedback_id=fb_id, request_id=payload.request_id, rating=payload.rating)
