"""Feature 1 — Embedding infrastructure.

A provider-agnostic ``EmbeddingProvider`` abstraction with three concrete paths:

  * ``MockEmbeddingProvider``  — deterministic, fully offline (default).
  * ``OpenAIEmbeddingProvider`` — real embeddings via the OpenAI API.
  * (future) a local sentence-transformer provider slots in the same interface.

Agents/services never instantiate a provider directly; they call
``get_embedding_provider()`` so the backend can be switched with one env var
(``EMBEDDING_PROVIDER``) without touching business logic.

Mock strategy — *feature hashing* (a.k.a. the hashing trick)
------------------------------------------------------------
The mock is NOT random noise. Each text is tokenized and every token is hashed
(stably, via md5 — never Python's salted ``hash()``) into a fixed-dimension
vector with a signed bag-of-words accumulation, then L2-normalized. Two texts
that share vocabulary therefore have a high cosine similarity, so semantic
search, "similar candidates" and shortlists return *meaningful, stable* results
offline — "FastAPI developer with Docker" really does rank a FastAPI+Docker
resume highly. Same input → same vector, always.
"""
from __future__ import annotations

import hashlib
import math
import re
from abc import ABC, abstractmethod
from functools import lru_cache

from app.core.config import get_settings

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9+#.]*")


def _tokenize(text: str) -> list[str]:
    """Lowercase word/skill tokens; keeps c++, c#, ci/cd-ish tokens reasonably."""
    if not text:
        return []
    return [t for t in _TOKEN_RE.findall(text.lower()) if len(t) >= 2 or t in ("c",)]


def _stable_hash(token: str) -> int:
    """Deterministic 64-bit hash (md5) — stable across processes and runs."""
    return int.from_bytes(hashlib.md5(token.encode("utf-8")).digest()[:8], "big")


class EmbeddingProvider(ABC):
    """Turns text into fixed-length dense vectors."""

    name: str = "base"

    @property
    @abstractmethod
    def dimension(self) -> int: ...

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts -> one vector per text."""

    def embed_one(self, text: str) -> list[float]:
        return self.embed([text])[0]


class MockEmbeddingProvider(EmbeddingProvider):
    """Deterministic, offline feature-hashing embeddings."""

    name = "mock"

    def __init__(self, dim: int = 256):
        self._dim = dim

    @property
    def dimension(self) -> int:
        return self._dim

    def _embed_text(self, text: str) -> list[float]:
        vec = [0.0] * self._dim
        for tok in _tokenize(text):
            h = _stable_hash(tok)
            idx = h % self._dim
            sign = 1.0 if (h >> 63) & 1 else -1.0  # signed hashing reduces bias
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            return vec  # all-zero for empty/no-token text
        return [v / norm for v in vec]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_text(t or "") for t in texts]


class OpenAIEmbeddingProvider(EmbeddingProvider):
    """Real embeddings via OpenAI. Never used in mock mode / tests."""

    name = "openai"

    def __init__(self, model: str, api_key: str, dim: int = 1536):
        self._model = model
        self._api_key = api_key
        self._dim = dim
        self._client = None

    @property
    def dimension(self) -> int:
        return self._dim

    def _ensure_client(self):
        if self._client is None:
            from openai import OpenAI  # lazy: keep the dep optional

            self._client = OpenAI(api_key=self._api_key)
        return self._client

    def embed(self, texts: list[str]) -> list[list[float]]:
        client = self._ensure_client()
        # OpenAI rejects empty strings; substitute a single space.
        safe = [t if (t and t.strip()) else " " for t in texts]
        resp = client.embeddings.create(model=self._model, input=safe)
        return [d.embedding for d in resp.data]


@lru_cache
def get_embedding_provider() -> EmbeddingProvider:
    """Factory: build the provider named by ``EMBEDDING_PROVIDER`` (cached)."""
    settings = get_settings()
    provider = settings.embedding_provider
    if provider == "mock":
        return MockEmbeddingProvider(dim=settings.embedding_dim)
    if provider == "openai":
        return OpenAIEmbeddingProvider(
            model=settings.embedding_model, api_key=settings.openai_api_key
        )
    raise ValueError(f"Unknown embedding_provider: {provider}")
