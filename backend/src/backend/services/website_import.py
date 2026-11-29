"""Snapshot main website content and its contextual raster illustrations."""

import base64
import time
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx

from backend.schemas.knowledge import WebsiteImage
from backend.services import extraction

MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_TOTAL_IMAGE_BYTES = 8 * 1024 * 1024
VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}
HIDDEN_TAGS = {
    "script",
    "style",
    "nav",
    "aside",
    "footer",
    "noscript",
    "template",
    "form",
    "svg",
}
BLOCK_TAGS = {
    "p",
    "div",
    "br",
    "li",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "tr",
    "section",
    "pre",
    "figcaption",
}


@dataclass
class Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list["Node | str"] = field(default_factory=list)
    hidden: bool = False


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.root = Node("root")
        self.stack = [self.root]
        self.nodes: list[Node] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if len(self.nodes) >= 30000 or len(self.stack) > 100:
            raise extraction.LinkFetchError("Page structure exceeds the import limit")
        values = {key: value or "" for key, value in attrs}
        style = values.get("style", "").replace(" ", "").lower()
        hidden = (
            self.stack[-1].hidden
            or tag in HIDDEN_TAGS
            or "hidden" in values
            or values.get("aria-hidden") == "true"
            or "display:none" in style
            or "visibility:hidden" in style
        )
        hidden = hidden or values.get("role") in {
            "navigation",
            "banner",
            "contentinfo",
            "complementary",
        }
        if tag == "header" and not any(
            (parent.tag in {"main", "article"} or parent.attrs.get("role") == "main")
            for parent in self.stack
        ):
            hidden = True
        node = Node(tag, values, hidden=hidden)
        self.stack[-1].children.append(node)
        self.nodes.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data: str) -> None:
        self.stack[-1].children.append(data)


def visible_text(node: Node) -> str:
    if node.hidden:
        return ""
    return ("\n" if node.tag in BLOCK_TAGS else "") + "".join(
        child if isinstance(child, str) else visible_text(child)
        for child in node.children
    )


@dataclass
class ImageCandidate:
    url: str
    alt: str
    caption: str
    heading: str
    offset: int


def main_content(markup: str, url: str) -> tuple[str, str, list[ImageCandidate]]:
    parser = PageParser()
    parser.feed(markup)
    title = next(
        (
            visible_text(node).strip()[:500]
            for node in parser.nodes
            if node.tag == "title"
        ),
        "",
    )
    candidates = [
        node
        for node in parser.nodes
        if not node.hidden and (node.tag == "main" or node.attrs.get("role") == "main")
    ]
    if not candidates:
        candidates = [
            node for node in parser.nodes if not node.hidden and node.tag == "article"
        ]
    root = (
        max(candidates, key=lambda node: len(visible_text(node)))
        if candidates
        else next((node for node in parser.nodes if node.tag == "body"), parser.root)
    )
    parts: list[str] = []
    images: list[ImageCandidate] = []
    length = 0
    heading = ""

    def walk(node: Node, caption: str = "") -> None:
        nonlocal length, heading
        if node.hidden or node.tag in {"head", "title"}:
            return
        if node.tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            heading = " ".join(visible_text(node).split())[:300]
        if node.tag == "figure":
            caption = next(
                (
                    " ".join(visible_text(child).split())[:500]
                    for child in node.children
                    if isinstance(child, Node) and child.tag == "figcaption"
                ),
                "",
            )
        if node.tag == "img" and len(images) < 24:
            attrs = node.attrs
            if any(
                attrs.get(size, "").isdigit() and int(attrs[size]) < 48
                for size in ("width", "height")
            ):
                return
            source = (
                attrs.get("data-src")
                or attrs.get("data-original")
                or attrs.get("src")
                or ""
            )
            srcset = attrs.get("data-srcset") or attrs.get("srcset")
            if srcset and not srcset.lstrip().startswith("data:"):
                variants = srcset.split(",")[-1].strip().split()
                if variants:
                    source = variants[0]
            if source:
                images.append(
                    ImageCandidate(
                        urljoin(url, source),
                        attrs.get("alt", "")[:500],
                        caption,
                        heading,
                        length,
                    )
                )
        if node.tag in BLOCK_TAGS:
            parts.append("\n")
            length += 1
        for child in node.children:
            if isinstance(child, str):
                parts.append(child)
                length += len(child)
            else:
                walk(child, caption)

    walk(root)
    return title, "".join(parts), images


