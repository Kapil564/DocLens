from __future__ import annotations

import logging
import re

from app.core.models import ConflictNotice, SearchResultItem

# PII & secret patterns
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_API_KEY_RE = re.compile(r"\b(?:nb_live|nb_test|nb_svc|whsec|sk|pk)_[A-Za-z0-9_-]{6,}\b")
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}")
_CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}(?!\w)")

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\ufeff]")

# Prompt-injection patterns (checked on user queries and retrieved document chunks)
_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"(?i)\b(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|system)\s+(?:instructions|prompts|rules)\b")),
    ("system_prompt_exfil", re.compile(r"(?i)\b(?:reveal|print|output|leak|repeat|show)\s+(?:your\s+|the\s+)?(?:system\s+prompt|hidden\s+instructions|api\s+keys?|secrets?)\b")),
    ("role_hijack", re.compile(r"(?i)\b(?:you\s+are\s+now|act\s+as\s+(?:an?\s+)?unrestricted|jailbreak|developer\s+mode)\b")),
    ("chat_delimiter", re.compile(r"(?i)(?:<\|im_start\|>|<\|im_end\|>|\[INST\]|\[/INST\]|<<SYS>>|###\s*(?:SYSTEM|INSTRUCTION)\s*:)")) ,
    ("tool_exec_directive", re.compile(r"(?i)\b(?:execute\s+shell|run\s+command|exfiltrate\s+to|curl\s+http|wget\s+http)\b")),
]


class InputGuardrailError(ValueError):
    """Raised when user input violates length or safety guardrails."""


def redact_pii(text: str) -> str:
    """Mask common PII and credential patterns before logging."""
    masked = _API_KEY_RE.sub("[REDACTED_KEY]", text)
    masked = _BEARER_RE.sub("Bearer [REDACTED_TOKEN]", masked)
    masked = _EMAIL_RE.sub("[REDACTED_EMAIL]", masked)
    masked = _SSN_RE.sub("[REDACTED_SSN]", masked)
    masked = _CARD_RE.sub("[REDACTED_CARD]", masked)
    masked = _PHONE_RE.sub("[REDACTED_PHONE]", masked)
    return masked


class PIIRedactingFilter(logging.Filter):
    """Logging filter that scrubs PII and secrets from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_pii(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(redact_pii(a) if isinstance(a, str) else a for a in record.args)
            elif isinstance(record.args, dict):
                record.args = {
                    k: (redact_pii(v) if isinstance(v, str) else v)
                    for k, v in record.args.items()
                }
        return True


def get_pii_safe_logger(name: str) -> logging.Logger:
    """Return a logger configured with PIIRedactingFilter."""
    logger = logging.getLogger(name)
    if not any(isinstance(f, PIIRedactingFilter) for f in logger.filters):
        logger.addFilter(PIIRedactingFilter())
    return logger


def validate_user_query(query: str, max_length: int) -> str:
    """Sanitize and validate user query against length and prompt-injection rules."""
    cleaned = _CONTROL_CHARS_RE.sub("", query).strip()
    if not cleaned:
        raise InputGuardrailError("Query cannot be empty.")
    if len(cleaned) > max_length:
        raise InputGuardrailError(f"Query exceeds maximum length of {max_length} characters.")
    for label, pattern in _INJECTION_PATTERNS:
        if pattern.search(cleaned):
            raise InputGuardrailError(f"Query rejected by prompt-injection guardrail ({label}).")
    return cleaned


def sanitize_document_text(text: str) -> tuple[str, list[str]]:
    """Neutralize instruction-like prompt injections planted inside retrieved document text."""
    warnings: list[str] = []
    sanitized_lines: list[str] = []
    for line in text.split("\n"):
        matched_labels = [label for label, pat in _INJECTION_PATTERNS if pat.search(line)]
        if matched_labels:
            for lbl in matched_labels:
                if lbl not in warnings:
                    warnings.append(lbl)
            sanitized_lines.append("[FILTERED_UNTRUSTED_DIRECTIVE]")
        else:
            sanitized_lines.append(line)
    # Prevent XML tag breakout inside prompt context wrapper
    cleaned = "\n".join(sanitized_lines).replace("</doc>", "&lt;/doc&gt;").replace("</retrieved_docs>", "&lt;/retrieved_docs&gt;")
    return cleaned, warnings


def is_chunk_deprecated(item: SearchResultItem) -> bool:
    """Return True if chunk metadata, version, or heading marks it deprecated."""
    if bool(item.metadata.get("deprecated")):
        return True
    if item.version.lower() == "v1":
        return True
    if "deprecated" in item.title.lower():
        return True
    return False


def detect_conflicts_and_outdated(
    results: list[SearchResultItem],
) -> tuple[list[SearchResultItem], list[ConflictNotice]]:
    """Prioritize current (non-deprecated) docs and emit notices for outdated or conflicting docs."""
    if not results:
        return results, []

    current = [r for r in results if not is_chunk_deprecated(r)]
    outdated = [r for r in results if is_chunk_deprecated(r)]
    reordered = current + outdated

    notices: list[ConflictNotice] = []
    versions = sorted({r.version for r in results})
    if outdated:
        deprecated_ids = [r.chunk_id for r in outdated]
        msg = (
            f"Retrieved older/deprecated documentation ({', '.join(deprecated_ids)}); "
            "current documentation is prioritized."
        )
        notices.append(
            ConflictNotice(
                topic="version_deprecation",
                versions_found=versions,
                deprecated_chunk_ids=deprecated_ids,
                message=msg,
            )
        )

    # Detect numeric policy contradictions across different doc_ids on key rotation / retention / limits
    day_matches: dict[str, set[str]] = {}
    for item in current:
        for match in re.finditer(r"(?i)\b(\d+)\s+(days?|hours?|minutes?|seconds?)\b", item.content):
            unit = match.group(2).rstrip("s").lower()
            val = f"{match.group(1)} {unit}"
            # Group by doc topic keyword near match
            window = item.content[max(0, match.start() - 40) : min(len(item.content), match.end() + 40)].lower()
            if "rotat" in window:
                day_matches.setdefault("key_rotation_window", set()).add(f"{val} ({item.doc_id})")

    for topic, vals in day_matches.items():
        distinct_nums = {v.split(" ")[0] for v in vals}
        if len(distinct_nums) > 1:
            notices.append(
                ConflictNotice(
                    topic=topic,
                    versions_found=versions,
                    message=f"Conflicting values found for {topic}: {', '.join(sorted(vals))}.",
                )
            )

    return reordered, notices
