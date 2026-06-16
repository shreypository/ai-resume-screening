"""Phase 7, Feature 1 — Storage abstraction.

``StorageProvider`` is a minimal, vendor-neutral interface for blob storage:
save bytes under a key, read them back, delete, and existence-check. Business
logic (resume upload) depends ONLY on this interface, never on a filesystem or
SDK, so the backing store is switched with one env var (``STORAGE_PROVIDER``).

Concrete providers
------------------
  * ``LocalStorageProvider``        — writes under ``STORAGE_LOCAL_DIR``. Fully
    offline, the default; used in mock mode and tests.
  * ``S3StorageProvider``           — boto3-shaped skeleton. Import-safe (boto3 is
    imported lazily inside methods) so the app runs without the dependency in
    mock mode; using it without boto3/credentials raises a clear error.
  * ``CloudflareR2StorageProvider`` — R2 is S3-compatible, so it reuses the S3
    client with a custom endpoint. Skeleton.

Keys are POSIX-style relative paths (``"resumes/<id>/<file>"``). The local
provider sanitizes them so they can never escape the storage root.
"""
from __future__ import annotations

import os
import re
from abc import ABC, abstractmethod
from functools import lru_cache
from pathlib import Path, PurePosixPath

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("app.core.storage")


class StorageError(Exception):
    """Raised when a storage operation fails (missing key, backend error)."""


_UNSAFE = re.compile(r"[^A-Za-z0-9._/\-]")


def sanitize_key(key: str) -> str:
    """Normalize an object key to a safe, relative POSIX path.

    Strips leading slashes, collapses ``..`` traversal, and replaces unsafe
    characters. The result can never point outside the storage root.
    """
    cleaned = _UNSAFE.sub("_", (key or "").strip().lstrip("/"))
    parts = [p for p in PurePosixPath(cleaned).parts if p not in ("", ".", "..")]
    safe = "/".join(parts)
    return safe or "unnamed"


class StorageProvider(ABC):
    """Vendor-neutral blob store."""

    name: str = "base"

    @abstractmethod
    def save(self, key: str, data: bytes) -> str:
        """Persist ``data`` under ``key``; return the (possibly normalized) key."""

    @abstractmethod
    def get(self, key: str) -> bytes:
        """Read the bytes stored under ``key``. Raises ``StorageError`` if absent."""

    @abstractmethod
    def delete(self, key: str) -> None:
        """Delete ``key``. Idempotent — deleting a missing key is not an error."""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """True if ``key`` exists."""

    def health(self) -> bool:
        """Cheap readiness probe. Overridden by providers that can verify access."""
        return True


class LocalStorageProvider(StorageProvider):
    """Stores objects on the local filesystem under a root directory."""

    name = "local"

    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        return self.root / sanitize_key(key)

    def save(self, key: str, data: bytes) -> str:
        safe = sanitize_key(key)
        path = self.root / safe
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        logger.info("storage(local): saved %s (%d bytes)", safe, len(data))
        return safe

    def get(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return path.read_bytes()
        except FileNotFoundError as e:
            raise StorageError(f"Object not found: {key}") from e

    def delete(self, key: str) -> None:
        try:
            self._path(key).unlink()
            logger.info("storage(local): deleted %s", key)
        except FileNotFoundError:
            pass  # idempotent

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def health(self) -> bool:
        # Writable root == ready.
        return os.access(self.root, os.W_OK)


class S3StorageProvider(StorageProvider):
    """S3 blob store (skeleton).

    boto3 is imported lazily so this module stays import-safe without the
    dependency. The wiring is intentionally minimal — enough to show the
    production shape, not a full integration.
    """

    name = "s3"

    def __init__(self, *, bucket: str, region: str, endpoint_url: str = "",
                 access_key_id: str = "", secret_access_key: str = ""):
        if not bucket:
            raise StorageError("S3StorageProvider requires a bucket name.")
        self.bucket = bucket
        self.region = region
        self.endpoint_url = endpoint_url or None
        self._access_key_id = access_key_id
        self._secret_access_key = secret_access_key
        self._client = None

    def _ensure_client(self):
        if self._client is None:
            try:
                import boto3  # lazy: keep the dependency optional
            except ImportError as e:  # pragma: no cover - exercised via message
                raise StorageError(
                    "S3 storage requires the 'boto3' package. Install it or use "
                    "STORAGE_PROVIDER=local."
                ) from e
            self._client = boto3.client(
                "s3",
                region_name=self.region,
                endpoint_url=self.endpoint_url,
                aws_access_key_id=self._access_key_id or None,
                aws_secret_access_key=self._secret_access_key or None,
            )
        return self._client

    def save(self, key: str, data: bytes) -> str:
        safe = sanitize_key(key)
        self._ensure_client().put_object(Bucket=self.bucket, Key=safe, Body=data)
        return safe

    def get(self, key: str) -> bytes:
        try:
            resp = self._ensure_client().get_object(Bucket=self.bucket, Key=sanitize_key(key))
            return resp["Body"].read()
        except Exception as e:  # pragma: no cover - network path
            raise StorageError(f"Could not read S3 object: {key}") from e

    def delete(self, key: str) -> None:
        self._ensure_client().delete_object(Bucket=self.bucket, Key=sanitize_key(key))

    def exists(self, key: str) -> bool:
        try:
            self._ensure_client().head_object(Bucket=self.bucket, Key=sanitize_key(key))
            return True
        except Exception:  # pragma: no cover - network path
            return False

    def health(self) -> bool:
        try:  # pragma: no cover - network path
            self._ensure_client().head_bucket(Bucket=self.bucket)
            return True
        except Exception:
            return False


class CloudflareR2StorageProvider(S3StorageProvider):
    """Cloudflare R2 is S3-compatible — same client, custom endpoint (skeleton)."""

    name = "r2"


@lru_cache
def get_storage_provider() -> StorageProvider:
    """Factory: build the provider named by ``STORAGE_PROVIDER`` (cached)."""
    settings = get_settings()
    provider = settings.storage_provider
    if provider == "local":
        return LocalStorageProvider(root=settings.storage_local_dir)
    if provider == "s3":
        return S3StorageProvider(
            bucket=settings.s3_bucket, region=settings.s3_region,
            endpoint_url=settings.s3_endpoint_url,
            access_key_id=settings.s3_access_key_id,
            secret_access_key=settings.s3_secret_access_key,
        )
    if provider == "r2":
        return CloudflareR2StorageProvider(
            bucket=settings.s3_bucket, region=settings.s3_region,
            endpoint_url=settings.s3_endpoint_url,
            access_key_id=settings.s3_access_key_id,
            secret_access_key=settings.s3_secret_access_key,
        )
    raise StorageError(f"Unknown storage_provider: {provider}")
