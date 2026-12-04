"""Authorization tests intentionally exercise services without frontend routing."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.contrib.auth.models import Group
from django.contrib.auth.models import Permission as DjangoPermission
from django.core.exceptions import ValidationError
from django.db import IntegrityError, close_old_connections, transaction
from django.test import override_settings

from club_console_backend.accounts.access import (
    AccessDenied,
    change_memberships,
    configure_group,
    create_account,
    delete_account,
    delete_group,
    permissions,
    require_access,
    seed_defaults,
    set_technical_admin,
    update_account,
)
from club_console_backend.accounts.catalogue import ALL_PERMISSIONS
from club_console_backend.accounts.models import (
    AccessLock,
    GroupPolicy,
    GroupRole,
    SecurityAudit,
    User,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def development_policy(settings):
    settings.AUTH_TOTP_REQUIRED = False


@pytest.fixture
def defaults():
    AccessLock.objects.get_or_create(pk=1)
    seed_defaults()
    return {
        policy.seed_id: policy.group
        for policy in GroupPolicy.objects.select_related("group")
    }


def account(email, *, technical=False, pending=False):
    user = User(email=email, username=email, is_technical_admin=technical)
    user.set_password("not-a-real-user-password")
    if not pending:
        user.state = User.State.ACTIVE
        user.password_change_required = False
    user.save()
    return user


@pytest.fixture
def technical(defaults):
    return account("technical@example.org", technical=True)


@pytest.fixture
def board(defaults):
    user = account("board@example.org")
    user.groups.add(defaults["board"])
    return user


def assert_denied(code, function, *args, **kwargs):
    with pytest.raises(AccessDenied) as error:
        function(*args, **kwargs)
    assert error.value.code == code


def test_defaults_are_german_additive_and_do_not_imply_member_directory(defaults):
    user = account("member@example.org")
    user.groups.add(defaults["member"])
    assert permissions(user) == {"profile.read", "profile.write"}
    user.groups.add(defaults["auditor"])
    assert permissions(user) == {"profile.read", "profile.write", "finance.read"}
    assert defaults["member"].name == "Mitglied"
    assert "members.read" not in permissions(user)
    assert "finance.write" not in permissions(user)
    for key in defaults:
        assert defaults[key].policy.membership_management == "user_admin"


def test_defaults_do_not_restore_renamed_deleted_or_customized_groups(
    technical, defaults
):
    group = defaults["member"]
    group.name = "Unsere Mitglieder"
    group.save()
    GroupRole.objects.filter(policy__group=group).delete()
    delete_group(technical, defaults["auditor"].pk)
    seed_defaults()
    group.refresh_from_db()
    assert group.name == "Unsere Mitglieder"
    assert not GroupRole.objects.filter(policy__group=group).exists()
    assert not GroupPolicy.objects.filter(seed_id="auditor").exists()


def test_direct_django_permissions_never_grant_application_access(defaults):
    user = account("ordinary@example.org")
    user.user_permissions.add(DjangoPermission.objects.first())
    defaults["member"].permissions.add(DjangoPermission.objects.first())
    user.groups.add(defaults["member"])
    assert permissions(user) == {"profile.read", "profile.write"}


def test_board_can_delegate_finance_to_others_but_not_to_self(board, defaults):
    target = account("target@example.org")
    change_memberships(board, target.pk, [defaults["treasurer"].pk])
    assert "finance.write" in permissions(target)
    assert "finance.write" not in permissions(board)
    assert_denied(
        "self_elevation",
        change_memberships,
        board,
        board.pk,
        [defaults["board"].pk, defaults["treasurer"].pk],
    )
    assert "finance.write" not in permissions(board)


def test_board_can_assign_and_remove_board_members(board, defaults):
    target = account("other-board@example.org")
    change_memberships(board, target.pk, [defaults["board"].pk])
    assert "users.write" in permissions(target)
    change_memberships(board, target.pk, [])
    assert permissions(target) == set()


def test_protected_group_policy_wins_over_board_flag(board, technical, defaults):
    group = defaults["treasurer"]
    GroupPolicy.objects.filter(group=group).update(membership_management="technical")
    target = account("target@example.org")
    assert_denied("protected_group", change_memberships, board, target.pk, [group.pk])
    change_memberships(technical, target.pk, [group.pk])
    assert "finance.write" in permissions(target)
    assert_denied("protected_group", change_memberships, board, target.pk, [])


def test_ordinary_user_administrator_obeys_permission_ceiling(technical, defaults):
    group = configure_group(
        technical,
        group_id=None,
        name="Benutzerverwaltung",
        roles=["user_administrator"],
        membership_management="user_admin",
        broad_delegation=False,
    )
    actor = account("limited@example.org")
    actor.groups.add(group)
    target = create_account(actor, "NEW@example.org")
    assert target.email == "new@example.org"
    assert target.state == User.State.PENDING
    assert not target.has_usable_password()
    change_memberships(actor, target.pk, [group.pk])
    assert_denied(
        "delegation_ceiling",
        change_memberships,
        actor,
        target.pk,
        [defaults["treasurer"].pk],
    )
    assert_denied(
        "delegation_ceiling",
        change_memberships,
        actor,
        target.pk,
        [defaults["board"].pk],
    )
    assert_denied(
        "forbidden",
        configure_group,
        actor,
        group_id=None,
        name="Escalate",
        roles=[],
        membership_management="user_admin",
        broad_delegation=True,
    )


def test_board_cannot_take_over_more_privileged_accounts(board, technical, defaults):
    treasurer = account("treasurer@example.org")
    treasurer.groups.add(defaults["treasurer"])
    for target in [technical, treasurer]:
        assert_denied(
            "protected_account",
            update_account,
            board,
            target.pk,
            email="takeover@example.org",
        )
        assert_denied(
            "protected_account", update_account, board, target.pk, active=False
        )
    assert_denied("protected_account", change_memberships, board, technical.pk, [])
    assert_denied("forbidden", set_technical_admin, board, board.pk, True)


def test_last_usable_admin_and_bootstrap_are_protected(technical):
    assert_denied(
        "last_technical_admin", set_technical_admin, technical, technical.pk, False
    )
    assert_denied(
        "last_technical_admin", update_account, technical, technical.pk, active=False
    )
    pending = account("pending@example.org", technical=True, pending=True)
    assert_denied(
        "last_technical_admin", update_account, technical, technical.pk, active=False
    )
    pending.state = User.State.ACTIVE
    pending.password_change_required = False
    pending.save()
    update_account(technical, technical.pk, active=False)
    technical.refresh_from_db()
    assert technical.state == User.State.DISABLED
    bootstrap = User.objects.create(
        username="admin", is_bootstrap=True, is_technical_admin=True
    )
    assert_denied(
        "bootstrap_operator_only", update_account, pending, bootstrap.pk, active=False
    )
    assert_denied(
        "bootstrap_operator_only", set_technical_admin, pending, bootstrap.pk, False
    )


def test_delete_account_removes_identity_and_preserves_audit(technical):
    target = account("delete@example.org")
    target_id = target.pk
    identity = str(target.identity)
    delete_account(technical, target_id)
    assert not User.objects.filter(pk=target_id).exists()
    event = SecurityAudit.objects.get(action="account.deleted")
    assert event.target_id is None
    assert event.details == {"identity": identity}
    assert event.actor_id == technical.pk
    assert str(event.target_identity) == identity
    assert event.actor_identity == technical.identity


def test_revoked_actor_cannot_mutate_with_previously_checked_credentials(technical):
    from club_console_backend.accounts.access import revoke_sessions

    stale = User.objects.get(pk=technical.pk)
    revoke_sessions(technical)
    assert_denied("session_expired", create_account, stale, "denied@example.org")
    assert not User.objects.filter(email="denied@example.org").exists()


def test_deleted_actor_and_target_keep_historical_uuid_snapshots(technical):
    from club_console_backend.accounts.access import audit

    target = account("historical-target@example.org")
    actor = account("historical-actor@example.org", technical=True)
    audit("account.updated", actor, target)
    event = SecurityAudit.objects.get(action="account.updated")
    actor_identity, target_identity = actor.identity, target.identity
    delete_account(technical, target.pk)
    delete_account(technical, actor.pk)
    event.refresh_from_db()
    assert event.actor_id is None
    assert event.target_id is None
    assert event.actor_identity == actor_identity
    assert event.target_identity == target_identity


def test_delete_account_enforces_protected_accounts(board, technical):
    assert_denied("protected_account", delete_account, board, technical.pk)
    assert_denied("last_technical_admin", delete_account, technical, technical.pk)
    bootstrap = User.objects.create(
        username="admin", is_bootstrap=True, is_technical_admin=True
    )
    assert_denied("bootstrap_operator_only", delete_account, technical, bootstrap.pk)
    ordinary = account("cannot-delete@example.org")
    assert_denied("forbidden", delete_account, ordinary, board.pk)
    assert not SecurityAudit.objects.filter(action="account.deleted").exists()


def test_setup_and_state_apply_to_technical_administrators(technical):
    technical.password_change_required = True
    assert_denied("setup_required", require_access, technical)
    technical.password_change_required = False
    technical.state = User.State.DISABLED
    assert_denied("account_disabled", require_access, technical)
    technical.state = User.State.ACTIVE
    with override_settings(AUTH_TOTP_REQUIRED=True):
        assert_denied("setup_required", require_access, technical)
    assert permissions(technical) == ALL_PERMISSIONS


def test_email_uniqueness_and_admin_flags_are_database_constraints(defaults):
    account("mixed@example.org")
    with pytest.raises(IntegrityError), transaction.atomic():
        account("MIXED@example.org")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(username="no-email")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(username="staff", email="staff@example.org", is_staff=True)
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(
            username="super", email="super@example.org", is_superuser=True
        )


def test_email_change_is_not_mailbox_verification_and_revokes_sessions(technical):
    from allauth.account.models import EmailAddress

    target = account("before@example.org")
    previous_version = target.security_version
    update_account(technical, target.pk, email="AFTER@example.org")
    target.refresh_from_db()
    assert target.email == "after@example.org"
    assert target.security_version > previous_version
    assert not EmailAddress.objects.get(user=target).verified


def test_invalid_group_changes_are_atomic_and_unknown_roles_fail(technical, defaults):
    group = defaults["member"]
    with pytest.raises(ValidationError):
        configure_group(
            technical,
            group_id=group.pk,
            name="Changed",
            roles=["invented_role"],
            membership_management="user_admin",
            broad_delegation=False,
        )
    group.refresh_from_db()
    assert group.name == "Mitglied"
    with pytest.raises(ValidationError):
        change_memberships(technical, technical.pk, [99999999])
    assert technical.groups.count() == 0


def test_audit_records_only_safe_metadata(technical, defaults):
    target = create_account(technical, "target@example.org")
    change_memberships(technical, target.pk, [defaults["member"].pk])
    update_account(technical, target.pk, active=False)
    events = list(SecurityAudit.objects.values("action", "details"))
    serialized = json.dumps(events)
    assert "account.created" in serialized
    assert "account.memberships_changed" in serialized
    assert "not-a-real-user-password" not in serialized
    assert "target@example.org" not in serialized


@pytest.mark.django_db(transaction=True)
def test_concurrent_last_admin_removal_is_serialized(settings):
    settings.AUTH_TOTP_REQUIRED = False
    AccessLock.objects.get_or_create(pk=1)
    first = account("first@example.org", technical=True)
    second = account("second@example.org", technical=True)

    def remove(user):
        close_old_connections()
        try:
            set_technical_admin(user, user.pk, False)
            return "ok"
        except AccessDenied as error:
            return error.code
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(remove, [first, second]))
    assert sorted(results) == ["last_technical_admin", "ok"]
    assert User.objects.filter(is_technical_admin=True).count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_default_initialization_runs_once():
    AccessLock.objects.get_or_create(pk=1)

    def initialize(_):
        close_old_connections()
        try:
            seed_defaults()
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(initialize, range(3)))
    assert Group.objects.count() == 6
    assert (
        SecurityAudit.objects.filter(action="access.defaults_initialized").count() == 1
    )
