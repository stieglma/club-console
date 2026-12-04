"""Supported allauth signals; no application-created authentication records."""

from datetime import timedelta

from allauth.account.signals import authentication_step_completed, password_changed
from allauth.mfa.signals import authenticator_added
from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.utils import timezone

from .models import User


@receiver(authentication_step_completed)
def credential_proved(sender, request, user, method, **kwargs):
    if method == "password":
        # Preserve the version proved by the password check across allauth's
        # ordinary MFA challenge. An MFA step must never upgrade this snapshot.
        request.session["credential_version"] = [user.pk, user.security_version]


@receiver(password_changed)
def password_change_completed(sender, request, user, **kwargs):
    # allauth emits this only after a successful ordinary user password change,
    # not during admin assignments or transparent password-hasher upgrades.
    User.objects.filter(pk=user.pk).update(
        password_change_required=False, recovery_notice=""
    )
    user.password_change_required = False
    user.recovery_notice = ""
    from .access import revoke_sessions

    revoke_sessions(user)
    request.session["credential_version"] = [user.pk, user.security_version]
    request.session["security_version"] = user.security_version


@receiver(authenticator_added)
def enrollment_notice_completed(sender, request, user, authenticator, **kwargs):
    if authenticator.type == "totp":
        User.objects.filter(
            pk=user.pk,
            security_version=user.security_version,
            recovery_notice="authenticator_reset",
        ).update(recovery_notice="")


@receiver(user_logged_in)
def login_deadline(sender, request, user, **kwargs):
    request.session.set_expiry(
        timezone.now() + timedelta(seconds=settings.SESSION_COOKIE_AGE)
    )
