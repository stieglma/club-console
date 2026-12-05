"""Password verification is per-account, never cross-account serialization."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from django.db import close_old_connections
from django.test import Client

from club_console_backend.accounts import access
from club_console_backend.accounts.credentials import issue_password_recovery
from club_console_backend.accounts.models import AccessLock, User


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("mutation", ["password", "disable", "authenticator"])
def test_inflight_authentication_and_revocation_are_serialized_per_account(
    settings, monkeypatch, mutation
):
    from club_console_backend.accounts.credentials import reset_authenticator

    settings.AUTH_TOTP_REQUIRED = False
    AccessLock.objects.get_or_create(pk=1)
    access.seed_defaults()
    password = "public-testing-password-731!"
    slow = User.objects.create_user(
        username="slow", password=password, password_change_required=False
    )
    other = User.objects.create_user(
        username="other",
        password=password,
        password_change_required=False,
        is_technical_admin=True,
    )
    verifying, release, invalidated = Event(), Event(), Event()
    original = User.check_password

    def pause_verification(candidate, supplied):
        if candidate.pk == slow.pk:
            verifying.set()
            assert release.wait(timeout=10)
        return original(candidate, supplied)

    monkeypatch.setattr(User, "check_password", pause_verification)

    def login(account, *, await_reset=False):
        close_old_connections()
        try:
            client = Client(enforce_csrf_checks=True)
            client.get("/api/csrf")
            response = client.post(
                "/_allauth/browser/v1/auth/login",
                data=json.dumps({"username": account.username, "password": password}),
                content_type="application/json",
                HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
            )
            if await_reset:
                assert invalidated.wait(timeout=10)
                state = client.get("/api/auth/session")
                # First request can report expiry, subsequent discovery is anonymous.
                if state.status_code == 401:
                    state = client.get("/api/auth/session")
                return state.json()["authenticated"]
            return response.status_code
        finally:
            close_old_connections()

    def reset():
        close_old_connections()
        try:
            if mutation == "password":
                issue_password_recovery(other, slow.pk)
            elif mutation == "disable":
                access.update_account(other, slow.pk, active=False)
            else:
                reset_authenticator(other, slow.pk)
            invalidated.set()
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=3) as pool:
        pending = pool.submit(login, slow, await_reset=True)
        try:
            assert verifying.wait(timeout=5)
            assert pool.submit(login, other).result(timeout=5) == 200
            # A different account's administrative mutation also finishes while
            # expensive verification is paused, proving no global lock is held.
            created, _ = access.create_account(other, "unrelated")
            assert created.pk
            reset_future = pool.submit(reset)
        finally:
            release.set()
        reset_future.result(timeout=10)
        assert pending.result(timeout=10) is False
