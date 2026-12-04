"""Administrative credential replacement, separate from allauth authentication."""

import uuid

from django.db import transaction

from . import access
from .models import User


def issue_password_recovery(actor: User, target_id: int) -> str:
    password = str(uuid.uuid4())
    replacement = User()
    replacement.set_password(password)
    with transaction.atomic():
        access.access_lock()
        actor = access.locked_actor(actor, "users.write")
        target = User.objects.select_for_update().get(pk=target_id)
        access.can_manage_sensitive(actor, target)
        if target.pk == actor.pk:
            raise access.AccessDenied("use_personal_password_change")
        if not access.login_allowed(target):
            raise access.AccessDenied("account_disabled")
        if target.is_technical_admin:
            access.ensure_other_admin(target)
        access.revoke_sessions(target)
        target.password = replacement.password
        target.password_change_required = True
        target.recovery_notice = "password_recovery"
        target.save(
            update_fields=["password", "password_change_required", "recovery_notice"]
        )
        access.audit("account.password_recovery_issued", actor, target)
    return password


@transaction.atomic
def reset_authenticator(actor: User, target_id: int) -> None:
    from allauth.mfa.models import Authenticator

    access.access_lock()
    actor = access.locked_actor(actor, "users.write")
    target = User.objects.select_for_update().get(pk=target_id)
    if target.pk == actor.pk:
        raise access.AccessDenied("administrative_self_reset")
    access.can_manage_sensitive(actor, target)
    if not access.login_allowed(target):
        raise access.AccessDenied("account_disabled")
    if target.is_technical_admin:
        access.ensure_other_admin(target)
    Authenticator.objects.filter(user=target).delete()
    target.recovery_notice = "authenticator_reset"
    target.save(update_fields=["recovery_notice"])
    access.revoke_sessions(target)
    access.audit(
        "account.authenticator_reset", actor, target, notification_required=True
    )
