from __future__ import annotations

from app.core.models import RawDocument
from app.ingestion.chunker import HeadingAwareChunker
from app.ingestion.parser import MarkdownDocumentParser


def test_heading_hierarchy_and_context_header() -> None:
    raw = RawDocument(
        doc_id="auth/test",
        source_url="/docs/auth/test",
        raw_text=(
            "# Auth Guide\n\n"
            "Intro paragraph explaining overview.\n\n"
            "## RBAC\n\n"
            "Details about built-in roles.\n\n"
            "### Custom Policies\n\n"
            "JSON deny rules override allow rules.\n"
        ),
        allowed_roles=["public"],
    )
    parsed = MarkdownDocumentParser().parse(raw)
    chunks = HeadingAwareChunker(max_tokens=120, min_tokens=10, overlap_tokens=0).chunk(parsed)

    assert len(chunks) >= 2
    assert chunks[0].chunk_id == "auth/test#0"
    assert chunks[0].heading_path[0] == "Auth Guide"
    assert any("Custom Policies" in c.heading_path for c in chunks)
    for ch in chunks:
        assert "[Doc: Auth Guide | Section:" in ch.content


def test_never_splits_code_blocks_or_tables() -> None:
    code_lines = "\n".join(f"print('line {i} value')" for i in range(25))
    table_rows = "\n".join(f"| ERR_{400+i} | {400+i} | Description row number {i} |" for i in range(18))
    raw = RawDocument(
        doc_id="errors/big",
        source_url="/docs/errors/big",
        raw_text=(
            "# Big Reference\n\n"
            "## Code Example\n\n"
            f"```python\n{code_lines}\n```\n\n"
            "## Error Table\n\n"
            "| Code | Status | Description |\n"
            "|---|---|---|\n"
            f"{table_rows}\n"
        ),
    )
    parsed = MarkdownDocumentParser().parse(raw)
    chunks = HeadingAwareChunker(max_tokens=140, min_tokens=20, overlap_tokens=20).chunk(parsed)

    code_chunks = [c for c in chunks if "print('line 0 value')" in c.content]
    assert len(code_chunks) == 1
    assert "```python" in code_chunks[0].content
    assert "print('line 24 value')" in code_chunks[0].content
    assert code_chunks[0].content.count("```") == 2

    table_chunks = [c for c in chunks if "ERR_400" in c.content]
    assert len(table_chunks) == 1
    assert "ERR_417" in table_chunks[0].content


def test_parser_strips_comments_and_hashes_permissions() -> None:
    base = RawDocument(
        doc_id="sec/doc",
        source_url="/docs/sec/doc",
        raw_text="# Secret\n<!-- hidden comment -->\nBody\u200b text.",
        allowed_roles=["public"],
    )
    restricted = base.model_copy(update={"allowed_roles": ["admin"]})

    parser = MarkdownDocumentParser()
    p1 = parser.parse(base)
    p2 = parser.parse(restricted)

    assert "hidden comment" not in p1.body
    assert "\u200b" not in p1.body
    assert p1.content_hash != p2.content_hash
