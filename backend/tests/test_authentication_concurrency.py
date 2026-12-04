"""Authentication work must not hold the cross-account access mutation lock."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from django.db import close_old_connections
from django.test import Client

from club_console_backend.accounts.access import seed_defaults, update_account
from club_console_backend.accounts.adapters import AuthenticationBackend
from club_console_backend.accounts.models import AccessLock, User


@pytest.mark.django_db(transaction=True)
def test_slow_password_verification_does_not_block_other_accounts(
    settings, monkeypatch
):
    settings.AUTH_TOTP_REQUIRED = False
    AccessLock.objects.get_or_create(pk=1)
    seed_defaults()
    password = "public-testing-password-731!"
    slow = User.objects.create_user(
        username="slow",
        email="slow@example.org",
        password=password,
        state=User.State.ACTIVE,
        password_change_required=False,
    )
    other = User.objects.create_user(
        username="other",
        email="other@example.org",
        password=password,
        state=User.State.ACTIVE,
        password_change_required=False,
        is_technical_admin=True,
    )
    verifying, release = Event(), Event()
    original = AuthenticationBackend._check_password

    def pause_verification(self, candidate, supplied):
        if candidate is not None and candidate.pk == slow.pk:
            verifying.set()
            assert release.wait(timeout=10)
        return original(self, candidate, supplied)

    monkeypatch.setattr(AuthenticationBackend, "_check_password", pause_verification)

    def login(email):
        close_old_connections()
        try:
            client = Client(enforce_csrf_checks=True)
            client.get("/api/csrf")
            return client.post(
                "/_allauth/browser/v1/auth/login",
                data=json.dumps({"email": email, "password": password}),
                content_type="application/json",
                HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
            ).status_code
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = pool.submit(login, slow.email)
        try:
            assert verifying.wait(timeout=5)
            assert pool.submit(login, other.email).result(timeout=5) == 200
            # The mutation also finishes while the unrelated password check is
            # paused. Its revocation must still reject that in-flight login.
            update_account(other, slow.pk, active=False)
        finally:
            release.set()
        assert pending.result(timeout=5) in {401, 403}
