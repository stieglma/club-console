"""ASGI-only initialization and operator file delivery; never run at import time."""

import hashlib
import logging
import os
import stat
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone

from .access import (
    access_lock,
    audit,
    ensure_other_admin,
    revoke_sessions,
    seed_defaults,
)
from .grants import issue_grant
from .models import SetupGrant, User

logger = logging.getLogger(__name__)


class BootstrapConfigurationError(ImproperlyConfigured):
    """Only fixed, secret-free operator guidance belongs in these messages."""


def link_path() -> Path:
    if settings.BOOTSTRAP_LINK_FILE:
        return Path(settings.BOOTSTRAP_LINK_FILE).absolute()
    database = settings.DATABASES["default"]
    instance = hashlib.sha256(
        (
            "|".join(
                str(database.get(key, "")) for key in ("HOST", "PORT", "NAME", "USER")
            )
            + settings.SECRET_KEY
        ).encode()
    ).hexdigest()[:16]
    directory = Path(tempfile.gettempdir()) / f"club-console-{os.getuid()}-{instance}"
    directory.mkdir(mode=0o700, exist_ok=True)
    return directory / "bootstrap-setup-link"


def private_directory(path: Path) -> int:
    from club_console_backend.delivery import FRONTEND_BUILD_DIR

    destination = path.parent.resolve() / path.name
    served_roots = (FRONTEND_BUILD_DIR, FRONTEND_BUILD_DIR.parents[2] / "frontend")
    if any(destination.is_relative_to(root.resolve()) for root in served_roots):
        raise BootstrapConfigurationError(
            "Bootstrap links must be outside the served frontend tree"
        )
    try:
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as error:
        raise BootstrapConfigurationError(
            "Bootstrap directory must exist and be private"
        ) from error
    info = os.fstat(fd)
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        os.close(fd)
        raise BootstrapConfigurationError(
            "Bootstrap directory must be owned by the process user and mode 0700"
        )
    return fd


def setup_url(token: str) -> str:
    # Fragments do not reach HTTP access logs or Referer headers.
    return f"{settings.APP_URL}/setup#token={token}"


def write_link(token: str, *, destination: Path | None = None) -> Path:
    path = destination or link_path()
    directory = private_directory(path)
    temporary = f".{path.name}.{os.urandom(16).hex()}"
    try:
        fd = os.open(
            temporary,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
            dir_fd=directory,
        )
        with os.fdopen(fd, "w") as output:
            output.write(setup_url(token) + "\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path.name, src_dir_fd=directory, dst_dir_fd=directory)
        os.fsync(directory)
    finally:
        try:
            os.unlink(temporary, dir_fd=directory)
        except FileNotFoundError:
            pass
        os.close(directory)
    return path


def remove_link() -> None:
    path = link_path()
    directory = private_directory(path)
    try:
        try:
            os.unlink(path.name, dir_fd=directory)
            os.fsync(directory)
        except FileNotFoundError:
            pass
    finally:
        os.close(directory)


@transaction.atomic
def initialize() -> None:
    access_lock()
    seed_defaults()
    bootstrap = User.objects.filter(is_bootstrap=True).first()
    if bootstrap is None:
        bootstrap = User(
            username="admin", email="", is_bootstrap=True, is_technical_admin=True
        )
        bootstrap.set_unusable_password()
        bootstrap.save()
        token = issue_grant(bootstrap, SetupGrant.Purpose.INITIAL, file_delivered=True)
        path = write_link(token)
        audit("bootstrap.created", target=bootstrap)
        transaction.on_commit(
            lambda: logger.warning("Bootstrap setup link file: %s", path)
        )
    elif bootstrap.password_change_required:
        # Never rotate an existing grant silently, even when its file was lost.
        valid = SetupGrant.objects.filter(
            user=bootstrap,
            file_delivered=True,
            consumed_at=None,
            revoked_at=None,
            expires_at__gt=timezone.now(),
        ).exists()
        if valid:
            path = link_path()
            directory = private_directory(path)
            try:
                info = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
                if (
                    not stat.S_ISREG(info.st_mode)
                    or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o600
                ):
                    raise BootstrapConfigurationError(
                        "Unsafe bootstrap setup link file"
                    )
            except FileNotFoundError as error:
                raise BootstrapConfigurationError(
                    "Bootstrap link file missing; use recover_account"
                ) from error
            finally:
                os.close(directory)
            transaction.on_commit(
                lambda: logger.warning("Bootstrap setup link file: %s", path)
            )
        else:
            logger.warning(
                "Bootstrap setup is pending; use recover_account "
                "if its setup session or link expired"
            )
    if settings.DISABLE_DEFAULT_ADMIN_ACCOUNT:
        ensure_other_admin(bootstrap)
        # Persist the operator decision across workers, including older sessions.
        if not bootstrap.bootstrap_login_disabled:
            bootstrap.bootstrap_login_disabled = True
            bootstrap.save(update_fields=["bootstrap_login_disabled"])
            revoke_sessions(bootstrap)
            audit("bootstrap.login_disabled", target=bootstrap)
    elif bootstrap.bootstrap_login_disabled:
        bootstrap.bootstrap_login_disabled = False
        bootstrap.save(update_fields=["bootstrap_login_disabled"])
        # Preserve grants explicitly issued by the operator during the outage.
        revoke_sessions(bootstrap, revoke_grants=False)
        audit("bootstrap.login_enabled", target=bootstrap)


@transaction.atomic
def operator_recover(identity: str) -> Path:
    from allauth.mfa.models import Authenticator

    access_lock()
    user = User.objects.get(identity=identity)
    # Explicit offline operation; does not change lifecycle or env-disable policy.
    revoke_sessions(user)
    user.set_unusable_password()
    user.password_change_required = True
    user.recovery_notice = "operator_recovery"
    user.save(update_fields=["password", "password_change_required", "recovery_notice"])
    Authenticator.objects.filter(user=user).delete()
    token = issue_grant(user, SetupGrant.Purpose.OPERATOR, file_delivered=True)
    destination = link_path()
    if not user.is_bootstrap:
        destination = destination.with_name(f"account-{user.identity}-setup-link")
    path = write_link(token, destination=destination)
    audit("operator.account_recovered", target=user, notification_required=True)
    return path
