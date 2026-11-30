"""One-revision frontend delivery; never builds or discovers files per request."""

import re
from pathlib import Path

from asgiref.typing import (
    ASGI3Application,
    ASGIReceiveCallable,
    ASGISendCallable,
    Scope,
)
from blacknoise import BlackNoise
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpRequest, HttpResponse

FRONTEND_BUILD_DIR = Path(__file__).resolve().parents[2] / "build" / "frontend"
RESERVED_PREFIXES = {
    "api",
    "accounts",
    "_allauth",
    "admin",
    "static",
    "assets",
    "third-party",
}
FINGERPRINT = re.compile(r"^/assets/[^/]+-[A-Za-z0-9_-]{8,}\.[^/]+$")


def invalid_path(path: str) -> bool:
    return "\\" in path or any(part in {".", ".."} for part in path.split("/"))


def frontend_index(request: HttpRequest, route: str = "") -> HttpResponse:
    if (
        not settings.FRONTEND_ENABLED
        or request.method not in {"GET", "HEAD"}
        or route.split("/", 1)[0] in RESERVED_PREFIXES
        or invalid_path(route)
        or "." in route.rsplit("/", 1)[-1]
        or "text/html" not in request.headers.get("Accept", "")
    ):
        return HttpResponse(status=404)
    content = (FRONTEND_BUILD_DIR / "index.html").read_bytes()
    response = HttpResponse(
        content if request.method == "GET" else b"", content_type="text/html"
    )
    response["Content-Length"] = str(len(content))
    response["Cache-Control"] = "no-cache"
    return response


def assemble_application(application: ASGI3Application) -> ASGI3Application:
    if not settings.FRONTEND_ENABLED:
        return application
    if not (FRONTEND_BUILD_DIR / "index.html").is_file():
        raise ImproperlyConfigured(
            "Frontend build missing. Run uv run --locked poe assemble before serving."
        )
    static = BlackNoise(application, immutable_file_test=FINGERPRINT.fullmatch)
    static.add(FRONTEND_BUILD_DIR / "assets", "/assets/")
    static.add(FRONTEND_BUILD_DIR / "third-party", "/third-party/")

    async def delivery(
        scope: Scope, receive: ASGIReceiveCallable, send: ASGISendCallable
    ) -> None:
        if scope["type"] != "http":
            await application(scope, receive, send)
        elif invalid_path(scope["path"]):
            await send(
                {
                    "type": "http.response.start",
                    "status": 404,
                    "headers": [],
                    "trailers": False,
                }
            )
            await send({"type": "http.response.body", "body": b"", "more_body": False})
        else:
            await static(scope, receive, send)

    return delivery
