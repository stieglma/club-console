"""Apply lifecycle/revocation/setup restrictions to direct allauth calls too."""

from datetime import timedelta
from typing import cast

from allauth.account.internal.flows.login import record_authentication
from allauth.account.internal.stagekit import get_pending_stage
from django.conf import settings
from django.contrib.auth import logout
from django.db import transaction
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.utils import timezone

from .access import AccessDenied, access_lock, login_allowed, totp_enrolled
from .models import User
from .security import proved_factor, require_session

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
        relevant = request.path.startswith(
            ("/_allauth/", "/api/auth/", "/api/administration/")
        )
        if not relevant:
            return self.get_response(request)
        if request.path.startswith("/_allauth/") and (
            not request.path.startswith(HEADLESS)
            or request.method
            not in ALLOWED.get(request.path.removeprefix(HEADLESS), set())
        ):
            return error("not_found", 404)
        with transaction.atomic():
            access_lock()
            response = self.handle(request)
        response["Cache-Control"] = "no-store"
        response["Referrer-Policy"] = "no-referrer"
        return response

    def handle(self, request):
        path = request.path
        route = path.removeprefix(HEADLESS)
        headless = path.startswith("/_allauth/")
        if headless and (
            not path.startswith(HEADLESS)
            or request.method not in ALLOWED.get(route, set())
        ):
            return error("not_found", 404)
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            rejected = CsrfViewMiddleware(self.get_response).process_view(
                request, lambda request: None, (), {}
            )
            if rejected:
                return error("csrf_failed")
        if request.user.is_authenticated:
            # Earlier middleware may have resolved Django's lazy user before the
            # access lock was acquired. Refresh account state under that lock.
            user = User.objects.filter(pk=request.user.pk).first()
            if user is None:
                logout(request)
                return error("session_expired", 401)
            request.user = user
            if not login_allowed(user):
                logout(request)
                return error("account_disabled", 401)
            if request.session.get("security_version") != user.security_version:
                logout(request)
                return error("session_expired", 401)
        stage = get_pending_stage(request)
        if stage:
            user = cast(User, stage.login.user)
            if not login_allowed(user) or request.session.get("partial_security") != [
                user.pk,
                user.security_version,
            ]:
                logout(request)
                return error("session_expired", 401)
        if headless and request.user.is_authenticated:
            user = request.user
            if route.startswith("account/"):
                if user.password_change_required:
                    return error("password_setup_required")
                if route == "account/authenticators/totp":
                    # No replacing an enrolled secret through the setup path.
                    if totp_enrolled(user):
                        return error("authenticator_already_enrolled")
                elif (
                    route == "account/authenticators/recovery-codes"
                    and not totp_enrolled(user)
                ):
                    return error("mfa_required")
                elif route == "account/password/change":
                    try:
                        require_session(request, recent=True)
                    except AccessDenied as exc:
                        return error(exc.code)
                elif not proved_factor(request):
                    return error("mfa_required")
        before_enrolled = request.user.is_authenticated and totp_enrolled(request.user)
        before_password = (
            request.user.password if request.user.is_authenticated else None
        )
        response = self.get_response(request)
        if request.user.is_authenticated:
            # This can become authenticated only through an allowed login flow
            # or the setup-grant endpoint, while holding the access lock.
            if "security_version" not in request.session:
                request.session.set_expiry(
                    timezone.now() + timedelta(seconds=settings.SESSION_COOKIE_AGE)
                )
            request.session["security_version"] = request.user.security_version
            request.session.pop("partial_security", None)
            if (
                headless
                and route == "account/authenticators/totp"
                and request.method == "POST"
                and response.status_code < 400
                and not before_enrolled
                and totp_enrolled(request.user)
            ):
                request.user.state = User.State.PENDING
                request.user.save(update_fields=["state"])
                record_authentication(request, request.user, method="mfa", type="totp")
            if (
                headless
                and route == "account/password/change"
                and response.status_code < 400
            ):
                from .access import revoke_sessions

                if request.user.password != before_password:
                    revoke_sessions(request.user)
                    request.session["security_version"] = request.user.security_version
        else:
            stage = get_pending_stage(request)
            if stage:
                request.session["partial_security"] = [
                    cast(User, stage.login.user).pk,
                    cast(User, stage.login.user).security_version,
                ]
        return response
