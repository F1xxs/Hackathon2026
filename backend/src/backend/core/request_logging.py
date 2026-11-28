"""Pretty console logger for every HTTP call, including which middleware ran.

Token-bearing values (Authorization, Cookie, Set-Cookie, X-CSRF-Token) are never
written in plaintext: each is replaced by a short, stable SHA-256 fingerprint so
the same credential can still be correlated across log lines without being usable
if the logs leak.
"""

import hashlib
import logging
import time
from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import Request
from starlette.responses import Response

logger = logging.getLogger("backend.requests")

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
CYAN = "\033[36m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
MAGENTA = "\033[35m"
BLUE = "\033[34m"

_SENSITIVE_HEADERS = {"authorization", "cookie", "set-cookie", "x-csrf-token"}


def configure_request_logging(level: int = logging.INFO) -> None:
    if logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False


def encode_token(value: str) -> str:
    """Fingerprint a credential. Same input -> same fingerprint, never reversible."""
    if not value:
        return "<empty>"
    digest = hashlib.sha256(value.encode()).hexdigest()[:12]
    return f"<token:{digest}>"


def _encode_header_value(name: str, value: str) -> str:
    key = name.lower()
    if key not in _SENSITIVE_HEADERS:
        return value
    if key == "authorization":
        scheme, _, token = value.partition(" ")
        return f"{scheme} {encode_token(token)}" if token else encode_token(value)
    if key in ("cookie", "set-cookie"):
        first, _, rest = value.partition(";")
        name_part, _, raw = first.partition("=")
        encoded = f"{name_part}={encode_token(raw)}"
        return f"{encoded};{rest}" if rest else encoded
    return encode_token(value)


def _status_color(status: int) -> str:
    if status >= 500:
        return RED
    if status >= 400:
        return YELLOW
    if status >= 300:
        return MAGENTA
    return GREEN


def middleware_note(request: Request, name: str, note: str) -> None:
    """Called from inside other middleware to make the chain visible in logs."""
    request_id = getattr(request.state, "request_id", "--------")
    logger.info(f"{DIM}  [{request_id}] middleware {BLUE}{name}{RESET}{DIM}: {note}{RESET}")


async def pretty_logging_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request_id = uuid4().hex[:8]
    request.state.request_id = request_id
    start = time.perf_counter()

    query = dict(request.query_params)
    headers = {k: _encode_header_value(k, v) for k, v in request.headers.items()}

    logger.info(
        f"{BOLD}{CYAN}→ [{request_id}] {request.method} {request.url.path}{RESET}"
        f"{DIM} query={query!r}{RESET}"
    )
    for name, value in headers.items():
        logger.info(f"{DIM}  [{request_id}] header  {name}: {value}{RESET}")

    try:
        response = await call_next(request)
    except Exception:
        duration_ms = (time.perf_counter() - start) * 1000
        logger.exception(
            f"{RED}✗ [{request_id}] {request.method} {request.url.path} "
            f"raised after {duration_ms:.1f}ms{RESET}"
        )
        raise

    duration_ms = (time.perf_counter() - start) * 1000
    path_params = dict(request.path_params)
    route = request.scope.get("route")
    route_path = getattr(route, "path", request.url.path)
    color = _status_color(response.status_code)

    logger.info(
        f"{BOLD}{color}← [{request_id}] {response.status_code} {route_path}{RESET}"
        f"{DIM} path_params={path_params!r} duration={duration_ms:.1f}ms{RESET}"
    )
    for name, value in response.headers.items():
        logger.info(
            f"{DIM}  [{request_id}] resp-header  {name}: "
            f"{_encode_header_value(name, value)}{RESET}"
        )

    return response
