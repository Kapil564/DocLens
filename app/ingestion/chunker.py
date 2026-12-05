from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from app.core.models import Chunk, ParsedDocument

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_FENCE_RE = re.compile(r"^(`{3,}|~{3,})(.*)$")
_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
_TOKEN_RE = re.compile(r"\S+")


def estimate_tokens(text: str) -> int:
    """Fast deterministic token approximation (~1.3x whitespace words)."""
    words = len(_TOKEN_RE.findall(text))
    return max(1, int(round(words * 1.3))) if words else 0


@dataclass
class _Block:
    kind: str  # "heading" | "code" | "table" | "paragraph"
    text: str
    heading_level: int = 0
    heading_text: str = ""


def _split_markdown_blocks(body: str) -> list[_Block]:
    """Parse Markdown into atomic blocks without ever splitting inside code fences or tables."""
    lines = body.split("\n")
    blocks: list[_Block] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # 1. Fenced code block
        fence_match = _FENCE_RE.match(stripped)
        if fence_match:
            fence_char = fence_match.group(1)[0]
            fence_len = len(fence_match.group(1))
            code_lines = [line]
            i += 1
            while i < n:
                code_lines.append(lines[i])
                end_match = _FENCE_RE.match(lines[i].strip())
                if (
                    end_match
                    and end_match.group(1)[0] == fence_char
                    and len(end_match.group(1)) >= fence_len
                    and not end_match.group(2).strip()
                ):
                    i += 1
                    break
                i += 1
            blocks.append(_Block(kind="code", text="\n".join(code_lines)))
            continue

        # 2. Heading
        heading_match = _HEADING_RE.match(stripped)
        if heading_match:
            level = len(heading_match.group(1))
            title = heading_match.group(2).strip()
            blocks.append(
                _Block(
                    kind="heading",
                    text=stripped,
                    heading_level=level,
                    heading_text=title,
                )
            )
            i += 1
            continue

        # 3. Markdown table (keep contiguous pipe rows together)
        if _TABLE_ROW_RE.match(line):
            table_lines = [line]
            i += 1
            while i < n and _TABLE_ROW_RE.match(lines[i]):
                table_lines.append(lines[i])
                i += 1
            blocks.append(_Block(kind="table", text="\n".join(table_lines)))
            continue

        # 4. Paragraph / list block (until blank line or special block start)
        para_lines = [line]
        i += 1
        while i < n:
            nxt = lines[i]
            nxt_stripped = nxt.strip()
            if not nxt_stripped:
                break
            if _FENCE_RE.match(nxt_stripped) or _HEADING_RE.match(nxt_stripped) or _TABLE_ROW_RE.match(nxt):
                break
            para_lines.append(nxt)
            i += 1
        blocks.append(_Block(kind="paragraph", text="\n".join(para_lines)))

    return blocks


@dataclass
class _SectionBuffer:
    heading_path: list[str]
    blocks: list[_Block]


