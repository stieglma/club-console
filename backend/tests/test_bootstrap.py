"""Private credential delivery and deliberate migration/recovery behavior."""

import importlib
import io
import os
import stat

import pytest
from django.core.management import call_command

from club_console_backend.accounts import access
from club_console_backend.accounts.bootstrap import (
    BootstrapConfigurationError,
    initialize,
    operator_recover,
    password_path,
    write_password,
)
from club_console_backend.accounts.models import AccessLock, SecurityAudit, User

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def private_bootstrap(settings, tmp_path):
    os.chmod(tmp_path, 0o700)
    settings.BOOTSTRAP_PASSWORD_FILE = str(tmp_path / "bootstrap-password")
    settings.AUTH_TOTP_REQUIRED = False
    AccessLock.objects.get_or_create(pk=1)


def test_first_start_password_private_and_restart_after_file_removal(settings, caplog):
    initialize()
    user = User.objects.get(is_bootstrap=True)
    path = password_path()
    temporary = path.read_text().strip()
    assert user.username == "admin"
    assert user.check_password(temporary)
    assert user.password_change_required
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert temporary not in caplog.text
    before = user.password
    path.unlink()
    # Restart while initial password change is still pending also succeeds.
    initialize()
    user.refresh_from_db()
    assert user.password == before
    assert not path.exists()
    user.password_change_required = False
    user.save(update_fields=["password_change_required"])
    initialize()
    assert not path.exists()
    assert User.objects.filter(is_bootstrap=True).count() == 1


def test_restart_does_not_inspect_or_require_configured_delivery_directory(settings):
    initialize()
    settings.BOOTSTRAP_PASSWORD_FILE = "/nonexistent/should-not-be-required/password"
    initialize()


def test_unsafe_directory_fails_without_saving_bootstrap(settings, tmp_path):
    os.chmod(tmp_path, 0o755)
    with pytest.raises(BootstrapConfigurationError):
        initialize()
    assert not User.objects.filter(is_bootstrap=True).exists()


def test_missing_or_symlink_directory_rejected(settings, tmp_path):
    settings.BOOTSTRAP_PASSWORD_FILE = str(tmp_path / "missing" / "file")
    with pytest.raises(BootstrapConfigurationError):
        write_password("synthetic-password")
    actual = tmp_path / "actual"
    actual.mkdir(mode=0o700)
    link = tmp_path / "link"
    link.symlink_to(actual, target_is_directory=True)
    settings.BOOTSTRAP_PASSWORD_FILE = str(link / "file")
    with pytest.raises(BootstrapConfigurationError):
        write_password("synthetic-password")


def test_delivery_replaces_symlink_without_overwriting_target(tmp_path):
    target = tmp_path / "untouched"
    target.write_text("sentinel")
    password_path().symlink_to(target)
    write_password("synthetic-password")
    assert target.read_text() == "sentinel"
    assert not password_path().is_symlink()


def test_operator_recovery_replaces_password_revokes_version_and_keeps_mfa():
    from allauth.mfa.models import Authenticator

    initialize()
    user = User.objects.get(is_bootstrap=True)
    old_password = password_path().read_text().strip()
    Authenticator.objects.create(
        user=user, type="totp", data={"secret": "synthetic-encrypted-fixture"}
    )
    version = user.security_version
    path = operator_recover(str(user.identity))
    temporary = path.read_text().strip()
    user.refresh_from_db()
    assert user.check_password(temporary)
    assert not user.check_password(old_password)
    assert user.security_version > version
    assert user.password_change_required
    assert Authenticator.objects.filter(user=user).exists()
    assert temporary not in str(list(SecurityAudit.objects.values()))
    operator_recover(str(user.identity), reset_authenticator=True)
    assert not Authenticator.objects.filter(user=user).exists()


def test_recovery_command_prints_only_file_path_and_explicit_reset_option():
    initialize()
    output = io.StringIO()
    call_command("recover_account", "--bootstrap", stdout=output)
    assert str(password_path()) in output.getvalue()
    assert password_path().read_text().strip() not in output.getvalue()


def test_nonbootstrap_recovery_separate_file_and_does_not_activate_disabled():
    initialize()
    user = User.objects.create_user(
        username="disabled",
        password="synthetic",
        state=User.State.DISABLED,
        is_active=False,
    )
    path = operator_recover(str(user.identity))
    assert path != password_path()
    user.refresh_from_db()
    assert not access.login_allowed(user)
    assert not user.is_active
    assert user.state == User.State.DISABLED


def test_bootstrap_disable_requires_another_usable_admin(settings):
    initialize()
    settings.DISABLE_DEFAULT_ADMIN_ACCOUNT = True
    with pytest.raises(access.AccessDenied, match="last_technical_admin"):
        initialize()
    User.objects.create_user(
        username="personal-admin",
        password="synthetic",
        is_technical_admin=True,
        password_change_required=False,
    )
    initialize()
    bootstrap = User.objects.get(is_bootstrap=True)
    assert bootstrap.bootstrap_login_disabled
    assert not access.login_allowed(bootstrap)
    settings.DISABLE_DEFAULT_ADMIN_ACCOUNT = False
    initialize()
    bootstrap.refresh_from_db()
    assert not bootstrap.bootstrap_login_disabled
    assert bootstrap.password_change_required


def test_automatic_location_is_private_and_instance_specific(settings):
    settings.BOOTSTRAP_PASSWORD_FILE = ""
    path = password_path()
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert path.parent.stat().st_uid == os.getuid()
    settings.SECRET_KEY = "different-public-test-key"
    assert password_path() != path


@pytest.mark.parametrize(
    "names", [["User", "user"], ["person@example.org"], ["ümlaut"], ["invalid space"]]
)
def test_migration_fails_safely_without_identity_values_in_error(names):
    migration = importlib.import_module(
        "club_console_backend.accounts.migrations.0007_remove_setupgrant_user_and_more"
    )

    class Rows:
        def values_list(self, *args, **kwargs):
            return self

        def iterator(self):
            return iter(names)

    class HistoricalUser:
        objects = Rows()

    class Apps:
        def get_model(self, *args):
            return HistoricalUser

    with pytest.raises(RuntimeError) as error:
        migration.validate_and_transition(Apps(), None)
    for name in names:
        assert name not in str(error.value)
