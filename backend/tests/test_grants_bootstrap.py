import json
import os
import stat
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db import close_old_connections, transaction
from django.utils import timezone

from club_console_backend.accounts.access import (
    AccessDenied,
    permissions,
    seed_defaults,
)
from club_console_backend.accounts.bootstrap import (
    initialize,
    link_path,
    operator_recover,
    remove_link,
    write_link,
)
from club_console_backend.accounts.grants import (
    consume_grant,
    digest_token,
    issue_grant,
    issue_password_recovery,
    reset_authenticator,
)
from club_console_backend.accounts.models import (
    AccessLock,
    GroupPolicy,
    SecurityAudit,
    SetupGrant,
    User,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def policy(settings, tmp_path):
    settings.AUTH_TOTP_REQUIRED = False
    tmp_path.chmod(0o700)
    settings.BOOTSTRAP_LINK_FILE = str(tmp_path / "setup-link")
    AccessLock.objects.get_or_create(pk=1)


def test_grant_digest_is_keyed_and_domain_separated(settings):
    import hashlib

    token = "synthetic-high-entropy-token-fixture"
    digest = digest_token(token)
    assert len(digest) == 64
    assert (
        digest
        == hashlib.pbkdf2_hmac(
            "sha256",
            token.encode(),
            b"accounts.setup-grant\x00" + settings.SECRET_KEY.encode(),
            iterations=600_000,
            dklen=32,
        ).hex()
    )
    assert digest == digest_token(token)
    assert digest != digest_token(token + "different")
    assert (
        digest
        != hashlib.pbkdf2_hmac(
            "sha256",
            token.encode(),
            b"another-purpose\x00" + settings.SECRET_KEY.encode(),
            iterations=600_000,
            dklen=32,
        ).hex()
    )
    settings.SECRET_KEY = "synthetic-alternate-signing-key"
    assert digest != digest_token(token)


def user(email="person@example.org", *, technical=False):
    account = User(
        email=email,
        username=email,
        is_technical_admin=technical,
        password_change_required=False,
        state=User.State.ACTIVE,
    )
    account.set_password("not-a-real-password")
    account.save()
    return account


def token_from_file(path):
    return parse_qs(urlsplit(path.read_text().strip()).fragment)["token"][0]


def test_bootstrap_initialization_is_repeatable_and_logs_only_path(settings, caplog):
    with transaction.atomic():
        initialize()
    bootstrap = User.objects.get(is_bootstrap=True)
    assert bootstrap.is_technical_admin
    assert not bootstrap.has_usable_password()
    assert bootstrap.email == ""
    path = Path(settings.BOOTSTRAP_LINK_FILE)
    token = token_from_file(path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert SetupGrant.objects.get(user=bootstrap).digest == digest_token(token)
    assert token not in caplog.text
    original = path.read_bytes()
    initialize()
    assert path.read_bytes() == original
    assert User.objects.filter(is_bootstrap=True).count() == 1
    assert SetupGrant.objects.filter(user=bootstrap).count() == 1


def test_bootstrap_file_and_audit_contain_no_password(settings):
    initialize()
    path = Path(settings.BOOTSTRAP_LINK_FILE)
    assert path.read_text().startswith("http://testserver/setup#token=")
    token = token_from_file(path)
    data = json.dumps(list(SecurityAudit.objects.values("action", "details")))
    assert token not in data
    assert "bootstrap.created" in data


def test_failed_file_delivery_rolls_back_initialization(settings, tmp_path):
    settings.BOOTSTRAP_LINK_FILE = str(tmp_path / "missing" / "file")
    with pytest.raises(ImproperlyConfigured):
        initialize()
    assert not User.objects.filter(is_bootstrap=True).exists()
    assert not SetupGrant.objects.exists()
    assert not GroupPolicy.objects.exists()


def test_private_file_rejects_unsafe_parent_and_ignores_symlink_target(
    settings, tmp_path
):
    tmp_path.chmod(0o755)
    with pytest.raises(ImproperlyConfigured):
        write_link("not-secret-fixture")
    tmp_path.chmod(0o700)
    target = tmp_path / "do-not-overwrite"
    target.write_text("original")
    path = Path(settings.BOOTSTRAP_LINK_FILE)
    path.symlink_to(target)
    write_link("not-secret-fixture")
    assert not path.is_symlink()
    assert target.read_text() == "original"


def test_missing_or_expired_bootstrap_grant_is_not_silently_rotated(settings):
    initialize()
    path = Path(settings.BOOTSTRAP_LINK_FILE)
    original_digest = SetupGrant.objects.get().digest
    path.unlink()
    with pytest.raises(ImproperlyConfigured, match="recover_account"):
        initialize()
    SetupGrant.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    initialize()
    assert SetupGrant.objects.get().digest == original_digest
    assert not path.exists()


def test_bootstrap_switch_requires_other_complete_admin_and_uses_stable_identity(
    settings,
):
    initialize()
    bootstrap = User.objects.get(is_bootstrap=True)
    bootstrap.username = "renamed-fallback"
    bootstrap.save()
    settings.DISABLE_DEFAULT_ADMIN_ACCOUNT = True
    with pytest.raises(AccessDenied, match="last_technical_admin"):
        initialize()
    personal = user(technical=True)
    initialize()
    bootstrap.refresh_from_db()
    version = bootstrap.security_version
    assert SecurityAudit.objects.filter(action="bootstrap.login_disabled").count() == 1
    initialize()
    bootstrap.refresh_from_db()
    assert bootstrap.security_version == version
    settings.DISABLE_DEFAULT_ADMIN_ACCOUNT = False
    initialize()
    bootstrap.refresh_from_db()
    assert bootstrap.security_version > version
    assert personal.is_technical_admin


def test_grant_replay_expiry_and_reissue():
    target = user()
    token = issue_grant(target, SetupGrant.Purpose.PASSWORD)
    assert SetupGrant.objects.get().digest != token
    result, purpose = consume_grant(token)
    assert result.pk == target.pk
    assert purpose == SetupGrant.Purpose.PASSWORD
    with pytest.raises(AccessDenied, match="invalid_setup_link"):
        consume_grant(token)
    token = issue_grant(target, SetupGrant.Purpose.PASSWORD)
    replacement = issue_grant(target, SetupGrant.Purpose.PASSWORD)
    with pytest.raises(AccessDenied):
        consume_grant(token)
    SetupGrant.objects.filter(digest=digest_token(replacement)).update(
        expires_at=timezone.now() - timedelta(seconds=1)
    )
    with pytest.raises(AccessDenied):
        consume_grant(replacement)


def test_disabled_accounts_cannot_exchange_setup_grants(settings):
    target = user()
    token = issue_grant(target, SetupGrant.Purpose.PASSWORD)
    User.objects.filter(pk=target.pk).update(is_active=False)
    with pytest.raises(AccessDenied):
        consume_grant(token)
    assert SetupGrant.objects.get().consumed_at is None


def test_password_recovery_preserves_mfa_and_applies_strict_ceiling():
    from allauth.mfa.models import Authenticator

    seed_defaults()
    actor = user("board@example.org")
    actor.groups.add(GroupPolicy.objects.get(seed_id="board").group)
    target = user()
    target.groups.add(GroupPolicy.objects.get(seed_id="treasurer").group)
    assert not permissions(target) <= permissions(actor)
    with pytest.raises(AccessDenied, match="protected_account"):
        issue_password_recovery(actor, target.pk)
    technical = user("technical@example.org", technical=True)
    authenticator = Authenticator.objects.create(
        user=target, type="totp", data={"secret": "fixture"}
    )
    token = issue_password_recovery(technical, target.pk)
    assert Authenticator.objects.filter(pk=authenticator.pk).exists()
    target.refresh_from_db()
    assert target.security_version == 2
    assert target.password_change_required
    assert consume_grant(token)[1] == "password"


def test_authenticator_reset_protects_self_and_technical_accounts():
    from allauth.mfa.models import Authenticator

    seed_defaults()
    actor = user("board@example.org")
    actor.groups.add(GroupPolicy.objects.get(seed_id="board").group)
    target = user()
    Authenticator.objects.create(user=target, type="totp", data={})
    Authenticator.objects.create(user=target, type="recovery_codes", data={})
    reset_authenticator(actor, target.pk)
    assert not Authenticator.objects.filter(user=target).exists()
    target.refresh_from_db()
    assert target.security_version == 2
    with pytest.raises(AccessDenied, match="administrative_self_reset"):
        reset_authenticator(actor, actor.pk)
    technical = user("technical@example.org", technical=True)
    with pytest.raises(AccessDenied, match="protected_account"):
        reset_authenticator(actor, technical.pk)


def test_operator_recovery_invalidates_credentials_and_old_grants(settings):
    from allauth.mfa.models import Authenticator

    target = user(technical=True)
    old = issue_grant(target, SetupGrant.Purpose.PASSWORD)
    Authenticator.objects.create(user=target, type="totp", data={})
    path = operator_recover(str(target.identity))
    assert path != Path(settings.BOOTSTRAP_LINK_FILE)
    target.refresh_from_db()
    assert not target.has_usable_password()
    assert target.password_change_required
    assert not Authenticator.objects.filter(user=target).exists()
    assert SetupGrant.objects.get(digest=digest_token(old)).revoked_at
    assert consume_grant(token_from_file(path))[1] == "operator"


def test_default_path_is_automatic_private_and_stable(settings):
    settings.BOOTSTRAP_LINK_FILE = ""
    path = link_path()
    assert path == link_path()
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert path.parent.stat().st_uid == os.getuid()


def test_removing_link_is_idempotent(settings):
    path = write_link("fixture")
    remove_link()
    remove_link()
    assert not path.exists()


def test_operator_command_recovers_renamed_bootstrap_and_prints_only_path(settings):
    from io import StringIO

    from django.core.management import call_command

    initialize()
    bootstrap = User.objects.get(is_bootstrap=True)
    bootstrap.username = "renamed-fallback"
    bootstrap.save()
    output = StringIO()
    call_command("recover_account", "--bootstrap", stdout=output)
    token = token_from_file(Path(settings.BOOTSTRAP_LINK_FILE))
    assert token not in output.getvalue()
    assert str(settings.BOOTSTRAP_LINK_FILE) in output.getvalue()
    assert consume_grant(token)[0].pk == bootstrap.pk
    assert SecurityAudit.objects.filter(
        action="operator.account_recovered", target=bootstrap
    ).exists()


def test_security_changes_revoke_outstanding_setup_grants():
    from club_console_backend.accounts.access import update_account

    actor = user("actor@example.org", technical=True)
    target = user()
    token = issue_grant(target, SetupGrant.Purpose.PASSWORD)
    reset_authenticator(actor, target.pk)
    assert SetupGrant.objects.get(digest=digest_token(token)).revoked_at
    with pytest.raises(AccessDenied):
        consume_grant(token)
    token = issue_grant(target, SetupGrant.Purpose.PASSWORD)
    update_account(actor, target.pk, email="changed@example.org")
    assert SetupGrant.objects.get(digest=digest_token(token)).revoked_at
    token = issue_grant(target, SetupGrant.Purpose.PASSWORD)
    update_account(actor, target.pk, active=False)
    assert SetupGrant.objects.get(digest=digest_token(token)).revoked_at


def test_bootstrap_disabling_is_shared_and_reenabling_preserves_explicit_operator_grant(
    settings,
):
    from club_console_backend.accounts.access import login_allowed

    initialize()
    bootstrap = User.objects.get(is_bootstrap=True)
    user(technical=True)
    settings.DISABLE_DEFAULT_ADMIN_ACCOUNT = True
    initialize()
    bootstrap.refresh_from_db()
    assert bootstrap.bootstrap_login_disabled
    recovery_path = operator_recover(str(bootstrap.identity))
    token = token_from_file(recovery_path)
    # Model an older worker: a stale local setting cannot undo the DB decision.
    settings.DISABLE_DEFAULT_ADMIN_ACCOUNT = False
    assert not login_allowed(bootstrap)
    with pytest.raises(AccessDenied):
        consume_grant(token)
    initialize()
    bootstrap.refresh_from_db()
    assert not bootstrap.bootstrap_login_disabled
    assert consume_grant(token)[1] == "operator"


@pytest.mark.django_db(transaction=True)
def test_concurrent_grant_consumption_is_single_use():
    target = user()
    token = issue_grant(target, SetupGrant.Purpose.INITIAL)

    def exchange(_):
        close_old_connections()
        try:
            consume_grant(token)
            return "ok"
        except AccessDenied:
            return "denied"
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(exchange, range(2))) == ["denied", "ok"]


@pytest.mark.django_db(transaction=True)
def test_concurrent_bootstrap_creates_one_identity_and_one_grant(settings):
    def start(_):
        close_old_connections()
        try:
            initialize()
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(start, range(3)))
    assert User.objects.filter(is_bootstrap=True).count() == 1
    assert SetupGrant.objects.count() == 1
    assert (
        digest_token(token_from_file(Path(settings.BOOTSTRAP_LINK_FILE)))
        == SetupGrant.objects.get().digest
    )


def test_browser_bootstrap_recovery_survives_restart_without_private_file(settings):
    initialize()
    bootstrap = User.objects.get(is_bootstrap=True)
    consume_grant(token_from_file(link_path()))
    bootstrap.set_password("public-testing-password-731!")
    bootstrap.password_change_required = False
    bootstrap.state = User.State.ACTIVE
    bootstrap.save()
    remove_link()
    admin = User.objects.create_user(
        username="other-admin",
        email="other@example.org",
        password="public-testing-password-731!",
        is_technical_admin=True,
        state=User.State.ACTIVE,
        password_change_required=False,
    )
    token = issue_password_recovery(admin, bootstrap.pk)
    assert not link_path().exists()
    initialize()
    assert consume_grant(token)[0].pk == bootstrap.pk
    assert not SetupGrant.objects.get(digest=digest_token(token)).file_delivered
