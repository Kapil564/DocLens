from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.core.config import Settings
from app.core.models import SearchRequest
from app.ingestion.chunker import HeadingAwareChunker
from app.ingestion.indexer import IncrementalIndexer
from app.ingestion.loaders import MarkdownFolderLoader
from app.ingestion.parser import MarkdownDocumentParser
from app.retrieval.embeddings import HashEmbeddingProvider
from app.retrieval.pipeline import HybridSearchPipeline
from app.retrieval.postgres_store import PostgresDocumentStore
from app.retrieval.reranker import NoOpRerankerProvider


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def pg_url():
    external_url = os.environ.get("TEST_DATABASE_URL")
    if external_url:
        yield external_url
        return

    port = _free_port()
    env = os.environ.copy()
    env["PG_PORT"] = str(port)
    env["PG_HOST"] = "127.0.0.1"
    env["PGLITE_DATA_DIR"] = "memory://"

    proc = subprocess.Popen(
        ["node", "scripts/pglite_server.mjs"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.time() + 15.0
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.2)
        else:
            out = proc.stdout.read() if proc.stdout else ""
            raise RuntimeError(f"PGlite server failed to start on port {port}: {out}")
        yield f"postgresql://postgres:postgres@127.0.0.1:{port}/postgres"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_incremental_indexing_permissions_and_search_api(pg_url: str, tmp_path: Path) -> None:
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()

    (docs_dir / "public-auth.md").write_text(
        "---\ndoc_id: auth/public\ntitle: Public Auth Guide\nallowed_roles: [public]\n---\n\n"
        "# Public Auth Guide\n\nUse Bearer tokens and rotate keys every 90 days. Error ERR_TOKEN_401 means expired.",
        encoding="utf-8",
    )
    (docs_dir / "admin-only.md").write_text(
        "---\ndoc_id: internal/admin\ntitle: Admin Breakglass\nallowed_roles: [admin]\n---\n\n"
        "# Admin Breakglass\n\nEmergency key revocation endpoint for compromised live tokens.",
        encoding="utf-8",
    )
    (docs_dir / "support-only.md").write_text(
        "---\ndoc_id: internal/support\ntitle: Support Quota Override\nallowed_roles: [support, admin]\n---\n\n"
        "# Support Quota Override\n\nTemporary 48-hour quota override instructions for support engineers.",
        encoding="utf-8",
    )

    store = PostgresDocumentStore(database_url=pg_url)
    store.apply_migrations("migrations/001_init.sql")
    embedder = HashEmbeddingProvider(dimension=384)
    chunker = HeadingAwareChunker(max_tokens=300, min_tokens=20, overlap_tokens=20)

    def run_ingest() -> dict:
        indexer = IncrementalIndexer(
            loader=MarkdownFolderLoader(docs_dir),
            parser=MarkdownDocumentParser(),
            chunker=chunker,
            embedder=embedder,
            store=store,
        )
        return indexer.run(prune_deleted=True).model_dump()

    try:
        # 1. Initial ingest
        r1 = run_ingest()
        assert r1["scanned"] == 3
        assert r1["inserted"] == 3
        assert r1["updated"] == 0
        assert r1["deleted"] == 0

        # 2. Idempotent re-run
        r2 = run_ingest()
        assert r2["unchanged"] == 3
        assert r2["inserted"] == 0
        assert r2["updated"] == 0

        # 3. Update 1 file and delete 1 file
        (docs_dir / "public-auth.md").write_text(
            "---\ndoc_id: auth/public\ntitle: Public Auth Guide\nallowed_roles: [public]\n---\n\n"
            "# Public Auth Guide\n\nUse Bearer tokens and rotate keys every 30 days. Error ERR_TOKEN_401 means expired.",
            encoding="utf-8",
        )
        (docs_dir / "support-only.md").unlink()
        r3 = run_ingest()
        assert r3["updated"] == 1
        assert r3["unchanged"] == 1
        assert r3["deleted"] == 1

        # 4. Permission filtering across all retrieval modes
        pipeline = HybridSearchPipeline(
            store=store,
            embedder=embedder,
            reranker=NoOpRerankerProvider(),
            settings=Settings(
                database_url=pg_url,
                embedding_provider="hash",
                reranker_provider="none",
            ),
        )
        for mode in ("keyword", "dense", "hybrid", "hybrid_rerank"):
            pub_resp = pipeline.search(
                SearchRequest(query="emergency breakglass key revocation", top_k=5, mode=mode, roles=["public"])
            )
            assert all("internal/admin" != item.doc_id for item in pub_resp.results)

            adm_resp = pipeline.search(
                SearchRequest(query="emergency breakglass key revocation", top_k=5, mode=mode, roles=["admin"])
            )
            assert any(item.doc_id == "internal/admin" for item in adm_resp.results)

        # 5. FastAPI POST /search and GET /health
        app = create_app(
            Settings(
                database_url=pg_url,
                embedding_provider="hash",
                reranker_provider="none",
                max_query_length=120,
            )
        )
        with TestClient(app) as client:
            health = client.get("/health")
            assert health.status_code == 200
            assert health.json()["documents_indexed"] == 2

            resp = client.post(
                "/search",
                json={"query": "ERR_TOKEN_401 bearer token", "top_k": 5, "mode": "hybrid_rerank", "roles": ["public"]},
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["request_id"]
            assert body["total_returned"] >= 1
            top = body["results"][0]
            assert top["doc_id"] == "auth/public"
            assert "30 days" in top["content"]
            assert top["stages"]["fused"]["rank"] is not None

            too_long = client.post("/search", json={"query": "x" * 121})
            assert too_long.status_code == 422
    finally:
        store.close()
        shutil.rmtree(docs_dir, ignore_errors=True)
