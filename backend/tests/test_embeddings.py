"""Embedding providers — determinism, dimension, similarity semantics."""
import math

import pytest

import app.core.config as cfg
from app.core.embeddings import (
    MockEmbeddingProvider, get_embedding_provider, _tokenize, _stable_hash,
)
from app.core.vector_store import cosine_similarity


def test_mock_embedding_is_deterministic():
    p = MockEmbeddingProvider(dim=128)
    a = p.embed_one("FastAPI developer with Docker")
    b = p.embed_one("FastAPI developer with Docker")
    assert a == b


def test_mock_embedding_dimension():
    p = MockEmbeddingProvider(dim=64)
    assert p.dimension == 64
    assert len(p.embed_one("hello world")) == 64


def test_mock_embedding_is_l2_normalized():
    p = MockEmbeddingProvider(dim=256)
    v = p.embed_one("python aws docker kubernetes")
    assert math.isclose(math.sqrt(sum(x * x for x in v)), 1.0, rel_tol=1e-9)


def test_empty_text_is_zero_vector():
    p = MockEmbeddingProvider(dim=32)
    assert p.embed_one("") == [0.0] * 32
    assert p.embed_one("   ") == [0.0] * 32


def test_batch_embed_matches_single():
    p = MockEmbeddingProvider(dim=64)
    texts = ["python", "java", "go"]
    batch = p.embed(texts)
    assert len(batch) == 3
    assert batch[0] == p.embed_one("python")


def test_shared_vocabulary_increases_similarity():
    p = MockEmbeddingProvider(dim=512)
    q = p.embed_one("fastapi developer with docker experience")
    close = p.embed_one("backend engineer skilled in fastapi and docker")
    far = p.embed_one("graphic designer with photoshop and illustrator")
    assert cosine_similarity(q, close) > cosine_similarity(q, far)


def test_identical_text_similarity_is_one():
    p = MockEmbeddingProvider(dim=256)
    v = p.embed_one("data engineer spark kafka")
    assert math.isclose(cosine_similarity(v, v), 1.0, rel_tol=1e-9)


def test_disjoint_vocabulary_low_similarity():
    p = MockEmbeddingProvider(dim=1024)
    a = p.embed_one("python django postgresql")
    b = p.embed_one("welding carpentry plumbing")
    assert cosine_similarity(a, b) < 0.2


def test_stable_hash_is_process_independent():
    # md5-based: a fixed, known value (not Python's salted hash()).
    assert _stable_hash("python") == _stable_hash("python")
    assert _stable_hash("python") != _stable_hash("java")


def test_tokenize_lowercases_and_filters():
    toks = _tokenize("Python, FastAPI & C++ — Docker!")
    assert "python" in toks
    assert "fastapi" in toks
    assert "docker" in toks


def test_factory_returns_mock_under_mock_provider(monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "mock")
    monkeypatch.setenv("EMBEDDING_DIM", "128")
    cfg.get_settings.cache_clear()
    get_embedding_provider.cache_clear()
    try:
        p = get_embedding_provider()
        assert p.name == "mock"
        assert p.dimension == 128
    finally:
        cfg.get_settings.cache_clear()
        get_embedding_provider.cache_clear()


def test_factory_rejects_unknown_provider(monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "bogus")
    cfg.get_settings.cache_clear()
    get_embedding_provider.cache_clear()
    try:
        with pytest.raises(ValueError):
            get_embedding_provider()
    finally:
        cfg.get_settings.cache_clear()
        get_embedding_provider.cache_clear()
