"""ASGI-only bootstrap and explicit offline temporary-password delivery."""

import hashlib
import logging
import os
import stat
import tempfile
import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction

from .access import (
    access_lock,
    audit,
    ensure_other_admin,
    revoke_sessions,
    seed_defaults,
)
from .models import User

logger = logging.getLogger(__name__)


class BootstrapConfigurationError(ImproperlyConfigured):
    """Only fixed, secret-free operator guidance belongs in these messages."""


def password_path() -> Path:
    if settings.BOOTSTRAP_PASSWORD_FILE:
        return Path(settings.BOOTSTRAP_PASSWORD_FILE).absolute()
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
    return directory / "bootstrap-password"


def private_directory(path: Path) -> int:
    from club_console_backend.delivery import FRONTEND_BUILD_DIR

    destination = path.parent.resolve() / path.name
    served_roots = (FRONTEND_BUILD_DIR, FRONTEND_BUILD_DIR.parents[2] / "frontend")
    if any(destination.is_relative_to(root.resolve()) for root in served_roots):
        raise BootstrapConfigurationError(
            "Credential files must be outside the served frontend tree"
        )
    try:
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as error:
        raise BootstrapConfigurationError(
            "Credential directory must exist and be private"
        ) from error
    info = os.fstat(fd)
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        os.close(fd)
        raise BootstrapConfigurationError(
            "Credential directory must be owned by the process user and mode 0700"
        )
    return fd


def write_password(password: str, *, destination: Path | None = None) -> Path:
    path = destination or password_path()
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
            output.write(password + "\n")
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


def initialize() -> None:
    # Hash outside the global administrative lock. The candidate is never saved
    # or delivered if another worker has already created the bootstrap account.
    password = str(uuid.uuid4())
    candidate = User(username="admin", is_bootstrap=True, is_technical_admin=True)
    candidate.set_password(password)
    with transaction.atomic():
        access_lock()
        seed_defaults()
        bootstrap = User.objects.filter(is_bootstrap=True).first()
        if bootstrap is None:
            candidate.save()
            bootstrap = candidate
            path = write_password(password)
            audit("bootstrap.created", target=bootstrap)
            transaction.on_commit(
                lambda: logger.warning("Bootstrap temporary-password file: %s", path)
            )
        # Never inspect the delivery file on restart, nor rotate an existing
        # password. Its removal after delivery is expected.
        if settings.DISABLE_DEFAULT_ADMIN_ACCOUNT:
            ensure_other_admin(bootstrap)
            if not bootstrap.bootstrap_login_disabled:
                bootstrap.bootstrap_login_disabled = True
                bootstrap.save(update_fields=["bootstrap_login_disabled"])
                revoke_sessions(bootstrap)
                audit("bootstrap.login_disabled", target=bootstrap)
        elif bootstrap.bootstrap_login_disabled:
            bootstrap.bootstrap_login_disabled = False
            bootstrap.save(update_fields=["bootstrap_login_disabled"])
            revoke_sessions(bootstrap)
            audit("bootstrap.login_enabled", target=bootstrap)


def operator_recover(identity: str, *, reset_authenticator: bool = False) -> Path:
    password = str(uuid.uuid4())
    replacement = User()
    replacement.set_password(password)
    with transaction.atomic():
        access_lock()
        user = User.objects.select_for_update().get(identity=identity)
        revoke_sessions(user)
        user.password = replacement.password
        user.password_change_required = True
        user.recovery_notice = "operator_recovery"
        user.save(
            update_fields=["password", "password_change_required", "recovery_notice"]
        )
        if reset_authenticator:
            from allauth.mfa.models import Authenticator

            Authenticator.objects.filter(user=user).delete()
        destination = password_path()
        if not user.is_bootstrap:
            destination = destination.with_name(f"account-{user.identity}-password")
        path = write_password(password, destination=destination)
        audit(
            "operator.account_recovered",
            target=user,
            notification_required=True,
            authenticator_reset=reset_authenticator,
        )
    return path
