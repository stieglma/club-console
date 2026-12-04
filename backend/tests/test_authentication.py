import json
from datetime import timedelta

import pytest
from allauth.mfa.models import Authenticator
from allauth.mfa.totp.internal import auth as totp_auth
from django.core.cache import cache
from django.test import Client
from django.utils import timezone

from club_console_backend.accounts.access import revoke_sessions, seed_defaults
from club_console_backend.accounts.adapters import MFAAdapter
from club_console_backend.accounts.grants import issue_grant, reset_authenticator
from club_console_backend.accounts.models import (
    AccessLock,
    GroupPolicy,
    SetupGrant,
    User,
)

pytestmark = pytest.mark.django_db
HEADLESS = "/_allauth/browser/v1/"
PASSWORD = "public-testing-password-731!"


@pytest.fixture(autouse=True)
def state():
    AccessLock.objects.get_or_create(pk=1)
    seed_defaults()
    cache.clear()


def user(*, technical=False, pending=False):
    account = User(
        username="local-identity",
        email="person@example.org",
        is_technical_admin=technical,
        password_change_required=pending,
        state=User.State.PENDING if pending else User.State.ACTIVE,
    )
    account.set_password(PASSWORD)
    account.save()
    return account


def post(client, route, payload=None):
    client.get("/api/csrf")
    return client.post(
        route,
        data=json.dumps(payload or {}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
    )


def login(client, account):
    return post(
        client, HEADLESS + "auth/login", {"email": account.email, "password": PASSWORD}
    )


def current_code(secret):
    return totp_auth.format_hotp_value(
        totp_auth.hotp_value(secret, int(timezone.now().timestamp()) // 30)
    )


def test_throttling_state_is_shared_in_postgresql_and_setup_exchange_is_limited():
    from django.core.cache.backends.db import DatabaseCache

    other_worker = DatabaseCache("authentication_cache", {})
    cache.set("shared-throttle-fixture", "seen", timeout=60)
    assert other_worker.get("shared-throttle-fixture") == "seen"
    client = Client(enforce_csrf_checks=True)
    for _ in range(10):
        response = post(
            client, "/api/auth/exchange", {"token": "invalid-synthetic-token" * 2}
        )
        assert response.json()["code"] == "invalid_setup_link"
    second_worker_client = Client(enforce_csrf_checks=True)
    response = post(
        second_worker_client,
        "/api/auth/exchange",
        {"token": "invalid-synthetic-token" * 2},
    )
    assert response.json()["code"] == "rate_limited"


def test_email_is_case_insensitive_and_admin_alias_is_bootstrap_only(
    settings,
):
    from allauth.account.models import EmailAddress

    settings.AUTH_TOTP_REQUIRED = False
    ordinary = user()
    client = Client(enforce_csrf_checks=True)
    assert (
        post(
            client,
            HEADLESS + "auth/login",
            {"username": ordinary.username, "password": PASSWORD},
        ).status_code
        != 200
    )
    assert (
        post(
            client,
            HEADLESS + "auth/login",
            {"email": ordinary.email.upper(), "password": PASSWORD},
        ).status_code
        == 200
    )
    assert not EmailAddress.objects.filter(user=ordinary, verified=True).exists()
    sign_out(client)
    bootstrap = User(
        username="renamed-bootstrap",
        email="",
        is_bootstrap=True,
        is_technical_admin=True,
        state=User.State.ACTIVE,
        password_change_required=False,
    )
    bootstrap.set_password(PASSWORD)
    bootstrap.save()
    assert (
        post(
            client, HEADLESS + "auth/login", {"username": "ADMIN", "password": PASSWORD}
        ).status_code
        == 200
    )
    assert client.get("/api/auth/session").json()["technical_admin"]


def test_first_password_setup_and_replay_with_dev_opt_out(settings):
    settings.AUTH_TOTP_REQUIRED = False
    account = user(pending=True)
    account.set_unusable_password()
    account.save()
    token = issue_grant(account, SetupGrant.Purpose.INITIAL)
    client = Client(enforce_csrf_checks=True)
    assert client.get("/api/auth/exchange", {"token": token}).status_code == 405
    assert SetupGrant.objects.get().consumed_at is None
    response = post(client, "/api/auth/exchange", {"token": token})
    assert response.status_code == 200, response.content
    assert response.json()["step"] == "password"
    assert client.get("/api/administration/accounts").status_code == 403
    response = post(client, "/api/auth/setup/password", {"password": PASSWORD})
    assert response.status_code == 200, response.content
    assert response.json()["admitted"] is False
    assert post(client, "/api/auth/setup/finish").json()["admitted"] is True
    assert post(client, "/api/auth/exchange", {"token": token}).status_code == 403
    account.refresh_from_db()
    assert account.check_password(PASSWORD)


def test_csrf_required_for_login_exchange_and_setup(settings):
    settings.AUTH_TOTP_REQUIRED = False
    account = user(pending=True)
    token = issue_grant(account, SetupGrant.Purpose.INITIAL)
    client = Client(enforce_csrf_checks=True)
    for route, data in [
        (HEADLESS + "auth/login", {"email": account.email, "password": PASSWORD}),
        ("/api/auth/exchange", {"token": token}),
        ("/api/auth/setup/password", {"password": PASSWORD}),
    ]:
        response = client.post(
            route, data=json.dumps(data), content_type="application/json"
        )
        assert response.status_code == 403
        assert response.json()["code"] == "csrf_failed"
    assert SetupGrant.objects.get().consumed_at is None


def test_allauth_enrollment_password_order_and_encrypted_storage():
    account = user(pending=True)
    token = issue_grant(account, SetupGrant.Purpose.INITIAL)
    client = Client(enforce_csrf_checks=True)
    assert post(client, "/api/auth/exchange", {"token": token}).status_code == 200
    assert client.get(HEADLESS + "account/authenticators/totp").status_code == 403
    assert (
        post(client, "/api/auth/setup/password", {"password": PASSWORD}).status_code
        == 200
    )
    response = client.get(HEADLESS + "account/authenticators/totp")
    assert response.status_code == 404, response.content
    secret = response.json()["meta"]["secret"]
    response = post(
        client, HEADLESS + "account/authenticators/totp", {"code": current_code(secret)}
    )
    assert response.status_code == 200, response.content
    stored = Authenticator.objects.get(user=account, type="totp")
    assert secret not in json.dumps(stored.data)
    assert MFAAdapter().decrypt(stored.data["secret"]) == secret
    response = client.get(HEADLESS + "account/authenticators/recovery-codes")
    assert response.status_code == 200, response.content
    assert post(
        client, "/api/auth/setup/finish", {"recovery_codes_saved": True}
    ).json()["admitted"]


def enroll_account(client, account):
    token = issue_grant(account, SetupGrant.Purpose.INITIAL)
    post(client, "/api/auth/exchange", {"token": token})
    post(client, "/api/auth/setup/password", {"password": PASSWORD})
    secret = client.get(HEADLESS + "account/authenticators/totp").json()["meta"][
        "secret"
    ]
    response = post(
        client, HEADLESS + "account/authenticators/totp", {"code": current_code(secret)}
    )
    assert response.status_code == 200
    codes = client.get(HEADLESS + "account/authenticators/recovery-codes").json()[
        "data"
    ]["unused_codes"]
    assert (
        post(
            client, "/api/auth/setup/finish", {"recovery_codes_saved": True}
        ).status_code
        == 200
    )
    return secret, codes


def sign_out(client):
    client.get("/api/csrf")
    client.delete(
        HEADLESS + "auth/session", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value
    )


def test_totp_login_recovery_codes_are_single_use_and_stage_is_revocable():
    account = user(pending=True)
    client = Client(enforce_csrf_checks=True)
    _, codes = enroll_account(client, account)
    sign_out(client)
    assert login(client, account).status_code == 401
    assert client.get("/api/auth/session").json()["step"] == "challenge_login"
    assert client.get("/api/administration/accounts").status_code == 401
    assert (
        post(client, HEADLESS + "auth/2fa/authenticate", {"code": codes[0]}).status_code
        == 200
    )
    assert client.get("/api/auth/session").json()["admitted"]
    sign_out(client)
    assert login(client, account).status_code == 401
    assert (
        post(client, HEADLESS + "auth/2fa/authenticate", {"code": codes[0]}).status_code
        != 200
    )
    revoke_sessions(account)
    assert (
        post(client, HEADLESS + "auth/2fa/authenticate", {"code": codes[1]}).status_code
        == 401
    )
    assert not client.get("/api/auth/session").json()["authenticated"]


@pytest.mark.parametrize("required", [True, False])
def test_password_recovery_does_not_replace_existing_second_factor(settings, required):
    settings.AUTH_TOTP_REQUIRED = required
    from club_console_backend.accounts.grants import issue_password_recovery

    account = user(pending=True)
    client = Client(enforce_csrf_checks=True)
    _, codes = enroll_account(client, account)
    second = User(
        username="second",
        email="second@example.org",
        is_technical_admin=True,
        state=User.State.ACTIVE,
        password_change_required=False,
    )
    second.set_password(PASSWORD)
    second.save()
    # The service requires setup-complete actors, so enroll the second admin too.
    second.password_change_required = True
    second.state = User.State.PENDING
    second.save()
    other = Client(enforce_csrf_checks=True)
    enroll_account(other, second)
    second.refresh_from_db()
    token = issue_password_recovery(second, account.pk)
    assert client.get("/api/auth/session").status_code == 401
    assert post(client, "/api/auth/exchange", {"token": token}).status_code == 200
    assert (
        post(
            client, "/api/auth/setup/password", {"password": PASSWORD + "replacement"}
        ).status_code
        == 200
    )
    assert client.get("/api/auth/session").json()["step"] == "challenge"
    assert post(client, "/api/auth/setup/finish").status_code == 403
    assert (
        post(
            client, HEADLESS + "auth/2fa/reauthenticate", {"code": codes[0]}
        ).status_code
        == 200
    )
    assert client.get("/api/auth/session").json()["admitted"] is False
    assert post(client, "/api/auth/setup/finish").json()["admitted"]


def test_login_session_revoke_logout_and_current_permissions(settings):
    settings.AUTH_TOTP_REQUIRED = False
    account = user()
    account.groups.add(GroupPolicy.objects.get(seed_id="board").group)
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    assert client.get("/api/auth/session").json()["admitted"]
    assert client.get("/api/administration/accounts").status_code == 200
    account.groups.clear()
    assert client.get("/api/administration/accounts").status_code == 403
    revoke_sessions(account)
    assert client.get("/api/auth/session").status_code == 401
    assert client.get("/api/auth/session").json()["authenticated"] is False
    assert login(client, account).status_code == 200
    client.get("/api/csrf")
    assert client.delete(
        HEADLESS + "auth/session", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value
    ).status_code in {200, 401}
    assert client.get("/api/auth/session").json()["authenticated"] is False


def test_disabled_account_and_bootstrap_switch_apply_to_direct_allauth(settings):
    settings.AUTH_TOTP_REQUIRED = False
    account = user()
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    User.objects.filter(pk=account.pk).update(is_active=False)
    assert client.get(HEADLESS + "auth/session").status_code == 401
    assert login(client, account).status_code != 200
    User.objects.filter(pk=account.pk).update(is_active=True, is_bootstrap=True)
    settings.DISABLE_DEFAULT_ADMIN_ACCOUNT = True
    assert (
        post(
            client, HEADLESS + "auth/login", {"username": "admin", "password": PASSWORD}
        ).status_code
        != 200
    )


@pytest.mark.parametrize(
    "route,method",
    [
        ("auth/signup", "post"),
        ("auth/password/request", "post"),
        ("auth/password/reset", "post"),
        ("account/email", "post"),
        ("account/authenticators/totp", "delete"),
        ("auth/webauthn/login", "get"),
        ("auth/provider/redirect", "get"),
    ],
)
def test_deferred_and_bypass_routes_are_not_exposed(route, method):
    client = Client(enforce_csrf_checks=True)
    response = getattr(client, method)(HEADLESS + route)
    assert response.status_code == 404


def test_toggling_totp_constrains_existing_sessions_without_deleting_secrets(settings):
    settings.AUTH_TOTP_REQUIRED = False
    account = user()
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    assert client.get("/api/auth/session").json()["admitted"]
    settings.AUTH_TOTP_REQUIRED = True
    assert client.get("/api/auth/session").json()["step"] == "enroll_totp"
    assert client.get("/api/administration/accounts").status_code == 403


def test_admin_sensitive_operations_require_recent_password(settings):
    settings.AUTH_TOTP_REQUIRED = False
    account = user(technical=True)
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    session = client.session
    records = session["account_authentication_methods"]
    for record in records:
        record["at"] = (timezone.now() - timedelta(minutes=6)).timestamp()
    session["account_authentication_methods"] = records
    session.save()
    response = post(
        client, "/api/administration/accounts", {"email": "new@example.org"}
    )
    assert response.status_code == 403
    assert response.json()["code"] == "reauthentication_required"
    assert (
        post(
            client, HEADLESS + "auth/reauthenticate", {"password": PASSWORD}
        ).status_code
        == 200
    )
    assert (
        post(
            client, "/api/administration/accounts", {"email": "new@example.org"}
        ).status_code
        == 200
    )


def test_personal_password_change_preserves_current_session_and_revokes_others(
    settings,
):
    settings.AUTH_TOTP_REQUIRED = False
    account = user()
    current = Client(enforce_csrf_checks=True)
    other = Client(enforce_csrf_checks=True)
    assert login(current, account).status_code == 200
    assert login(other, account).status_code == 200
    response = post(
        current,
        HEADLESS + "account/password/change",
        {
            "current_password": PASSWORD,
            "new_password": PASSWORD + "replacement",
        },
    )
    assert response.status_code == 200, response.content
    assert current.get("/api/auth/session").json()["admitted"]
    response = other.get("/api/auth/session")
    assert response.status_code == 401 or not response.json()["authenticated"]
    account.refresh_from_db()
    assert account.check_password(PASSWORD + "replacement")


def test_sessions_have_an_absolute_eight_hour_deadline(settings):
    settings.AUTH_TOTP_REQUIRED = False
    account = user()
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    deadline = client.session.get_expiry_date()
    assert 8 * 3600 - 5 <= (deadline - timezone.now()).total_seconds() <= 8 * 3600
    client.get("/api/auth/session")
    assert client.session.get_expiry_date() == deadline


def test_reenabling_totp_requires_a_challenge_not_reenrollment(settings):
    account = user(pending=True)
    client = Client(enforce_csrf_checks=True)
    _, codes = enroll_account(client, account)
    identifiers = list(
        Authenticator.objects.filter(user=account).values_list("id", flat=True)
    )
    sign_out(client)
    settings.AUTH_TOTP_REQUIRED = False
    assert login(client, account).status_code == 401
    assert client.get("/api/auth/session").json()["step"] == "challenge_login"
    assert (
        post(client, HEADLESS + "auth/2fa/authenticate", {"code": codes[0]}).status_code
        == 200
    )
    settings.AUTH_TOTP_REQUIRED = True
    assert client.get("/api/auth/session").json()["admitted"]
    assert (
        list(Authenticator.objects.filter(user=account).values_list("id", flat=True))
        == identifiers
    )


def test_optional_setup_can_be_skipped_and_enrolled_later_with_a_qr_code(settings):
    from base64 import b64decode
    from xml.etree import ElementTree

    from allauth.mfa.totp.internal.auth import SECRET_SESSION_KEY

    settings.AUTH_TOTP_REQUIRED = False
    account = user(pending=True)
    client = Client(enforce_csrf_checks=True)
    token = issue_grant(account, SetupGrant.Purpose.INITIAL)
    post(client, "/api/auth/exchange", {"token": token})
    assert client.get("/api/auth/setup/totp").status_code == 403
    response = post(client, "/api/auth/setup/password", {"password": PASSWORD})
    assert response.json()["step"] == "enroll_totp"
    assert response.json()["totp_required"] is False
    response = client.get("/api/auth/setup/totp")
    assert response.status_code == 200
    info = response.json()
    svg = b64decode(info["qr_code"].split(",", 1)[1])
    assert ElementTree.fromstring(svg).tag == "{http://www.w3.org/2000/svg}svg"
    assert client.session[SECRET_SESSION_KEY] == info["secret"]
    assert post(client, "/api/auth/setup/finish").json()["admitted"]
    assert SECRET_SESSION_KEY not in client.session
    assert not Authenticator.objects.filter(user=account).exists()
    # The same owner can voluntarily enroll later, without changing global policy.
    info = client.get("/api/auth/setup/totp").json()
    assert (
        post(
            client,
            HEADLESS + "account/authenticators/totp",
            {"code": current_code(info["secret"])},
        ).status_code
        == 200
    )
    assert (
        post(client, "/api/auth/setup/finish").json()["code"]
        == "recovery_codes_required"
    )
    codes = client.get(HEADLESS + "account/authenticators/recovery-codes").json()[
        "data"
    ]["unused_codes"]
    assert post(
        client, "/api/auth/setup/finish", {"recovery_codes_saved": True}
    ).json()["admitted"]
    assert client.get("/api/auth/session").json()["totp_enrolled"]
    assert client.get("/api/auth/setup/totp").status_code == 403
    sign_out(client)
    assert login(client, account).status_code == 401
    assert post(client, "/api/auth/setup/finish").status_code == 401
    assert (
        post(client, HEADLESS + "auth/2fa/authenticate", {"code": codes[0]}).status_code
        == 200
    )
    assert client.get("/api/auth/session").json()["admitted"]


def test_qr_setup_requires_identity_and_recent_password(settings):
    settings.AUTH_TOTP_REQUIRED = False
    client = Client(enforce_csrf_checks=True)
    assert client.get("/api/auth/setup/totp").status_code == 401
    account = user()
    login(client, account)
    session = client.session
    records = session["account_authentication_methods"]
    for record in records:
        record["at"] = (timezone.now() - timedelta(minutes=6)).timestamp()
    session["account_authentication_methods"] = records
    session.save()
    response = client.get("/api/auth/setup/totp")
    assert response.status_code == 403
    assert response.json()["code"] == "reauthentication_required"


def test_recovery_factor_can_supply_recent_assurance_for_sensitive_administration():
    account = user(technical=True, pending=True)
    client = Client(enforce_csrf_checks=True)
    _, codes = enroll_account(client, account)
    session = client.session
    records = session["account_authentication_methods"]
    for record in records:
        if record["method"] == "mfa":
            record["at"] = (timezone.now() - timedelta(minutes=6)).timestamp()
    session["account_authentication_methods"] = records
    session.save()
    assert (
        post(
            client, "/api/administration/accounts", {"email": "new@example.org"}
        ).json()["code"]
        == "reauthentication_required"
    )
    assert (
        post(
            client, HEADLESS + "auth/2fa/reauthenticate", {"code": codes[0]}
        ).status_code
        == 200
    )
    assert (
        post(
            client, "/api/administration/accounts", {"email": "new@example.org"}
        ).status_code
        == 200
    )


def test_interrupted_setup_can_resume_after_a_fresh_password_and_factor_login():
    account = user(pending=True)
    client = Client(enforce_csrf_checks=True)
    _, codes = enroll_account(client, account)
    # Model the persisted state before the final recovery-code acknowledgement.
    User.objects.filter(pk=account.pk).update(state=User.State.PENDING)
    sign_out(client)
    assert login(client, account).status_code == 401
    assert (
        post(client, HEADLESS + "auth/2fa/authenticate", {"code": codes[0]}).status_code
        == 200
    )
    assert client.get("/api/auth/session").json()["step"] == "recovery_codes"
    response = client.get(HEADLESS + "account/authenticators/recovery-codes")
    assert response.status_code == 200
    assert codes[0] not in response.json()["data"]["unused_codes"]
    assert post(
        client, "/api/auth/setup/finish", {"recovery_codes_saved": True}
    ).json()["admitted"]


def test_application_validation_errors_are_stable_and_never_echo_passwords(settings):
    settings.AUTH_TOTP_REQUIRED = False
    account = user(technical=True)
    client = Client(enforce_csrf_checks=True)
    login(client, account)
    response = post(
        client,
        "/api/auth/setup/password",
        {"password": "synthetic-private-value" * 100},
    )
    assert response.status_code == 422
    assert response.json() == {"code": "validation_failed"}
    assert b"synthetic-private-value" not in response.content


def test_audit_is_paginated_and_technical_admin_only(settings):
    from club_console_backend.accounts.models import SecurityAudit

    settings.AUTH_TOTP_REQUIRED = False
    account = user()
    account.groups.add(GroupPolicy.objects.get(seed_id="board").group)
    client = Client(enforce_csrf_checks=True)
    login(client, account)
    assert client.get("/api/administration/audit").status_code == 403
    User.objects.filter(pk=account.pk).update(is_technical_admin=True)
    SecurityAudit.objects.bulk_create(
        [SecurityAudit(action="group.configured") for _ in range(35)]
    )
    response = client.get("/api/administration/audit?offset=2&limit=3")
    assert response.status_code == 200
    data = response.json()
    assert data["count"] >= 35
    assert len(data["items"]) == 3
    assert [item["id"] for item in data["items"]] == list(
        SecurityAudit.objects.values_list("id", flat=True)[2:5]
    )


def test_personal_authentication_activity_is_not_audited():
    from club_console_backend.accounts.models import SecurityAudit

    account = user(pending=True)
    client = Client(enforce_csrf_checks=True)
    before = SecurityAudit.objects.count()
    _, codes = enroll_account(client, account)
    sign_out(client)
    assert login(client, account).status_code == 401
    assert (
        post(client, HEADLESS + "auth/2fa/authenticate", {"code": codes[0]}).status_code
        == 200
    )
    assert (
        post(
            client,
            HEADLESS + "account/password/change",
            {"current_password": PASSWORD, "new_password": PASSWORD + "replacement"},
        ).status_code
        == 200
    )
    assert SecurityAudit.objects.count() == before


def test_creating_an_account_returns_a_restricted_single_use_link(settings):
    settings.AUTH_TOTP_REQUIRED = False
    actor = user(technical=True)
    client = Client(enforce_csrf_checks=True)
    login(client, actor)
    response = post(
        client, "/api/administration/accounts", {"email": "created@example.org"}
    )
    assert response.status_code == 200
    data = response.json()
    from urllib.parse import parse_qs, urlsplit

    token = parse_qs(urlsplit(data["setup_link"]).fragment)["token"][0]
    owner = Client(enforce_csrf_checks=True)
    assert (
        post(owner, "/api/auth/exchange", {"token": token}).json()["step"] == "password"
    )
    assert owner.get("/api/administration/accounts").status_code == 403
    assert post(owner, "/api/auth/exchange", {"token": token}).status_code == 403


def test_audit_excludes_legacy_authentication_routes(settings):
    from club_console_backend.accounts.models import SecurityAudit

    settings.AUTH_TOTP_REQUIRED = False
    actor = user(technical=True)
    client = Client(enforce_csrf_checks=True)
    login(client, actor)
    SecurityAudit.objects.create(
        action="authentication.request", details={"route": "private-route"}
    )
    response = client.get("/api/administration/audit")
    assert all(
        item["action"] != "authentication.request" for item in response.json()["items"]
    )
    assert b"private-route" not in response.content


def test_admin_reset_requires_fresh_enrollment_and_revokes_session(settings):
    settings.AUTH_TOTP_REQUIRED = False
    account = user()
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    technical = User.objects.create(
        username="technical",
        email="technical@example.org",
        is_technical_admin=True,
        state=User.State.ACTIVE,
        password_change_required=False,
    )
    technical.set_password(PASSWORD)
    technical.save()
    reset_authenticator(technical, account.pk)
    assert client.get("/api/auth/session").status_code == 401
    settings.AUTH_TOTP_REQUIRED = True
    assert login(client, account).status_code == 200
    state = client.get("/api/auth/session").json()
    assert state["step"] == "enroll_totp"
    assert state["notice"] == "authenticator_reset"


def test_pending_enrollment_uses_configured_encrypted_session(settings):
    from allauth.mfa.totp.internal.auth import SECRET_SESSION_KEY
    from django.contrib.sessions.backends.db import SessionStore as DatabaseSessionStore
    from django.contrib.sessions.models import Session

    assert settings.SESSION_ENGINE == "club_console_backend.accounts.sessions"
    account = user()
    client = Client(enforce_csrf_checks=True)
    login(client, account)
    secret = client.get("/api/auth/setup/totp").json()["secret"]
    assert client.session[SECRET_SESSION_KEY] == secret
    stored = Session.objects.get(session_key=client.session.session_key)
    raw = DatabaseSessionStore().decode(stored.session_data)
    assert raw[SECRET_SESSION_KEY] != secret
    assert MFAAdapter().decrypt(raw[SECRET_SESSION_KEY]) == secret
    assert secret not in json.dumps(raw)


def test_login_and_session_reads_do_not_take_global_access_lock(settings):
    from django.db import connection

    settings.AUTH_TOTP_REQUIRED = False
    account = user()
    statements = []

    def capture(execute, sql, params, many, context):
        statements.append(sql)
        return execute(sql, params, many, context)

    client = Client(enforce_csrf_checks=True)
    with connection.execute_wrapper(capture):
        assert login(client, account).status_code == 200
        assert client.get("/api/auth/session").json()["admitted"]
    assert not any("accounts_accesslock" in sql for sql in statements)


@pytest.mark.parametrize("mfa", [False, True])
def test_revocation_during_password_verification_cannot_publish_session(
    settings, monkeypatch, mfa
):
    from club_console_backend.accounts.adapters import AuthenticationBackend

    settings.AUTH_TOTP_REQUIRED = mfa
    account = user()
    if mfa:
        Authenticator.objects.create(
            user=account, type="totp", data={"secret": "synthetic"}
        )
    original = AuthenticationBackend._check_password

    def verify_then_revoke(self, candidate, password):
        result = original(self, candidate, password)
        if result:
            # A different worker revokes after the credential was checked.
            current = User.objects.get(pk=result.pk)
            revoke_sessions(current)
        return result

    monkeypatch.setattr(AuthenticationBackend, "_check_password", verify_then_revoke)
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 401
    assert client.get("/api/auth/session").json()["step"] == "login"
