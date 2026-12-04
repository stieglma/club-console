"""Deterministic reset races at allauth's documented proof boundary."""

import pytest
from allauth.account.signals import authentication_step_completed
from django.test import Client
from test_authentication import (
    HEADLESS,
    current_code,
    enroll,
    login,
    post,
    session,
    user,
)
from test_authentication import state as state

from club_console_backend.accounts.credentials import (
    issue_password_recovery,
    reset_authenticator,
)

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("method", ["password", "mfa"])
def test_revocation_after_proof_cannot_publish_credentials(method):
    actor = user("actor", technical=True)
    target = user("target")
    first = Client(enforce_csrf_checks=True)
    assert login(first, target).status_code == 200
    secret = enroll(first)
    candidate = Client(enforce_csrf_checks=True)
    if method == "mfa":
        assert login(candidate, target).status_code == 401

    def reset_after_proof(sender, user, method: str, **kwargs):
        if method == proof and user.pk == target.pk:
            if method == "password":
                issue_password_recovery(actor, target.pk)
            else:
                reset_authenticator(actor, target.pk)

    proof = method
    authentication_step_completed.connect(reset_after_proof, weak=False)
    try:
        if method == "password":
            assert login(candidate, target).status_code != 200
        else:
            result = post(
                candidate,
                HEADLESS + "auth/2fa/authenticate",
                {"code": current_code(secret)},
            )
            assert result.status_code == 401
    finally:
        authentication_step_completed.disconnect(reset_after_proof)
    assert not session(candidate)["authenticated"]
    assert candidate.get("/api/administration/groups").status_code == 401


def test_interrupted_enrollment_cannot_restore_secret_after_reset(settings):
    actor = user("actor", technical=True)
    target = user("target")
    client = Client(enforce_csrf_checks=True)
    assert login(client, target).status_code == 200
    secret = client.get(HEADLESS + "account/authenticators/totp").json()["meta"][
        "secret"
    ]
    reset_authenticator(actor, target.pk)
    result = post(
        client, HEADLESS + "account/authenticators/totp", {"code": current_code(secret)}
    )
    assert result.status_code == 401
    assert not session(client)["authenticated"]
    fresh = Client(enforce_csrf_checks=True)
    assert login(fresh, target).status_code == 200
    new_secret = fresh.get(HEADLESS + "account/authenticators/totp").json()["meta"][
        "secret"
    ]
    assert new_secret != secret


def test_discovery_cleans_revoked_sessions_without_blocking_frontend_bootstrap():
    actor = user("actor", technical=True)
    target = user("target")
    client = Client(enforce_csrf_checks=True)
    assert login(client, target).status_code == 200
    issue_password_recovery(actor, target.pk)
    assert client.get("/api/csrf").status_code == 200
    assert not session(client)["authenticated"]
    response = client.get("/api/administration/groups")
    assert response.status_code == 401
    assert response.json()["code"] == "authentication_required"
