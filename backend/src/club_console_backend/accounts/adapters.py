"""Constrain maintained allauth tooling to the local-account application policy."""

import time

from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.auth_backends import AuthenticationBackend as AllauthBackend
from allauth.account.authentication import get_authentication_records
from allauth.core import context
from allauth.mfa.adapter import DefaultMFAAdapter
from cryptography.fernet import Fernet
from django.conf import settings
from django.http import JsonResponse

from .access import login_allowed, totp_enrolled
from .models import User


class AuthenticationBackend(AllauthBackend):
    def _check_password(self, user, password):
        result = super()._check_password(user, password)
        if isinstance(result, User) and context.request is not None:
            # Keep the version of the object whose password was actually checked;
            # allauth may reload the user when constructing a pending MFA stage.
            context.request._verified_security = [result.pk, result.security_version]
        return result

    def _authenticate_by_username(self, username, password):
        if username.casefold() != "admin":
            return None
        return self._check_password(
            User.objects.filter(is_bootstrap=True).first(), password
        )

    def user_can_authenticate(self, user):
        return isinstance(user, User) and login_allowed(user)


class AccountAdapter(DefaultAccountAdapter):
    def pre_login(self, request, user, **kwargs):
        if not isinstance(user, User) or not login_allowed(user):
            from allauth.account.internal.stagekit import clear_login

            clear_login(request)
            return JsonResponse({"code": "account_disabled"}, status=403)
        return super().pre_login(request, user, **kwargs)

    def is_reauthentication_required(self, *, app, **kwargs):
        request = context.request
        if request and request.user.is_authenticated:
            from .security import proved_factor

            recent_password = any(
                record.get("method") == "password"
                and record.get("at", 0) >= time.time() - 300
                for record in get_authentication_records(request, request.user)
            )
            if recent_password and (
                not totp_enrolled(request.user) or proved_factor(request, recent=True)
            ):
                return False
        return True

    def is_open_for_signup(self, request):
        return False

    def send_mail(self, template_prefix, email, context):
        # There is deliberately no SMTP or email-authentication fallback.
        raise RuntimeError("Application email delivery is not configured")

    def send_notification_mail(self, *args, **kwargs):
        return None


class MFAAdapter(DefaultMFAAdapter):
    def encrypt(self, text: str) -> str:
        return Fernet(settings.AUTH_MFA_ENCRYPTION_KEY).encrypt(text.encode()).decode()

    def decrypt(self, encrypted_text: str) -> str:
        return (
            Fernet(settings.AUTH_MFA_ENCRYPTION_KEY)
            .decrypt(encrypted_text.encode())
            .decode()
        )

    def can_delete_authenticator(self, authenticator):
        return False
