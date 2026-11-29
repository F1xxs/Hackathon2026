import base64
from contextlib import contextmanager

import httpx
import pytest

from backend.services import extraction, website_import
from backend.services.material_images import material_images


PNG = b"\x89PNG\r\n\x1a\n"
HTML = """<html><head><title>Message routing</title></head><body>
<header><img src="/logo.png" alt="Site logo"></header><nav>Unrelated navigation</nav>
<main><h1>MQTT routing</h1><p>The publisher sends a message to the broker.</p>
<figure><img src="/small.png" srcset="/small.png 300w, /flow.png 900w" alt="Publisher broker subscriber flow"><figcaption>Broker forwards the message</figcaption></figure>
<p>Subscribers receive messages matching their topics.</p><img data-src="/flow.png" src="data:image/png;base64,AA==">
</main><aside><img src="/ad.png"></aside><footer>Footer text</footer></body></html>"""


@pytest.fixture
def public_hosts(monkeypatch):
    monkeypatch.setattr(
        extraction.socket,
        "getaddrinfo",
        lambda hostname, *args: [
            (
                0,
                0,
                0,
                "",
                ("127.0.0.1" if hostname == "127.0.0.1" else "93.184.216.34", 0),
            )
        ],
    )


def test_main_text_and_images_keep_section_caption_and_nearby_text(
    public_hosts, monkeypatch
):
    fetched = []

    @contextmanager
    def stream(method, url, **kwargs):
        fetched.append(url)
        assert kwargs["follow_redirects"] is False
        yield httpx.Response(
            200,
            content=HTML.encode() if url.endswith("/lesson") else PNG,
            headers={
                "content-type": "text/html" if url.endswith("/lesson") else "image/png"
            },
        )

    monkeypatch.setattr(extraction.httpx, "stream", stream)
    title, text, images, warnings = website_import.fetch_website(
        "https://example.com/lesson"
    )

    assert title == "Message routing"
    assert "MQTT routing" in text and "Subscribers receive messages" in text
    assert "Unrelated navigation" not in text and "Footer text" not in text
    assert fetched == ["https://example.com/lesson", "https://example.com/flow.png"]
    assert len(images) == 1
    image = images[0]
    assert image.heading == "MQTT routing"
    assert image.caption == "Broker forwards the message"
    assert image.alt == "Publisher broker subscriber flow"
    assert "publisher sends a message" in image.context
    assert "Subscribers receive messages" in image.context
    assert base64.b64decode(image.data_base64) == PNG
    assert warnings == []


def test_private_image_is_never_fetched_and_does_not_lose_page_text(
    public_hosts, monkeypatch
):
    fetched = []

    @contextmanager
    def stream(method, url, **kwargs):
        fetched.append(url)
        yield httpx.Response(
            200,
            content=b'<main><p>Important lesson text.</p><img src="http://127.0.0.1/private.png"></main>',
            headers={"content-type": "text/html"},
        )

    monkeypatch.setattr(extraction.httpx, "stream", stream)
    _, text, images, warnings = website_import.fetch_website(
        "https://example.com/lesson"
    )
    assert "Important lesson text." in text
    assert fetched == ["https://example.com/lesson"]
    assert images == [] and warnings


@pytest.mark.parametrize(
    "status,media_type,data",
    [
        (302, "image/png", PNG),
        (200, "image/svg+xml", b"<svg/>"),
        (200, "image/png", b"<script>bad</script>"),
    ],
)
def test_unsupported_images_are_skipped_with_main_text_preserved(
    public_hosts, monkeypatch, status, media_type, data
):
    @contextmanager
    def stream(method, url, **kwargs):
        if url.endswith("/lesson"):
            yield httpx.Response(
                200,
                content=b'<article><p>Useful text</p><img src="/figure.png"></article>',
                headers={"content-type": "text/html"},
            )
        else:
            yield httpx.Response(
                status, content=data, headers={"content-type": media_type}
            )

    monkeypatch.setattr(extraction.httpx, "stream", stream)
    _, text, images, warnings = website_import.fetch_website(
        "https://example.com/lesson"
    )
    assert text == "Useful text"
    assert images == [] and warnings


def test_embedded_web_snapshot_restores_image_and_context_without_network(tmp_path):
    path = tmp_path / "website.html"
    path.write_text(
        f"""<main><p>A lesson about topic routing.</p><figure><img src="data:image/png;base64,{base64.b64encode(PNG).decode()}" alt="Broker routing"><figcaption>Section: MQTT delivery\nCaption: Publish and subscribe\nNearby text: Subscribers receive matching topics.\nOriginal image URL: https://example.com/flow.png\nSource page URL: https://example.com/lesson</figcaption></figure></main>"""
    )
    pages = list(extraction.extract_pages(path, path.name, 10000))
    images = material_images(path, path.name)
    assert len(images) == 1
    assert images[0].data == PNG
    assert "MQTT delivery" in images[0].context
    assert "Subscribers receive matching topics." in images[0].context
    assert "https://example.com/flow.png" in images[0].context
    assert "A lesson about topic routing." in pages[0].text
    assert "Subscribers receive matching topics." in pages[0].text
    assert "base64" not in pages[0].text
