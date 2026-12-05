from __future__ import annotations

from datetime import datetime, timezone

from app.core.interfaces import (
    Chunker,
    DocumentLoader,
    DocumentParser,
    DocumentStore,
    EmbeddingProvider,
)
from app.core.models import IngestionReport


class IncrementalIndexer:
    """Coordinates loading, parsing, diffing, chunking, embedding, and DB sync."""

    def __init__(
        self,
        loader: DocumentLoader,
        parser: DocumentParser,
        chunker: Chunker,
        embedder: EmbeddingProvider,
        store: DocumentStore,
    ) -> None:
        self.loader = loader
        self.parser = parser
        self.chunker = chunker
        self.embedder = embedder
        self.store = store

    def run(self, prune_deleted: bool = True) -> IngestionReport:
        report = IngestionReport(timestamp=datetime.now(timezone.utc))
        raw_docs = self.loader.load()
        report.scanned = len(raw_docs)

        existing_hashes = self.store.get_document_hashes()
        seen_ids: set[str] = set()

        for raw in raw_docs:
            try:
                parsed = self.parser.parse(raw)
                seen_ids.add(parsed.doc_id)

                old_hash = existing_hashes.get(parsed.doc_id)
                if old_hash == parsed.content_hash:
                    report.unchanged += 1
                    continue

                chunks = self.chunker.chunk(parsed)
                if chunks:
                    texts = [
                        f"{parsed.title} - {' > '.join(c.heading_path)}\n{c.content}"
                        for c in chunks
                    ]
                    vectors = self.embedder.embed_documents(texts)
                    for chunk, vec in zip(chunks, vectors, strict=True):
                        chunk.embedding = vec

                self.store.upsert_document(parsed, chunks)
                report.chunks_written += len(chunks)
                if old_hash is None:
                    report.inserted += 1
                else:
                    report.updated += 1
            except Exception as exc:
                report.errors.append(f"{raw.doc_id}: {exc}")

        if prune_deleted:
            removed_ids = sorted(set(existing_hashes.keys()) - seen_ids)
            if removed_ids:
                report.deleted = self.store.delete_documents(removed_ids)

        return report
