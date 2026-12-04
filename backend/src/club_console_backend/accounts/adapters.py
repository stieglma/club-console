"""Constrain maintained allauth tooling to the local-account application policy."""

import re
import time

from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.auth_backends import AuthenticationBackend as AllauthBackend
from allauth.account.authentication import get_authentication_records
from allauth.core import context
from allauth.mfa.adapter import DefaultMFAAdapter
from cryptography.fernet import Fernet
from django.conf import settings
from django.db import transaction
from django.http import JsonResponse

from .access import login_allowed
from .models import User


class AuthenticationBackend(AllauthBackend):
    def authenticate(self, request, **credentials):
        username = credentials.get("username")
        if not isinstance(username, str) or not re.fullmatch(
            r"[A-Za-z0-9_.-]{1,150}", username
        ):
            # Keep allauth's failure/timing behavior, but never interpret Unicode
            # lookalikes or email addresses as aliases for an ASCII username.
            credentials.pop("username", None)
            return super().authenticate(request, **credentials)
        # Public backend extension point. Only credential checking/hash upgrades
        # are serialized per identity; allauth's IP rate-limit work remains
        # outside this transaction, avoiding cross-account cache-row locks.
        with transaction.atomic():
            User.objects.select_for_update().filter(username__iexact=username).first()
            return super().authenticate(request, **credentials)

    def user_can_authenticate(self, user):
        return isinstance(user, User) and login_allowed(user)


class AccountAdapter(DefaultAccountAdapter):
    def pre_login(self, request, user, **kwargs):
        if not isinstance(user, User) or not login_allowed(user):
            from django.contrib.auth import logout

            logout(request)
            return JsonResponse({"code": "account_disabled"}, status=403)
        return super().pre_login(request, user, **kwargs)

    def is_reauthentication_required(self, *, app, **kwargs):
        # Supported policy extension: a just-completed password login is recent
        # assurance too. Allauth still owns any existing MFA login challenge.
        request = context.request
        if request and request.user.is_authenticated:
            if any(
                record.get("method") == "password"
                and record.get("at", 0) >= time.time() - 300
                for record in get_authentication_records(request, request.user)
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
