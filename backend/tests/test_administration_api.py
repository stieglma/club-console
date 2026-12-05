"""Preserved application authorization exercised through real authenticated APIs."""

import time

import pytest
from django.test import Client
from test_authentication import HEADLESS, enroll, login, post, session, user
from test_authentication import state as state

from club_console_backend.accounts import access
from club_console_backend.accounts.credentials import reset_authenticator
from club_console_backend.accounts.models import GroupPolicy

pytestmark = pytest.mark.django_db


def test_read_only_access_role_can_read_groups_but_not_write_or_read_audit():
    technical = user("technical", technical=True)
    reader = user("reader")
    group = access.configure_group(
        technical,
        group_id=None,
        name="Read access only",
        roles=["access_reader"],
        membership_management="technical",
        broad_delegation=False,
    )
    reader.groups.add(group)
    client = Client(enforce_csrf_checks=True)
    assert login(client, reader).status_code == 200
    assert client.get("/api/administration/groups").status_code == 200
    assert client.get("/api/administration/audit").status_code == 403
    payload = {
        "name": "unauthorized",
        "roles": [],
        "membership_management": "user_admin",
    }
    assert post(client, "/api/administration/groups", payload).status_code == 403
    assert not GroupPolicy.objects.filter(group__name="unauthorized").exists()


def test_sensitive_api_requires_recent_password_without_expiring_admission(monkeypatch):
    account = user(technical=True)
    client = Client(enforce_csrf_checks=True)
    assert login(client, account).status_code == 200
    future = time.time() + 301
    monkeypatch.setattr(
        "club_console_backend.accounts.security.time.time", lambda: future
    )
    result = post(client, "/api/administration/accounts", {"username": "not-created"})
    assert result.status_code == 403
    assert result.json()["code"] == "reauthentication_required"
    assert session(client)["admitted"]


def test_reset_authenticator_clears_old_codes_and_notice_after_normal_reenrollment(
    django_capture_on_commit_callbacks,
):
    actor = user("technical", technical=True)
    target = user("target")
    client = Client(enforce_csrf_checks=True)
    assert login(client, target).status_code == 200
    enroll(client)
    old_codes = client.get(HEADLESS + "account/authenticators/recovery-codes").json()[
        "data"
    ]["unused_codes"]
    reset_authenticator(actor, target.pk)
    target.refresh_from_db()
    client = Client(enforce_csrf_checks=True)
    assert login(client, target).status_code == 200
    assert session(client)["notice"] == "authenticator_reset"
    # Installed allauth emits authenticator_added on transaction commit.
    with django_capture_on_commit_callbacks(execute=True):
        enroll(client)
    assert session(client)["notice"] is None
    codes = client.get(HEADLESS + "account/authenticators/recovery-codes").json()[
        "data"
    ]["unused_codes"]
    assert not set(old_codes) & set(codes)
