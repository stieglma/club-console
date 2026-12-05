"""Narrow headless surface and security-version revocation.

Allauth owns authentication stages. Our only interrupted-login state is a version
snapshot recorded by its documented authentication_step_completed signal. A short
per-account transaction prevents credential replacement racing authentication or
an enrollment write; no cross-account lock surrounds password checking.
"""

import time
from contextlib import nullcontext

from django.contrib.auth import logout
from django.db import transaction
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware

from .access import login_allowed, totp_enrolled
from .models import User
from .security import proved_factor, recent_assurance

HEADLESS = "/_allauth/browser/v1/"
ALLOWED = {
    "auth/session": {"GET", "DELETE"},
    "auth/login": {"POST"},
    "auth/reauthenticate": {"POST"},
    "auth/2fa/authenticate": {"POST"},
    "auth/2fa/reauthenticate": {"POST"},
    "account/authenticators": {"GET"},
    "account/authenticators/totp": {"GET", "POST"},
    "account/authenticators/recovery-codes": {"GET", "POST"},
    "account/password/change": {"POST"},
}


def error(code, status=403):
    return JsonResponse({"code": code}, status=status)


class SecurityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith(("/_allauth/", "/api/")):
            return self.get_response(request)
        headless = request.path.startswith("/_allauth/")
        route = request.path.removeprefix(HEADLESS)
        if headless and (
            not request.path.startswith(HEADLESS)
            or request.method not in ALLOWED.get(route, set())
        ):
            return error("not_found", 404)
        unsafe = request.method not in {"GET", "HEAD", "OPTIONS"}
        if unsafe:
            rejected = CsrfViewMiddleware(self.get_response).process_view(
                request, lambda request: None, (), {}
            )
            if rejected:
                return error("csrf_failed")
        # Serialize only credential writes, never an entire password login or
        # its IP-scoped rate-limit transaction. The backend locks checking and
        # transparent hash upgrades separately through its public authenticate.
        account_write = (
            headless
            and unsafe
            and route.startswith("account/")
            and request.user.is_authenticated
        )
        with transaction.atomic() if account_write else nullcontext():
            if account_write:
                User.objects.select_for_update().filter(pk=request.user.pk).first()
            response = self.handle(request, headless, route)
        response["Cache-Control"] = "no-store"
        response["Referrer-Policy"] = "no-referrer"
        return response

    def expired(self, request):
        logout(request)
        # Discovery must remain usable after revocation, including during app
        # startup. Never trust arbitrary new authentication-prefixed routes.
        if request.method == "GET" and request.path in {
            "/api/csrf",
            "/api/auth/session",
            HEADLESS + "auth/session",
        }:
            return self.get_response(request)
        return error("session_expired", 401)

    def handle(self, request, headless, route):
        snapshot = request.session.get("credential_version")
        if snapshot:
            current = User.objects.filter(pk=snapshot[0]).first()
            if (
                current is None
                or not login_allowed(current)
                or snapshot != [current.pk, current.security_version]
            ):
                return self.expired(request)
        if request.user.is_authenticated:
            current = User.objects.filter(pk=request.user.pk).first()
            if (
                current is None
                or not login_allowed(current)
                or request.session.get("security_version") != current.security_version
            ):
                return self.expired(request)
            request.user = current
            if headless and route.startswith("account/"):
                if (
                    current.password_change_required
                    and route != "account/password/change"
                ):
                    return error("password_change_required")
                if (
                    route == "account/password/change"
                    and totp_enrolled(current)
                    and not proved_factor(request, recent=True)
                ):
                    # Allauth checks the current password, but does not require
                    # reauthentication for users with a usable password. Enforce
                    # the second factor here, including temporary-password users
                    # with an existing authenticator. Initial setup stays usable.
                    return error("reauthentication_required")
                if route == "account/authenticators/totp" and totp_enrolled(current):
                    return error("authenticator_already_enrolled")
                if route == "account/authenticators/recovery-codes":
                    if not totp_enrolled(current):
                        return error("mfa_enrollment_required")
                    # Enforce both factors before allauth's single-method
                    # reauthentication fallback can disclose or replace codes.
                    if not recent_assurance(request):
                        return error("reauthentication_required")
        response = self.get_response(request)
        if (
            headless
            and route == "account/authenticators/totp"
            and request.method == "POST"
            and response.status_code == 200
            and request.user.is_authenticated
        ):
            # This endpoint verifies the submitted TOTP before activation. Only
            # the enrolling session gains assurance; sibling sessions do not.
            request.session["totp_enrolled_at"] = time.time()
        snapshot = request.session.get("credential_version")
        current = User.objects.filter(pk=snapshot[0]).first() if snapshot else None
        if snapshot and (
            current is None
            or not login_allowed(current)
            or snapshot != [current.pk, current.security_version]
        ):
            return self.expired(request)
        if request.user.is_authenticated:
            if current is None or current.pk != request.user.pk:
                return self.expired(request)
            request.session["security_version"] = current.security_version
        return response
