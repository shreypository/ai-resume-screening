"""Resume upload validation: file type, size, and job existence."""
import uuid

from app.core.config import get_settings


def _url():
    return f"/jobs/{uuid.uuid4()}/candidates"


def test_unsupported_file_type_rejected(client):
    r = client.post(
        _url(),
        files={"file": ("resume.txt", b"hello world", "text/plain")},
    )
    assert r.status_code == 415
    body = r.json()
    assert body["success"] is False
    assert body["error"] == "unsupported_file_type"


def test_missing_file_is_validation_error(client):
    r = client.post(_url())  # no multipart file
    assert r.status_code == 422
    assert r.json()["error"] == "validation_error"


def test_oversized_file_rejected(client, monkeypatch):
    # Shrink the limit to 1MB so we don't have to upload 10MB+ in a test.
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    big = b"x" * (1024 * 1024 + 1024)  # ~1MB + a bit
    r = client.post(
        _url(),
        files={"file": ("resume.pdf", big, "application/pdf")},
    )
    assert r.status_code == 413
    assert r.json()["error"] == "file_too_large"


def test_valid_type_but_job_not_found(client):
    # PDF passes type + size checks, then the job lookup fails -> 404.
    r = client.post(
        _url(),
        files={"file": ("resume.pdf", b"%PDF-1.4 small", "application/pdf")},
    )
    assert r.status_code == 404
    assert r.json()["error"] == "not_found"


def test_pdf_extension_with_wrong_magic_bytes_rejected(client):
    # Phase 7 hardening: extension says .pdf but the content isn't a PDF.
    r = client.post(
        _url(),
        files={"file": ("resume.pdf", b"this is plain text, not a pdf", "application/pdf")},
    )
    assert r.status_code == 415
    assert r.json()["error"] == "unsupported_file_type"


def test_docx_extension_with_wrong_magic_bytes_rejected(client):
    # .docx must be a ZIP container ("PK\x03\x04").
    r = client.post(
        _url(),
        files={"file": ("resume.docx", b"not a zip", "application/octet-stream")},
    )
    assert r.status_code == 415
    assert r.json()["error"] == "unsupported_file_type"
