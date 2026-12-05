"""Request assurance is separate from authentication and group authorization."""

import time

from allauth.account import app_settings as account_settings
from allauth.account.authentication import get_authentication_records
from django.conf import settings
from django.http import HttpResponse
from django.middleware.csrf import CsrfViewMiddleware

from .access import AccessDenied, require_access, totp_enrolled
from .models import User


def proved_factor(request, *, recent: bool = False) -> bool:
    if not request.user.is_authenticated:
        return False
    if not settings.AUTH_TOTP_REQUIRED and not totp_enrolled(request.user):
        return True
    threshold = time.time() - account_settings.REAUTHENTICATION_TIMEOUT if recent else 0
    # The successful enrollment request proved a TOTP in this session. This is
    # application assurance, not a fabricated allauth authentication record.
    if request.session.get("totp_enrolled_at", 0) > threshold:
        return True
    return any(
        item.get("method") == "mfa"
        and item.get("type") in {"totp", "recovery_codes"}
        and item.get("at", 0) > threshold
        for item in get_authentication_records(request, request.user)
    )


def recent_password(request) -> bool:
    if not request.user.is_authenticated:
        return False
    threshold = time.time() - account_settings.REAUTHENTICATION_TIMEOUT
    return any(
        item.get("method") == "password" and item.get("at", 0) > threshold
        for item in get_authentication_records(request, request.user)
    )


def recent_assurance(request) -> bool:
    return recent_password(request) and proved_factor(request, recent=True)


def require_session(request, permission=None, *, recent: bool = False):
    if not request.user.is_authenticated:
        raise AccessDenied("authentication_required")
    user = User.objects.filter(pk=request.user.pk).first()
    if user is None:
        raise AccessDenied("session_expired")
    request.user = user
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        rejected = CsrfViewMiddleware(lambda request: HttpResponse()).process_view(
            request, lambda request: HttpResponse(), (), {}
        )
        if rejected:
            raise AccessDenied("csrf_failed")
    if request.session.get("security_version") != request.user.security_version:
        raise AccessDenied("session_expired")
    if request.user.password_change_required:
        raise AccessDenied("password_change_required")
    if settings.AUTH_TOTP_REQUIRED and not totp_enrolled(request.user):
        raise AccessDenied("mfa_enrollment_required")
    require_access(request.user, permission)
    if recent and not recent_assurance(request):
        raise AccessDenied("reauthentication_required")
    return request.user
