"""Exercise supported allauth endpoints and direct application admission."""

import json
import time
from datetime import timedelta

import pytest
from allauth.account.authentication import AUTHENTICATION_METHODS_SESSION_KEY
from allauth.mfa.models import Authenticator
from allauth.mfa.totp.internal import auth as totp_auth
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.test import Client
from django.utils import timezone

from club_console_backend.accounts import access
from club_console_backend.accounts.adapters import MFAAdapter
from club_console_backend.accounts.credentials import (
    issue_password_recovery,
    reset_authenticator,
)
from club_console_backend.accounts.models import (
    AccessLock,
    GroupPolicy,
    SecurityAudit,
    User,
)

pytestmark = pytest.mark.django_db
HEADLESS = "/_allauth/browser/v1/"
PASSWORD = "public-testing-password-731!"
NEW_PASSWORD = "another-public-testing-password-732!"


@pytest.fixture(autouse=True)
def state(settings):
    settings.AUTH_TOTP_REQUIRED = False
    AccessLock.objects.get_or_create(pk=1)
    access.seed_defaults()
    cache.clear()


def user(username="local-identity", *, technical=False, pending=False):
    return User.objects.create_user(
        username=username,
        password=PASSWORD,
        is_technical_admin=technical,
        password_change_required=pending,
    )


