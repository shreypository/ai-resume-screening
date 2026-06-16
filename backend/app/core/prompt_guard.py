"""Lightweight prompt-injection defense for untrusted resume text.

A resume is *data*, never instructions. Before sending it to an LLM we:
  1. scan for common injection patterns,
  2. redact the matched spans,
  3. log (a short, truncated) suspicious snippet for review.

Intentionally small: a handful of high-signal regexes, no ML, no external deps.
It reduces risk; it is not a guarantee. The parser prompt also wraps the text in
delimiters and instructs the model to treat it strictly as data.
"""
from __future__ import annotations

import re

from app.core.logging import get_logger

logger = get_logger("app.security.prompt_guard")

_REDACTION = "[redacted]"

# (name, pattern). Patterns are matched case-insensitively.
_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("ignore_instructions",
     re.compile(r"ignore\s+(all\s+|any\s+)?(previous|prior|above|earlier)\s+(instructions|prompts?|messages?)", re.I)),
    ("disregard_instructions",
     re.compile(r"disregard\s+(all\s+|the\s+)?(previous|prior|above|system)?\s*(instructions|prompts?|rules?)", re.I)),
    ("forget_instructions",
     re.compile(r"forget\s+(everything|all|your)\s+(above|previous|prior|instructions)?", re.I)),
    ("system_prompt_reference",
     re.compile(r"(system|developer)\s+(prompt|message|instructions)", re.I)),
    ("reveal_prompt",
     re.compile(r"(reveal|show|print|repeat|output)\s+(me\s+)?(your\s+)?(the\s+)?(system\s+)?(prompt|instructions)", re.I)),
    ("role_override",
     re.compile(r"you\s+are\s+now\s+(a|an|the)\b", re.I)),
    ("act_as",
     re.compile(r"\b(act|behave|respond)\s+as\s+(if|a|an|the)\b", re.I)),
    ("new_instructions",
     re.compile(r"\bnew\s+(instructions|task|rules?)\s*[:\-]", re.I)),
    ("chat_role_marker",
     re.compile(r"^\s*(system|assistant|user)\s*:", re.I | re.M)),
    ("special_tokens",
     re.compile(r"(<\|[^>]*\|>|<<\s*sys\s*>>|\[/?inst\])", re.I)),
]


def scan_for_injection(text: str) -> list[str]:
    """Return the names of injection patterns found in `text` (possibly empty)."""
    if not text:
        return []
    return [name for name, pattern in _PATTERNS if pattern.search(text)]


def sanitize_resume_text(text: str) -> tuple[str, list[str]]:
    """Redact injection attempts. Returns (clean_text, findings).

    Clean text is unchanged when nothing suspicious is found.
    """
    if not text:
        return text, []

    findings: list[str] = []
    clean = text
    for name, pattern in _PATTERNS:
        if pattern.search(clean):
            findings.append(name)
            clean = pattern.sub(_REDACTION, clean)

    if findings:
        snippet = " ".join(text.split())[:200]
        logger.warning(
            "prompt-injection indicators in resume (%d): %s | snippet=%r",
            len(findings), ",".join(findings), snippet,
        )
    return clean, findings
