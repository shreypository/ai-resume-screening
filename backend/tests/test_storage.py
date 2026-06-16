"""Phase 7, F1 — storage abstraction: local provider, sanitization, factory."""
import pytest

from app.core.storage import (
    CloudflareR2StorageProvider, LocalStorageProvider, S3StorageProvider,
    StorageError, get_storage_provider, sanitize_key,
)


@pytest.fixture
def local(tmp_path):
    return LocalStorageProvider(root=str(tmp_path / "uploads"))


# --- sanitize_key ---------------------------------------------------------- #
def test_sanitize_strips_leading_slash():
    assert sanitize_key("/resumes/a.pdf") == "resumes/a.pdf"


def test_sanitize_blocks_traversal():
    assert ".." not in sanitize_key("../../etc/passwd")


def test_sanitize_replaces_unsafe_chars():
    assert sanitize_key("resumes/a b?.pdf") == "resumes/a_b_.pdf"


def test_sanitize_empty_defaults():
    assert sanitize_key("") == "unnamed"
    assert sanitize_key("///") == "unnamed"


# --- LocalStorageProvider -------------------------------------------------- #
def test_save_and_get_roundtrip(local):
    key = local.save("resumes/x/cv.pdf", b"%PDF-1.4 data")
    assert key == "resumes/x/cv.pdf"
    assert local.get(key) == b"%PDF-1.4 data"


def test_exists(local):
    assert local.exists("resumes/x/cv.pdf") is False
    local.save("resumes/x/cv.pdf", b"data")
    assert local.exists("resumes/x/cv.pdf") is True


def test_delete_is_idempotent(local):
    local.save("a.txt", b"x")
    local.delete("a.txt")
    assert local.exists("a.txt") is False
    local.delete("a.txt")  # no error second time


def test_get_missing_raises(local):
    with pytest.raises(StorageError):
        local.get("nope.pdf")


def test_save_cannot_escape_root(local, tmp_path):
    # A traversal key is sanitized, so the bytes land *inside* the root.
    local.save("../../escape.pdf", b"x")
    assert (local.root / "escape.pdf").is_file()


def test_local_health_true(local):
    assert local.health() is True


# --- factory --------------------------------------------------------------- #
def test_factory_returns_local_by_default(monkeypatch):

    get_storage_provider.cache_clear()
    provider = get_storage_provider()
    assert isinstance(provider, LocalStorageProvider)
    get_storage_provider.cache_clear()


def test_factory_unknown_provider_raises(monkeypatch):
    import app.core.config as cfg

    get_storage_provider.cache_clear()
    s = cfg.get_settings()
    monkeypatch.setattr(s, "storage_provider", "bogus")
    with pytest.raises(StorageError):
        get_storage_provider()
    get_storage_provider.cache_clear()


# --- S3 / R2 skeletons ----------------------------------------------------- #
def test_s3_requires_bucket():
    with pytest.raises(StorageError):
        S3StorageProvider(bucket="", region="us-east-1")


def test_s3_without_boto3_raises_clear_error(monkeypatch):
    import builtins

    provider = S3StorageProvider(bucket="b", region="us-east-1")
    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "boto3":
            raise ImportError("no boto3")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(StorageError, match="boto3"):
        provider.save("k", b"x")


def test_r2_is_s3_compatible():
    provider = CloudflareR2StorageProvider(bucket="b", region="auto",
                                           endpoint_url="https://x.r2.cloudflarestorage.com")
    assert isinstance(provider, S3StorageProvider)
    assert provider.name == "r2"