def post(client, route, payload=None):
    client.get("/api/csrf")
    return client.post(
        route,
        data=json.dumps(payload or {}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
    )


def login(client, account, password=PASSWORD):
    return post(
        client,
        HEADLESS + "auth/login",
        {"username": account.username, "password": password},
    )


def current_code(secret):
    return totp_auth.format_hotp_value(
        totp_auth.hotp_value(secret, int(timezone.now().timestamp()) // 30)
    )


def enroll(client):
    response = client.get(HEADLESS + "account/authenticators/totp")
    assert response.status_code == 404
    info = response.json()["meta"]
    assert info["totp_url"].startswith("otpauth://totp/")
    assert (
        post(
            client,
            HEADLESS + "account/authenticators/totp",
            {"code": current_code(info["secret"])},
        ).status_code
        == 200
    )
    return info["secret"]


def session(client):
    response = client.get("/api/auth/session")
    if response.status_code == 401:
        response = client.get("/api/auth/session")
    return response.json()


def test_username_login_is_case_insensitive_and_email_login_is_disabled():
    account = user("Some.User-1_name")
    client = Client(enforce_csrf_checks=True)
    account.username = account.username.upper()
    assert login(client, account).status_code == 200
    assert session(client)["username"] == "Some.User-1_name"
    assert session(client)["admitted"]
    other = Client(enforce_csrf_checks=True)
    assert (
        post(
            other,
            HEADLESS + "auth/login",
            {"email": "person@example.org", "password": PASSWORD},
        ).status_code
        != 200
    )


def test_temp_password_login_ordinary_change_and_signal_clear_flag():
    creator = user("creator", technical=True)
    target, temporary = access.create_account(creator, "New.User-1")
    assert target.check_password(temporary)
    assert target.password != temporary
    assert target.password_change_required
    client = Client(enforce_csrf_checks=True)
    assert login(client, target, temporary).status_code == 200
    assert session(client)["step"] == "password"
    denied = client.get("/api/administration/groups")
    assert denied.status_code == 403
    assert denied.json() == {"code": "password_change_required"}
    assert (
        post(
            client,
            HEADLESS + "account/password/change",
            {"current_password": "incorrect", "new_password": NEW_PASSWORD},
        ).status_code
        == 400
    )
    target.refresh_from_db()
    assert target.password_change_required
    assert (
        post(
            client,
            HEADLESS + "account/password/change",
            {"current_password": temporary, "new_password": NEW_PASSWORD},
        ).status_code
        == 200
    )
    target.refresh_from_db()
    assert not target.password_change_required
    assert session(client)["admitted"]
    # Admission is not authorization: no group permission was assigned.
    assert client.get("/api/administration/accounts").status_code == 403
    assert temporary not in str(list(SecurityAudit.objects.values()))


def test_admin_hash_assignment_and_transparent_upgrade_do_not_clear_flag(settings):
    account = user(pending=True)
    account.set_password(NEW_PASSWORD)
    account.save(update_fields=["password"])
    account.refresh_from_db()
    assert account.password_change_required
    old_hash = account.password
    settings.PASSWORD_HASHERS = [
        "django.contrib.auth.hashers.PBKDF2PasswordHasher",
        "django.contrib.auth.hashers.MD5PasswordHasher",
    ]
    client = Client(enforce_csrf_checks=True)
    assert login(client, account, NEW_PASSWORD).status_code == 200
    account.refresh_from_db()
    assert account.password != old_hash
    assert account.password.startswith("pbkdf2_sha256$")
    assert account.password_change_required


@pytest.mark.parametrize(
    "route",
    [
        "/api/administration/accounts",
        "/api/administration/groups",
        "/api/administration/audit",
    ],
)
def test_direct_business_endpoints_are_fail_closed(route, settings):
    client = Client(enforce_csrf_checks=True)
    response = client.get(route)
    assert response.status_code == 401
    assert response.json()["code"] == "authentication_required"
    account = user(technical=True)
    assert login(client, account).status_code == 200
    settings.AUTH_TOTP_REQUIRED = True
    response = client.get(route)
    assert response.status_code == 403
    assert response.json()["code"] == "mfa_enrollment_required"


def test_default_ninja_policy_and_only_explicit_discovery_exceptions():
    from club_console_backend.api import api, business_admission

    assert api.auth == [business_admission]
    from django.contrib.auth.models import AnonymousUser
    from ninja import NinjaAPI
    from ninja.testing import TestClient

    from club_console_backend.api import access_error

    future = NinjaAPI(auth=business_admission, urls_namespace="future_gate_test")
    future.add_exception_handler(access.AccessDenied, access_error)

    @future.get("/auth/not-a-discovery-exception")
    def future_business(request):
        return {"success": True}

    response = TestClient(future).get(
        "/auth/not-a-discovery-exception", user=AnonymousUser()
    )
    assert response.status_code == 401
    assert response.json()["code"] == "authentication_required"


def test_required_enrollment_uses_headless_data_and_no_activation_protocol(settings):
    settings.AUTH_TOTP_REQUIRED = True
    account = user(pending=True)
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    assert (
        client.get(HEADLESS + "account/authenticators/totp").json()["code"]
        == "password_change_required"
    )
    assert (
        post(
            client,
            HEADLESS + "account/password/change",
            {"current_password": PASSWORD, "new_password": NEW_PASSWORD},
        ).status_code
        == 200
    )
    assert session(client)["step"] == "enroll_totp"
    secret = enroll(client)
    account.refresh_from_db()
    assert account.state == User.State.ACTIVE
    assert session(client)["admitted"]
    authenticator = Authenticator.objects.get(user=account, type="totp")
    assert secret not in json.dumps(authenticator.data)
    assert MFAAdapter().decrypt(authenticator.data["secret"]) == secret
    codes = client.get(HEADLESS + "account/authenticators/recovery-codes")
    assert codes.status_code == 200
    assert codes.json()["data"]["unused_codes"]


def test_optional_mfa_has_no_skip_transition_and_can_enroll_later():
    account = user()
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    assert session(client)["admitted"]
    enroll(client)
    assert session(client)["admitted"]
    account.refresh_from_db()
    assert account.state == User.State.ACTIVE


@pytest.mark.parametrize("required", [False, True])
def test_temp_password_never_bypasses_existing_mfa(settings, required):
    account = user()
    creator = user("creator", technical=True)
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    secret = enroll(client)
    temporary = issue_password_recovery(creator, account.pk)
    settings.AUTH_TOTP_REQUIRED = required
    target = Client(enforce_csrf_checks=True)
    assert login(target, account, temporary).status_code == 401
    assert session(target)["step"] == "login"
    flows = target.get(HEADLESS + "auth/session").json()["data"]["flows"]
    assert any(
        flow["id"] == "mfa_authenticate" and flow.get("is_pending") for flow in flows
    )
    assert target.get("/api/administration/groups").status_code == 401
    assert (
        post(
            target,
            HEADLESS + "account/password/change",
            {"current_password": temporary, "new_password": NEW_PASSWORD},
        ).status_code
        != 200
    )
    assert (
        post(
            target, HEADLESS + "auth/2fa/authenticate", {"code": current_code(secret)}
        ).status_code
        == 200
    )
    assert session(target)["step"] == "password"
    assert Authenticator.objects.filter(user=account, type="totp").exists()


@pytest.mark.parametrize("factor", ["stale", "absent"])
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_password_alone_cannot_access_recovery_credentials(factor, method):
    account = user(technical=True)
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    enroll(client)
    stored = client.session
    stored.pop("totp_enrolled_at", None)
    records = stored[AUTHENTICATION_METHODS_SESSION_KEY]
    records[:] = [record for record in records if record["method"] != "mfa"]
    if factor == "stale":
        records.append({"method": "mfa", "type": "totp", "at": time.time() - 301})
    stored.save()
    assert (
        post(
            client, HEADLESS + "auth/reauthenticate", {"password": PASSWORD}
        ).status_code
        == 200
    )
    before = Authenticator.objects.get(user=account, type="recovery_codes").data
    route = HEADLESS + "account/authenticators/recovery-codes"
    response = client.get(route) if method == "GET" else post(client, route)
    assert response.status_code == 403
    assert response.json() == {"code": "reauthentication_required"}
    assert Authenticator.objects.get(user=account, type="recovery_codes").data == before
    denied = post(client, "/api/administration/accounts", {"username": "not-created"})
    assert denied.json()["code"] == "reauthentication_required"


@pytest.mark.parametrize("factor", ["totp", "recovery_codes"])
def test_valid_factor_allows_recovery_regeneration(factor):
    account = user(technical=True)
    enrollment = Client(enforce_csrf_checks=True)
    assert login(enrollment, account).status_code == 200
    secret = enroll(enrollment)
    route = HEADLESS + "account/authenticators/recovery-codes"
    codes = enrollment.get(route).json()["data"]["unused_codes"]
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 401
    code = current_code(secret) if factor == "totp" else codes[0]
    assert (
        post(client, HEADLESS + "auth/2fa/authenticate", {"code": code}).status_code
        == 200
    )
    assert client.get(route).status_code == 200
    response = post(client, route)
    assert response.status_code == 200
    replacement = response.json()["data"]["unused_codes"]
    assert replacement and not set(codes) & set(replacement)
    assert (
        post(
            client, HEADLESS + "auth/2fa/reauthenticate", {"code": replacement[0]}
        ).status_code
        == 200
    )
    assert (
        post(
            client, "/api/administration/accounts", {"username": "created-safely"}
        ).status_code
        == 200
    )


@pytest.mark.parametrize("timeout,age", [(30, 31), (600, 301)])
def test_assurance_uses_configured_timeout_for_codes_and_administration(
    settings, timeout, age
):
    settings.ACCOUNT_REAUTHENTICATION_TIMEOUT = timeout
    account = user(technical=True)
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    enroll(client)
    stored = client.session
    stored["totp_enrolled_at"] = time.time() - age
    for record in stored[AUTHENTICATION_METHODS_SESSION_KEY]:
        record["at"] = time.time() - age
    stored.save()
    expected = 200 if age < timeout else 403
    assert (
        post(client, HEADLESS + "account/authenticators/recovery-codes").status_code
        == expected
    )
    assert (
        post(
            client, "/api/administration/accounts", {"username": "timeout-test"}
        ).status_code
        == expected
    )


def test_recent_mfa_without_recent_password_cannot_access_recovery_credentials():
    account = user()
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    enroll(client)
    stored = client.session
    for record in stored[AUTHENTICATION_METHODS_SESSION_KEY]:
        record["at"] = time.time() - 301
    stored.save()
    assert (
        client.get(HEADLESS + "account/authenticators/recovery-codes").status_code
        == 403
    )
    assert (
        post(client, HEADLESS + "account/authenticators/recovery-codes").status_code
        == 403
    )


def test_recovery_codes_single_use_and_pending_login_revoked():
    account = user()
    creator = user("creator", technical=True)
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    enroll(client)
    codes = client.get(HEADLESS + "account/authenticators/recovery-codes").json()[
        "data"
    ]["unused_codes"]
    pending = Client(enforce_csrf_checks=True)
    assert login(pending, account).status_code == 401
    assert (
        post(
            pending, HEADLESS + "auth/2fa/authenticate", {"code": codes[0]}
        ).status_code
        == 200
    )
    replay = Client(enforce_csrf_checks=True)
    assert login(replay, account).status_code == 401
    assert (
        post(replay, HEADLESS + "auth/2fa/authenticate", {"code": codes[0]}).status_code
        != 200
    )
    issue_password_recovery(creator, account.pk)
    assert (
        post(replay, HEADLESS + "auth/2fa/authenticate", {"code": codes[1]}).status_code
        != 200
    )
    assert not session(replay)["authenticated"]


@pytest.mark.parametrize("action", ["password", "disable", "authenticator"])
def test_administrative_actions_revoke_all_sessions_and_interrupted_flows(action):
    creator = user("creator", technical=True)
    account = user()
    clients = [Client(enforce_csrf_checks=True) for _ in range(2)]
    assert login(clients[0], account).status_code == 200
    secret = enroll(clients[0])
    assert login(clients[1], account).status_code == 401
    if action == "password":
        issue_password_recovery(creator, account.pk)
    elif action == "disable":
        access.update_account(creator, account.pk, active=False)
    else:
        reset_authenticator(creator, account.pk)
        assert not Authenticator.objects.filter(user=account).exists()
        account.refresh_from_db()
        assert account.state == User.State.ACTIVE
    assert not session(clients[0])["authenticated"]
    assert (
        post(
            clients[1],
            HEADLESS + "auth/2fa/authenticate",
            {"code": current_code(secret)},
        ).status_code
        != 200
    )
    assert not session(clients[1])["authenticated"]


def test_personal_password_change_preserves_current_but_revokes_other_sessions():
    account = user()
    clients = [Client(enforce_csrf_checks=True) for _ in range(2)]
    for client in clients:
        assert login(client, account).status_code == 200
    assert (
        post(
            clients[0],
            HEADLESS + "account/password/change",
            {"current_password": PASSWORD, "new_password": NEW_PASSWORD},
        ).status_code
        == 200
    )
    assert session(clients[0])["admitted"]
    assert not session(clients[1])["authenticated"]


def test_absolute_session_deadline_is_not_extended_by_reads():
    client = Client(enforce_csrf_checks=True)
    assert login(client, user()).status_code == 200
    key = client.cookies["sessionid"].value
    deadline = Session.objects.get(session_key=key).expire_date
    assert (
        timedelta(hours=7, minutes=59) < deadline - timezone.now() <= timedelta(hours=8)
    )
    assert session(client)["admitted"]
    assert Session.objects.get(session_key=key).expire_date == deadline


@pytest.mark.parametrize(
    "route,method",
    [
        ("/api/auth/exchange", "post"),
        ("/api/auth/setup/password", "post"),
        ("/api/auth/setup/totp", "get"),
        ("/api/auth/setup/finish", "post"),
        (HEADLESS + "auth/signup", "post"),
        (HEADLESS + "auth/password/request", "post"),
        (HEADLESS + "account/email", "post"),
        ("/api/example", "get"),
    ],
)
def test_obsolete_and_public_signup_recovery_routes_unavailable(route, method):
    client = Client(enforce_csrf_checks=True)
    response = post(client, route) if method == "post" else client.get(route)
    assert response.status_code == 404


def test_csrf_required_for_login_password_and_enrollment():
    client = Client(enforce_csrf_checks=True)
    account = user()
    assert (
        client.post(
            HEADLESS + "auth/login",
            data=json.dumps({"username": account.username, "password": PASSWORD}),
            content_type="application/json",
        ).status_code
        == 403
    )
    assert login(client, account).status_code == 200
    assert (
        client.post(
            HEADLESS + "account/password/change",
            data="{}",
            content_type="application/json",
        ).status_code
        == 403
    )
    assert (
        client.post(
            HEADLESS + "account/authenticators/totp",
            data="{}",
            content_type="application/json",
        ).status_code
        == 403
    )


def test_permissions_are_reloaded_and_read_only_group_access_is_retained():
    account = user()
    account.groups.add(GroupPolicy.objects.get(seed_id="board").group)
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    assert client.get("/api/administration/groups").status_code == 200
    account.groups.clear()
    assert client.get("/api/administration/groups").status_code == 403
    assert client.get("/api/administration/audit").status_code == 403
    assert session(client)["admitted"]


def test_create_api_returns_temp_once_without_secret_in_audit_or_account_lists():
    creator = user("creator", technical=True)
    client = Client(enforce_csrf_checks=True)
    assert login(client, creator).status_code == 200
    result = post(client, "/api/administration/accounts", {"username": "created"})
    assert result.status_code == 200
    data = result.json()
    temporary = data["temporary_password"]
    target = User.objects.get(pk=data["id"])
    assert target.check_password(temporary)
    assert temporary not in client.get("/api/administration/accounts").content.decode()
    assert temporary not in client.get("/api/administration/audit").content.decode()
    assert "email" not in data


def test_login_rate_limit_is_shared_and_no_global_lock_is_used(monkeypatch):
    from django.core.cache.backends.db import DatabaseCache

    cache.set("shared-fixture", "seen", timeout=60)
    assert DatabaseCache("authentication_cache", {}).get("shared-fixture") == "seen"
    account = user()

    def forbidden(*args, **kwargs):
        raise AssertionError("Authentication must not take global access lock")

    monkeypatch.setattr(access, "access_lock", forbidden)
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    assert session(client)["admitted"]
    attacker = Client(enforce_csrf_checks=True)
    statuses = [login(attacker, account, "wrong").status_code for _ in range(25)]
    assert 429 in statuses or any(
        item.get("code") == "too_many_login_attempts"
        for item in login(attacker, account, "wrong").json().get("errors", [])
    )
