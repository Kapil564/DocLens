from __future__ import annotations

import hashlib
import json
import re

from app.core.models import ParsedDocument, RawDocument

_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_MULTI_BLANK_RE = re.compile(r"\n{3,}")
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
_H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)


class MarkdownDocumentParser:
    """Cleans raw Markdown text, normalizes metadata, and computes SHA-256 content_hash."""

    def parse(self, raw: RawDocument) -> ParsedDocument:
        text = raw.raw_text.replace("\r\n", "\n").replace("\r", "\n")
        text = _ZERO_WIDTH_RE.sub("", text)
        text = _HTML_COMMENT_RE.sub("", text)
        lines = [line.rstrip() for line in text.split("\n")]
        cleaned_body = _MULTI_BLANK_RE.sub("\n\n", "\n".join(lines)).strip()

        title = raw.frontmatter.get("title")
        if not title:
            h1_match = _H1_RE.search(cleaned_body)
            title = h1_match.group(1).strip() if h1_match else raw.default_title or raw.doc_id
        title = str(title).strip()

        roles = sorted(set(raw.allowed_roles or ["public"]))
        extra_meta = {
            k: v
            for k, v in raw.frontmatter.items()
            if k not in {"doc_id", "title", "url", "source_url", "version", "allowed_roles", "permissions"}
        }

        hash_payload = json.dumps(
            {
                "doc_id": raw.doc_id,
                "source_url": raw.source_url,
                "title": title,
                "version": raw.version,
                "allowed_roles": roles,
                "body": cleaned_body,
                "metadata": extra_meta,
            },
            sort_keys=True,
            default=str,
        )
        content_hash = hashlib.sha256(hash_payload.encode("utf-8")).hexdigest()

        return ParsedDocument(
            doc_id=raw.doc_id,
            source_url=raw.source_url,
            title=title,
            body=cleaned_body,
            version=raw.version,
            allowed_roles=roles,
            content_hash=content_hash,
            metadata=extra_meta,
        )