class HeadingAwareChunker:
    """Splits Markdown documents along heading boundaries while keeping tables and code blocks intact."""

    def __init__(
        self,
        max_tokens: int = 450,
        min_tokens: int = 80,
        overlap_tokens: int = 50,
    ) -> None:
        self.max_tokens = max_tokens
        self.min_tokens = min_tokens
        self.overlap_tokens = overlap_tokens

    def chunk(self, doc: ParsedDocument) -> list[Chunk]:
        blocks = _split_markdown_blocks(doc.body)
        if not blocks:
            return []

        # Group blocks into heading-scoped sections
        sections: list[_SectionBuffer] = []
        heading_stack: list[tuple[int, str]] = []
        current_blocks: list[_Block] = []

        def current_path() -> list[str]:
            return [text for _, text in heading_stack]

        for block in blocks:
            if block.kind == "heading":
                if current_blocks:
                    sections.append(_SectionBuffer(heading_path=current_path(), blocks=current_blocks))
                    current_blocks = []
                while heading_stack and heading_stack[-1][0] >= block.heading_level:
                    heading_stack.pop()
                heading_stack.append((block.heading_level, block.heading_text))
                current_blocks.append(block)
            else:
                current_blocks.append(block)

        if current_blocks:
            sections.append(_SectionBuffer(heading_path=current_path(), blocks=current_blocks))

        # Emit chunks per section, packing blocks up to max_tokens without splitting tables/code
        raw_chunks: list[tuple[list[str], str]] = []
        for sec in sections:
            path = sec.heading_path or [doc.title]
            sec_header = f"[Doc: {doc.title} | Section: {' > '.join(path)}]"
            sec_chunks = self._pack_section(sec.blocks, sec_header)
            for chunk_text in sec_chunks:
                raw_chunks.append((path, chunk_text))

        # Merge tiny trailing/stub chunks into adjacent chunk when under min_tokens & same top section
        merged: list[tuple[list[str], str]] = []
        for path, text in raw_chunks:
            if (
                merged
                and estimate_tokens(text) < self.min_tokens
                and estimate_tokens(merged[-1][1]) + estimate_tokens(text) <= self.max_tokens
                and merged[-1][0][0] == path[0]
            ):
                prev_path, prev_text = merged[-1]
                merged[-1] = (prev_path, f"{prev_text}\n\n{text}")
            else:
                merged.append((path, text))

        chunks: list[Chunk] = []
        for idx, (path, text) in enumerate(merged):
            section_name = path[-1] if path else doc.title
            chunk_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
            chunks.append(
                Chunk(
                    chunk_id=f"{doc.doc_id}#{idx}",
                    doc_id=doc.doc_id,
                    chunk_index=idx,
                    source_url=doc.source_url,
                    title=doc.title,
                    section=section_name,
                    heading_path=path,
                    version=doc.version,
                    allowed_roles=doc.allowed_roles,
                    content=text,
                    token_count=estimate_tokens(text),
                    content_hash=chunk_hash,
                    metadata=doc.metadata,
                )
            )
        return chunks

    def _pack_section(self, blocks: list[_Block], sec_header: str) -> list[str]:
        """Pack blocks within one section into <= max_tokens chunks with optional paragraph overlap."""
        header_tokens = estimate_tokens(sec_header)
        budget = max(64, self.max_tokens - header_tokens)

        packed: list[str] = []
        current_parts: list[str] = []
        current_tokens = 0

        def flush() -> None:
            nonlocal current_parts, current_tokens
            if not current_parts:
                return
            body = "\n\n".join(current_parts)
            packed.append(f"{sec_header}\n{body}")
            # Carry trailing paragraph as overlap if next chunk continues this section
            if self.overlap_tokens > 0 and len(current_parts) > 1:
                tail = current_parts[-1]
                if estimate_tokens(tail) <= self.overlap_tokens:
                    current_parts = [tail]
                    current_tokens = estimate_tokens(tail)
                    return
            current_parts = []
            current_tokens = 0

        for block in blocks:
            b_tokens = estimate_tokens(block.text)

            # Oversized single paragraph: split by sentence/line boundaries (never split code/table unless massive)
            if b_tokens > budget and block.kind == "paragraph":
                if current_parts:
                    flush()
                    current_parts = []
                    current_tokens = 0
                for piece in self._split_long_paragraph(block.text, budget):
                    packed.append(f"{sec_header}\n{piece}")
                continue

            if current_parts and current_tokens + b_tokens > budget:
                flush()
                # Avoid carrying just a heading into overlap if heading was the only thing
                if len(current_parts) == 1 and current_parts[0].startswith("#"):
                    current_parts = []
                    current_tokens = 0

            current_parts.append(block.text)
            current_tokens += b_tokens

        if current_parts:
            body = "\n\n".join(current_parts)
            packed.append(f"{sec_header}\n{body}")

        return packed

    def _split_long_paragraph(self, text: str, budget: int) -> list[str]:
        sentences = re.split(r"(?<=[.!?])\s+", text.strip())
        pieces: list[str] = []
        buf: list[str] = []
        buf_tokens = 0

        for sent in sentences:
            s_tokens = estimate_tokens(sent)
            if buf and buf_tokens + s_tokens > budget:
                pieces.append(" ".join(buf))
                buf = [sent]
                buf_tokens = s_tokens
            else:
                buf.append(sent)
                buf_tokens += s_tokens

        if buf:
            pieces.append(" ".join(buf))
        return pieces