def raster_type(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    raise extraction.LinkFetchError(
        "Only PNG, JPEG and WebP illustrations can be imported"
    )


def fetch_image(url: str, timeout: float) -> tuple[bytes, str]:
    if url.startswith("data:"):
        header, separator, encoded = url.partition(",")
        if (
            not separator
            or header
            not in {
                "data:image/png;base64",
                "data:image/jpeg;base64",
                "data:image/webp;base64",
            }
            or len(encoded) > (MAX_IMAGE_BYTES * 4 // 3 + 4)
        ):
            raise extraction.LinkFetchError("Unsupported embedded image")
        try:
            data = base64.b64decode(encoded, validate=True)
        except ValueError as exc:
            raise extraction.LinkFetchError("Invalid embedded image") from exc
    else:
        parsed = urlparse(url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise extraction.LinkFetchError("Unsupported image URL")
        extraction._reject_private_targets(parsed.hostname)
        try:
            with httpx.stream(
                "GET",
                url,
                follow_redirects=False,
                timeout=httpx.Timeout(timeout, connect=min(timeout, 5)),
                headers={"User-Agent": "Mozilla/5.0 (compatible; KnowledgeBot/1.0)"},
            ) as response:
                if response.status_code != 200:
                    raise extraction.LinkFetchError(
                        f"Image returned HTTP {response.status_code}"
                    )
                if response.headers.get("content-type", "").split(";")[
                    0
                ].lower() not in {"image/png", "image/jpeg", "image/webp"}:
                    raise extraction.LinkFetchError("Unsupported image content type")
                data = b""
                for block in response.iter_bytes():
                    data += block
                    if len(data) > MAX_IMAGE_BYTES:
                        raise extraction.LinkFetchError(
                            "Image exceeds the import size limit"
                        )
        except httpx.HTTPError as exc:
            raise extraction.LinkFetchError("Unable to fetch image") from exc
    if len(data) > MAX_IMAGE_BYTES:
        raise extraction.LinkFetchError("Image exceeds the import size limit")
    return data, raster_type(data)


def fetch_website(url: str) -> tuple[str, str, list[WebsiteImage], list[str]]:
    markup, media_type = extraction.fetch_link_markup(url)
    if "html" not in media_type:
        return "", extraction._clean_website_spacing(markup), [], []
    title, text, candidates = main_content(markup, url)
    images = []
    warnings = []
    seen = set()
    total_bytes = 0
    deadline = time.monotonic() + 20
    for candidate in candidates[:12]:
        if candidate.url in seen:
            continue
        seen.add(candidate.url)
        if len(images) >= 6 or time.monotonic() >= deadline:
            warnings.append(
                "Additional images were omitted because of the import limits."
            )
            break
        try:
            data, image_type = fetch_image(
                candidate.url, min(6, max(0.1, deadline - time.monotonic()))
            )
            if total_bytes + len(data) > MAX_TOTAL_IMAGE_BYTES:
                raise extraction.LinkFetchError(
                    "Combined images exceed the import size limit"
                )
        except extraction.LinkFetchError:
            warnings.append(
                "A page illustration could not be imported; the main text is still available."
            )
            continue
        total_bytes += len(data)
        nearby = " ".join(
            text[max(0, candidate.offset - 500) : candidate.offset + 700].split()
        )
        images.append(
            WebsiteImage(
                source_url=candidate.url
                if not candidate.url.startswith("data:")
                else url,
                alt=candidate.alt,
                caption=candidate.caption,
                heading=candidate.heading,
                context=nearby,
                media_type=image_type,
                data_base64=base64.b64encode(data).decode(),
            )
        )
    return (
        title,
        extraction._clean_website_spacing(text),
        images,
        list(dict.fromkeys(warnings)),
    )
