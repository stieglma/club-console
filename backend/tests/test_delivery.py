"""Exercise Django plus the real ServeStatic ASGI wrapper, not just URL routing."""

import asyncio
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit

import pytest
from asgiref.testing import ApplicationCommunicator
from asgiref.typing import ASGI3Application
from django.core.asgi import get_asgi_application
from django.core.exceptions import ImproperlyConfigured
from django.core.handlers.asgi import ASGIRequest
from django.test.client import AsyncRequestFactory

from club_console_backend import delivery


@pytest.fixture
def assembled(tmp_path: Path, monkeypatch, settings) -> ASGI3Application:
    settings.FRONTEND_ENABLED = True
    monkeypatch.setattr(delivery, "FRONTEND_BUILD_DIR", tmp_path)
    (tmp_path / "index.html").write_text("<!doctype html><title>Club Console</title>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets/index-Ab12_cd3.js").write_text("console.log('hello')")
    (tmp_path / "assets/plain.js").write_text("// plain")
    (tmp_path / "third-party").mkdir()
    (tmp_path / "third-party/THIRD_PARTY_NOTICES.txt").write_text("Notices")
    (tmp_path / "third-party/notice-Ab12_cd3.txt").write_text("Hashed-looking notice")
    (tmp_path / "private.txt").write_text("Not public")
    (tmp_path / "assets/escape.txt").symlink_to(tmp_path / "private.txt")
    return delivery.assemble_application(get_asgi_application())


def request(
    application: ASGI3Application, path: str, method: str = "GET", accept="text/html"
) -> tuple[int, dict[str, str], bytes]:
    async def run():
        scope = cast(
            ASGIRequest,
            AsyncRequestFactory().generic(method, path, headers={"accept": accept}),
        ).scope
        scope["root_path"] = ""
        # Django's factory supplies str; real ASGI servers supply query bytes.
        scope["query_string"] = urlsplit(path).query.encode("ascii")
        communicator = ApplicationCommunicator(application, scope)
        await communicator.send_input({"type": "http.request", "body": b""})
        start = await communicator.receive_output()
        body = b""
        while True:
            event = await communicator.receive_output()
            body += event.get("body", b"")
            if not event.get("more_body", False):
                break
        await communicator.wait()
        headers = {
            key.decode().lower(): value.decode() for key, value in start["headers"]
        }
        return start["status"], headers, body

    return asyncio.run(run())


@pytest.mark.parametrize("path", ["/", "/members/preview", "/members/preview/"])
@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_spa_navigation(assembled, path, method) -> None:
    status, headers, body = request(assembled, path, method)
    assert status == 200
    assert headers["content-type"] == "text/html"
    assert headers["cache-control"] == "no-cache"
    assert bool(body) == (method == "GET")


@pytest.mark.parametrize("prefix", sorted(delivery.RESERVED_PREFIXES))
@pytest.mark.parametrize("suffix", ["", "/", "/missing"])
def test_backend_namespaces_never_fall_back(assembled, prefix, suffix) -> None:
    assert request(assembled, f"/{prefix}{suffix}")[0] == 404


@pytest.mark.parametrize(
    "path",
    [
        "/assets/missing.js",
        "/third-party/missing.txt",
        "/favicon.ico",
        "/index.html",
        "/assets/%2e%2e/index.html",
        "/%2e%2e/index.html",
        "/assets/foo%5cbar.js",
        "/assets/../assets/plain.js",
        "/assets/plain.js%00",
        "/assets/escape.txt",
        "/private.txt",
    ],
)
def test_missing_files_and_traversal(assembled, path) -> None:
    assert request(assembled, path)[0] == 404


@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_static_cache_and_content_types(assembled, method) -> None:
    status, headers, body = request(assembled, "/assets/index-Ab12_cd3.js", method)
    assert status == 200
    assert "javascript" in headers["content-type"]
    assert "immutable" in headers["cache-control"]
    assert "max-age=315360000" in headers["cache-control"]
    assert headers["content-length"] == str(len("console.log('hello')"))
    assert bool(body) == (method == "GET")
    for path in (
        "/assets/plain.js",
        "/third-party/THIRD_PARTY_NOTICES.txt",
        "/third-party/notice-Ab12_cd3.txt",
    ):
        status, headers, body = request(assembled, path, method)
        assert status == 200
        assert headers["cache-control"] == "max-age=60, public"
        assert bool(body) == (method == "GET")
    assert "text/plain" in headers["content-type"]


def test_static_query_string_preserves_asset(assembled) -> None:
    status, headers, body = request(assembled, "/assets/index-Ab12_cd3.js?v=preview")
    assert status == 200
    assert "immutable" in headers["cache-control"]
    assert body == b"console.log('hello')"


def test_spa_requires_html_safe_method(assembled) -> None:
    assert request(assembled, "/members", "POST")[0] == 403
    assert request(assembled, "/members", accept="application/json")[0] == 404
    assert request(assembled, "/assets/plain.js", "POST")[0] == 405


def test_frontend_disabled_without_build(settings, tmp_path, monkeypatch) -> None:
    settings.FRONTEND_ENABLED = False
    monkeypatch.setattr(delivery, "FRONTEND_BUILD_DIR", tmp_path)
    application = get_asgi_application()
    assert delivery.assemble_application(application) is application
    assert request(application, "/")[0] == 404
    assert request(application, "/api/csrf", accept="application/json")[0] == 200


def test_enabled_requires_explicit_assembly(settings, tmp_path, monkeypatch) -> None:
    settings.FRONTEND_ENABLED = True
    monkeypatch.setattr(delivery, "FRONTEND_BUILD_DIR", tmp_path)
    with pytest.raises(ImproperlyConfigured, match="poe assemble"):
        delivery.assemble_application(get_asgi_application())
