from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.core.config import get_settings
from app.ingestion.chunker import HeadingAwareChunker
from app.ingestion.indexer import IncrementalIndexer
from app.ingestion.loaders import MarkdownFolderLoader
from app.ingestion.parser import MarkdownDocumentParser
from app.retrieval.embeddings import build_embedding_provider
from app.retrieval.postgres_store import PostgresDocumentStore


def main() -> None:
    parser = argparse.ArgumentParser(description="Hybrid RAG ingestion CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    mig = sub.add_parser("migrate", help="Apply database migrations")
    mig.add_argument("--sql", default=None)

    ing = sub.add_parser("ingest", help="Incrementally ingest markdown docs")
    ing.add_argument("--path", default=None)
    ing.add_argument("--no-prune", action="store_true")

    args = parser.parse_args()
    settings = get_settings()
    store = PostgresDocumentStore(
        database_url=settings.database_url,
        enable_paradedb_bm25=settings.enable_paradedb_bm25,
    )

    try:
        if args.command == "migrate":
            sql_files = [Path(args.sql)] if args.sql else sorted(Path("migrations").glob("*.sql"))
            for sql_file in sql_files:
                store.apply_migrations(sql_file)
                print(f"Applied migration: {sql_file}")
        elif args.command == "ingest":
            docs_path = args.path or settings.docs_path
            indexer = IncrementalIndexer(
                loader=MarkdownFolderLoader(docs_path),
                parser=MarkdownDocumentParser(),
                chunker=HeadingAwareChunker(
                    max_tokens=settings.chunk_max_tokens,
                    min_tokens=settings.chunk_min_tokens,
                    overlap_tokens=settings.chunk_overlap_tokens,
                ),
                embedder=build_embedding_provider(settings),
                store=store,
            )
            report = indexer.run(prune_deleted=not args.no_prune)
            print(json.dumps(report.model_dump(mode="json"), indent=2))
    finally:
        store.close()


if __name__ == "__main__":
    main()
