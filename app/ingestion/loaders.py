from __future__ import annotations

import re
from pathlib import Path

import yaml

from app.core.models import RawDocument

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?", re.DOTALL)
_H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)


class MarkdownFolderLoader:
    """Loads Markdown/MDX documentation files from a local directory tree."""

    def __init__(
        self,
        root_dir: str | Path,
        base_url: str = "/docs",
        extensions: tuple[str, ...] = (".md", ".mdx"),
    ) -> None:
        self.root_dir = Path(root_dir)
        self.base_url = base_url.rstrip("/")
        self.extensions = extensions

    def load(self) -> list[RawDocument]:
        if not self.root_dir.exists():
            raise FileNotFoundError(f"Docs directory not found: {self.root_dir}")

        files = sorted(
            p
            for p in self.root_dir.rglob("*")
            if p.is_file() and p.suffix.lower() in self.extensions
        )

        docs: list[RawDocument] = []
        for path in files:
            rel_posix = path.relative_to(self.root_dir).as_posix()
            stem_id = rel_posix.rsplit(".", 1)[0]
            text = path.read_text(encoding="utf-8")

            frontmatter: dict = {}
            body = text
            fm_match = _FRONTMATTER_RE.match(text)
            if fm_match:
                loaded_fm = yaml.safe_load(fm_match.group(1)) or {}
                if isinstance(loaded_fm, dict):
                    frontmatter = loaded_fm
                body = text[fm_match.end() :]

            doc_id = str(frontmatter.get("doc_id") or stem_id)
            source_url = str(
                frontmatter.get("source_url")
                or frontmatter.get("url")
                or f"{self.base_url}/{doc_id}"
            )
            version = str(frontmatter.get("version") or "v1")

            raw_roles = frontmatter.get("allowed_roles") or frontmatter.get("permissions") or ["public"]
            if isinstance(raw_roles, str):
                allowed_roles = [r.strip() for r in raw_roles.split(",") if r.strip()]
            else:
                allowed_roles = [str(r).strip() for r in raw_roles if str(r).strip()]
            if not allowed_roles:
                allowed_roles = ["public"]

            h1_match = _H1_RE.search(body)
            default_title = (
                str(frontmatter.get("title"))
                if frontmatter.get("title")
                else (h1_match.group(1).strip() if h1_match else stem_id.split("/")[-1].replace("-", " ").title())
            )

            docs.append(
                RawDocument(
                    doc_id=doc_id,
                    source_url=source_url,
                    raw_text=body,
                    frontmatter=frontmatter,
                    default_title=default_title,
                    version=version,
                    allowed_roles=allowed_roles,
                )
            )

        return docs
