"""One-use provisioning grants. Raw tokens exist only at the delivery boundary."""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .access import (
    AccessDenied,
    access_lock,
    audit,
    can_manage_sensitive,
    locked_actor,
    login_allowed,
    revoke_sessions,
)
from .models import SetupGrant, User


def digest_token(token: str) -> str:
    """Derive a purpose-separated lookup key for a random 256-bit bearer token."""
    return hashlib.pbkdf2_hmac(
        "sha256",
        token.encode(),
        b"accounts.setup-grant\x00" + settings.SECRET_KEY.encode(),
        iterations=600_000,
        dklen=32,
    ).hex()


def issue_grant(user: User, purpose: str, *, file_delivered: bool = False) -> str:
    """Caller holds the access lock and is responsible for secure delivery."""
    now = timezone.now()
    SetupGrant.objects.filter(user=user, consumed_at=None, revoked_at=None).update(
        revoked_at=now
    )
    token = secrets.token_urlsafe(32)
    SetupGrant.objects.create(
        user=user,
        digest=digest_token(token),
        purpose=purpose,
        file_delivered=file_delivered,
        expires_at=now + timedelta(hours=24),
    )
    return token


@transaction.atomic
def issue_password_recovery(actor: User, target_id: int) -> str:
    access_lock()
    actor = locked_actor(actor, "users.write")
    target = User.objects.get(pk=target_id)
    can_manage_sensitive(actor, target)
    if target.pk == actor.pk:
        raise AccessDenied("use_personal_password_change")
    if not login_allowed(target):
        raise AccessDenied("account_disabled")
    revoke_sessions(target)
    target.password_change_required = True
    target.recovery_notice = "password_recovery"
    target.save(update_fields=["password_change_required", "recovery_notice"])
    purpose = (
        SetupGrant.Purpose.INITIAL
        if not target.has_usable_password()
        else SetupGrant.Purpose.PASSWORD
    )
    token = issue_grant(target, purpose)
    audit("account.password_recovery_issued", actor, target)
    return token


@transaction.atomic
def consume_grant(token: str) -> tuple[User, str]:
    if not 32 <= len(token) <= 128:
        raise AccessDenied("invalid_setup_link")
    digest = digest_token(token)
    access_lock()
    grant = SetupGrant.objects.select_related("user").filter(digest=digest).first()
    now = timezone.now()
    if (
        not grant
        or grant.consumed_at
        or grant.revoked_at
        or grant.expires_at <= now
        or not grant.user.is_active
        or grant.user.state == User.State.DISABLED
    ):
        raise AccessDenied("invalid_setup_link")
    if not login_allowed(grant.user):
        raise AccessDenied("account_disabled")
    grant.consumed_at = now
    grant.save(update_fields=["consumed_at"])
    return grant.user, grant.purpose


@transaction.atomic
def reset_authenticator(actor: User, target_id: int) -> None:
    from allauth.mfa.models import Authenticator

    access_lock()
    actor = locked_actor(actor, "users.write")
    target = User.objects.get(pk=target_id)
    if target.pk == actor.pk:
        raise AccessDenied("administrative_self_reset")
    can_manage_sensitive(actor, target)
    if not login_allowed(target):
        raise AccessDenied("account_disabled")
    if target.is_technical_admin and not actor.is_technical_admin:
        raise AccessDenied("protected_account")
    if target.is_technical_admin:
        # Reset makes this administrator temporarily unusable.
        from .access import ensure_other_admin

        ensure_other_admin(target)
    Authenticator.objects.filter(user=target).delete()
    target.state = User.State.PENDING
    target.recovery_notice = "authenticator_reset"
    target.save(update_fields=["state", "recovery_notice"])
    revoke_sessions(target)
    audit("account.authenticator_reset", actor, target, notification_required=True)
