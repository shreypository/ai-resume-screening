"""Feature 2 — Vector storage abstraction.

``VectorStore`` is a minimal, vendor-neutral interface: upsert vectors with
metadata, query by cosine similarity (with optional metadata filtering), delete,
and report size. Two concrete stores ship here:

  * ``InMemoryVectorStore`` — pure-Python cosine search, used in mock mode and
    tests. No external service, no persistence.
  * ``PgVectorStore``       — a pgvector-backed skeleton showing the production
    shape. It is intentionally dependency-free at import time (the pgvector/SQL
    wiring lives behind methods) so the app runs without Postgres extensions in
    mock mode.

The interface is deliberately the lowest common denominator of Pinecone /
Weaviate / Chroma / pgvector, so a future vendor store drops in without any
change to the retrieval or business layers.
"""
from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class VectorRecord:
    id: str
    vector: list[float]
    metadata: dict = field(default_factory=dict)


@dataclass
class Match:
    id: str
    score: float            # cosine similarity in [-1, 1]; ~[0,1] for these texts
    metadata: dict = field(default_factory=dict)


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity; 0.0 if either vector is all-zeros or length-mismatched."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = na = nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (math.sqrt(na) * math.sqrt(nb))


def _passes_filter(metadata: dict, filters: Optional[dict]) -> bool:
    """Match metadata against an equality/`in` filter dict.

    ``{"status": "completed"}`` -> equality; ``{"job_id": ["a", "b"]}`` -> membership.
    """
    if not filters:
        return True
    for key, expected in filters.items():
        actual = metadata.get(key)
        if isinstance(expected, (list, tuple, set)):
            if actual not in expected:
                return False
        elif actual != expected:
            return False
    return True


class VectorStore(ABC):
    @abstractmethod
    def upsert(self, record: VectorRecord) -> None: ...

    @abstractmethod
    def query(self, vector: list[float], k: int = 10,
              filters: Optional[dict] = None) -> list[Match]: ...

    @abstractmethod
    def delete(self, id: str) -> None: ...

    @abstractmethod
    def __len__(self) -> int: ...

    def upsert_many(self, records: list[VectorRecord]) -> None:
        for r in records:
            self.upsert(r)


class InMemoryVectorStore(VectorStore):
    """Dict-backed cosine-similarity store. Deterministic, offline."""

    def __init__(self):
        self._records: dict[str, VectorRecord] = {}

    def upsert(self, record: VectorRecord) -> None:
        self._records[record.id] = record

    def delete(self, id: str) -> None:
        self._records.pop(id, None)

    def __len__(self) -> int:
        return len(self._records)

    def get(self, id: str) -> Optional[VectorRecord]:
        return self._records.get(id)

    def query(self, vector: list[float], k: int = 10,
              filters: Optional[dict] = None) -> list[Match]:
        scored: list[Match] = []
        for rec in self._records.values():
            if not _passes_filter(rec.metadata, filters):
                continue
            scored.append(Match(
                id=rec.id,
                score=cosine_similarity(vector, rec.vector),
                metadata=rec.metadata,
            ))
        # Stable ordering: score desc, then id asc for reproducibility on ties.
        scored.sort(key=lambda m: (-m.score, m.id))
        return scored[: max(0, k)]


class PgVectorStore(VectorStore):
    """pgvector-backed store (production shape).

    Kept import-light: it takes a SQLAlchemy session and a table name and builds
    the ``<=>`` (cosine distance) query lazily. Not exercised in mock mode; it
    documents the persistent architecture and is ready to enable once the
    ``vector`` extension + an embeddings column/table exist.
    """

    def __init__(self, session, table: str = "candidate_embeddings", dim: int = 1536):
        self._session = session
        self._table = table
        self._dim = dim

    def upsert(self, record: VectorRecord) -> None:  # pragma: no cover - needs pgvector
        raise NotImplementedError(
            "PgVectorStore is a production skeleton; enable pgvector to use it."
        )

    def query(self, vector, k: int = 10, filters=None):  # pragma: no cover
        raise NotImplementedError(
            "PgVectorStore is a production skeleton; enable pgvector to use it."
        )

    def delete(self, id: str) -> None:  # pragma: no cover
        raise NotImplementedError

    def __len__(self) -> int:  # pragma: no cover
        raise NotImplementedError
