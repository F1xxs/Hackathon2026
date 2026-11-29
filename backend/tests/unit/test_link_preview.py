from contextlib import contextmanager
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api import accounts, materials
from backend.core.config import Settings
from backend.main import create_app
from backend.services import extraction

PREVIEW_TEXT_LIMIT = 1000


@pytest.fixture
def preview_client(monkeypatch):
    monkeypatch.setattr(materials, "MAX_EXTRACTED_TEXT_CHARS", PREVIEW_TEXT_LIMIT)
    app = create_app(Settings(_env_file=None))
    monkeypatch.setattr(
        accounts,
        "session_user",
        lambda connection, token: (
            {"role": "teacher", "csrf_token": "csrf"} if token else None
        ),
    )
    client = TestClient(app)
    client.cookies.set("session", "signed-in")
    client.headers.update({"origin": "http://localhost:5173", "x-csrf-token": "csrf"})
    return client


def test_preview_returns_content_without_saving(preview_client, monkeypatch):
    fetch = Mock(return_value=("Biology", "  Cells & organisms  ", [], []))
    monkeypatch.setattr(materials, "fetch_website", fetch)
    response = preview_client.post(
        "/api/materials/link-preview", json={"url": "https://example.com/lesson"}
    )
    assert response.status_code == 200
    assert response.json() == {
        "status": "success",
        "title": "Biology",
        "content": "Cells & organisms",
        "images": [],
        "warnings": [],
    }
    fetch.assert_called_once_with("https://example.com/lesson")


@pytest.mark.parametrize("content", [" \n", "x" * (PREVIEW_TEXT_LIMIT + 1)])
def test_preview_rejects_empty_or_excessive_text(preview_client, monkeypatch, content):
    monkeypatch.setattr(materials, "fetch_website", lambda url: ("", content, [], []))
    response = preview_client.post(
        "/api/materials/link-preview", json={"url": "https://example.com"}
    )
    assert response.json()["status"] == "failed"


def test_preview_fetch_error(preview_client, monkeypatch):
    monkeypatch.setattr(
        materials,
        "fetch_website",
        Mock(side_effect=extraction.LinkFetchError("Unable to fetch this URL")),
    )
    response = preview_client.post(
        "/api/materials/link-preview", json={"url": "https://example.com"}
    )
    assert response.json() == {
        "status": "failed",
        "message": "Unable to fetch this URL",
    }


def test_preview_requires_teacher_session_and_csrf(preview_client, monkeypatch):
    fetch = Mock()
    monkeypatch.setattr(materials, "fetch_website", fetch)
    preview_client.cookies.clear()
    assert (
        preview_client.post(
            "/api/materials/link-preview", json={"url": "https://example.com"}
        ).status_code
        == 401
    )
    preview_client.cookies.set("session", "signed-in")
    preview_client.headers["x-csrf-token"] = "wrong"
    assert (
        preview_client.post(
            "/api/materials/link-preview", json={"url": "https://example.com"}
        ).status_code
        == 403
    )
    preview_client.headers["x-csrf-token"] = "csrf"
    monkeypatch.setattr(
        accounts,
        "session_user",
        lambda connection, token: {"role": "student", "csrf_token": "csrf"},
    )
    assert (
        preview_client.post(
            "/api/materials/link-preview", json={"url": "https://example.com"}
        ).status_code
        == 403
    )
    fetch.assert_not_called()


@pytest.mark.parametrize(
    "url", ["file:///etc/passwd", "https://user:password@example.com", "not a url"]
)
def test_preview_rejects_invalid_urls(preview_client, monkeypatch, url):
    fetch = Mock()
    monkeypatch.setattr(materials, "fetch_website", fetch)
    assert (
        preview_client.post(
            "/api/materials/link-preview", json={"url": url}
        ).status_code
        == 422
    )
    fetch.assert_not_called()


def test_page_title_visible_text_and_plain_text(monkeypatch):
    monkeypatch.setattr(
        extraction.socket,
        "getaddrinfo",
        lambda *args: [(0, 0, 0, "", ("93.184.216.34", 0))],
    )
    body = b"<title>Cell &amp; Biology</title><h1>Cells</h1><script>secret()</script><p>Living things</p>"
    media_type = "text/html"

    @contextmanager
    def stream(*args, **kwargs):
        yield httpx.Response(200, content=body, headers={"content-type": media_type})

    monkeypatch.setattr(extraction.httpx, "stream", stream)
    title, content = extraction.fetch_link_page("https://example.com")
    assert title == "Cell & Biology"
    assert "Cells" in content and "Living things" in content
    assert "secret" not in content and "Cell & Biology" not in content
    body, media_type = b"a < b and b > c", "text/plain"
    assert extraction.fetch_link_text("https://example.com") == body.decode()


def test_fetch_rejects_private_hosts_before_request(monkeypatch):
    monkeypatch.setattr(
        extraction.socket,
        "getaddrinfo",
        lambda *args: [(0, 0, 0, "", ("127.0.0.1", 0))],
    )
    fetch = Mock()
    monkeypatch.setattr(extraction.httpx, "stream", fetch)
    with pytest.raises(extraction.LinkFetchError, match="non-public"):
        extraction.fetch_link_page("http://localhost")
    fetch.assert_not_called()


@pytest.mark.parametrize(
    "status,media_type,body",
    [
        (302, "text/html", b"redirect"),
        (200, "application/pdf", b"pdf"),
        (200, "text/html", b"x" * 11),
    ],
)
def test_fetch_rejects_redirects_binary_and_oversized_pages(
    monkeypatch, status, media_type, body
):
    monkeypatch.setattr(extraction, "_reject_private_targets", lambda host: None)
    monkeypatch.setattr(extraction, "MAX_LINK_BYTES", 10)

    @contextmanager
    def stream(*args, **kwargs):
        assert kwargs["follow_redirects"] is False
        yield httpx.Response(status, content=body, headers={"content-type": media_type})

    monkeypatch.setattr(extraction.httpx, "stream", stream)
    with pytest.raises(extraction.LinkFetchError):
        extraction.fetch_link_page("https://example.com")
