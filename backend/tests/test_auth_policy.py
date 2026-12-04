import asyncio

import pytest
from django.core.exceptions import ImproperlyConfigured

from club_console_backend.accounts.configuration import validate_policy
from club_console_backend.accounts.startup import StartupApplication

PUBLIC_KEY = "dGVzdC1vbmx5LW5vdC1hLXJlYWwta2V5LTAwMDAwMDA="


@pytest.mark.parametrize(
    "totp,debug,url",
    [
        (False, False, "https://club.example.org"),
        (True, True, "https://club.example.org"),
        (True, False, "http://club.example.org"),
    ],
)
def test_production_rejects_disabled_totp_debug_or_plain_http(totp, debug, url):
    with pytest.raises(ImproperlyConfigured):
        validate_policy(
            production=True, totp=totp, debug=debug, app_url=url, key=PUBLIC_KEY
        )


def test_development_opt_out_is_explicit_and_production_secure_configuration_is_valid():
    validate_policy(
        production=False,
        totp=False,
        debug=True,
        app_url="http://127.0.0.1:8000",
        key=PUBLIC_KEY,
    )
    validate_policy(
        production=True,
        totp=True,
        debug=False,
        app_url="https://club.example.org",
        key=PUBLIC_KEY,
    )


@pytest.mark.parametrize(
    "url",
    [
        "",
        "//host",
        "https://user:pass@host",
        "https://host/path",
        "https://host?key=value",
        "https://host#fragment",
    ],
)
def test_canonical_origin_does_not_accept_credentials_paths_queries_or_fragments(url):
    with pytest.raises(ImproperlyConfigured):
        validate_policy(
            production=False, totp=True, debug=False, app_url=url, key=PUBLIC_KEY
        )


@pytest.mark.parametrize("key", ["", "invalid-key", "ü" * 44])
def test_mfa_encryption_has_no_plaintext_or_django_secret_key_fallback(key):
    with pytest.raises(ImproperlyConfigured):
        validate_policy(
            production=False,
            totp=True,
            debug=False,
            app_url="http://localhost",
            key=key,
        )


def test_pending_enrollment_secrets_are_encrypted_in_database_sessions(
    settings, caplog
):
    from allauth.mfa.totp.internal.auth import SECRET_SESSION_KEY
    from cryptography.fernet import Fernet
    from django.contrib.sessions.backends.db import SessionStore as DatabaseSessionStore

    from club_console_backend.accounts.sessions import SessionStore

    secret = "PUBLICSYNTHETICENROLLMENTSEED"
    payload = {SECRET_SESSION_KEY: secret, "ordinary": "preserved"}
    store = SessionStore()
    encoded = store.encode(payload)
    raw = DatabaseSessionStore().decode(encoded)
    assert raw[SECRET_SESSION_KEY] != secret
    assert (
        Fernet(settings.AUTH_MFA_ENCRYPTION_KEY)
        .decrypt(raw[SECRET_SESSION_KEY].encode())
        .decode()
        == secret
    )
    assert store.decode(encoded) == payload
    assert payload[SECRET_SESSION_KEY] == secret
    # A missing/wrong key fails closed without leaking the enrollment material.
    settings.AUTH_MFA_ENCRYPTION_KEY = Fernet.generate_key().decode()
    assert store.decode(encoded) == {}
    assert secret not in caplog.text


def test_asgi_initialization_runs_on_startup_only(monkeypatch):
    calls = []

    async def application(scope, receive, send):
        calls.append(scope["type"])

    wrapper = StartupApplication(application)
    monkeypatch.setattr(wrapper, "initialize", lambda: calls.append("initialize"))
    assert calls == []
    messages = iter([{"type": "lifespan.startup"}, {"type": "lifespan.shutdown"}])
    sent = []

    async def receive():
        return next(messages)

    async def send(message):
        sent.append(message)

    asyncio.run(wrapper({"type": "http"}, receive, send))
    assert calls == ["http"]
    asyncio.run(wrapper({"type": "lifespan"}, receive, send))
    assert calls == ["http", "initialize"]
    assert [message["type"] for message in sent] == [
        "lifespan.startup.complete",
        "lifespan.shutdown.complete",
    ]


def test_startup_failure_fails_closed_without_logging_exception_values(
    monkeypatch, caplog
):
    async def application(scope, receive, send):
        raise AssertionError("Must not serve requests on startup failure")

    def fail():
        raise RuntimeError("synthetic-secret-not-for-logs")

    wrapper = StartupApplication(application)
    monkeypatch.setattr(wrapper, "initialize", fail)
    sent = []

    async def receive():
        return {"type": "lifespan.startup"}

    async def send(message):
        sent.append(message)

    asyncio.run(wrapper({"type": "lifespan"}, receive, send))
    assert sent[0]["type"] == "lifespan.startup.failed"
    assert "synthetic-secret-not-for-logs" not in str(sent) + caplog.text
