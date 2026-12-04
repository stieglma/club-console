from django.core.exceptions import (
    ObjectDoesNotExist,
)
from django.core.exceptions import (
    ValidationError as DjangoValidationError,
)
from django.db import IntegrityError
from django.http import HttpRequest, JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.cache import never_cache
from ninja import NinjaAPI, Schema
from ninja.decorators import decorate_view
from ninja.errors import ValidationError as RequestValidationError

from .accounts.access import AccessDenied
from .accounts.api import admin as administration_router
from .accounts.api import router as authentication_router


def business_admission(request):
    from .accounts.security import require_session

    return require_session(request)


api = NinjaAPI(
    title="Club Console API", version="0.1.0", docs_url=None, auth=business_admission
)
api.add_router("/auth", authentication_router)
api.add_router("/administration", administration_router)


def access_error(request, error):
    status = (
        429
        if error.code == "rate_limited"
        else 401
        if error.code
        in {"authentication_required", "session_expired", "account_disabled"}
        else 403
    )
    return JsonResponse({"code": error.code}, status=status)


def validation_error(request, error):
    return JsonResponse({"code": "validation_failed"}, status=422)


def conflict_error(request, error):
    return JsonResponse({"code": "conflict"}, status=409)


def missing_error(request, error):
    return JsonResponse({"code": "not_found"}, status=404)


def request_validation_error(request, error):
    if request.path.startswith(("/api/auth/", "/api/administration/")):
        return JsonResponse({"code": "validation_failed"}, status=422)
    return api.create_response(request, {"detail": error.errors}, status=422)


api.add_exception_handler(RequestValidationError, request_validation_error)
api.add_exception_handler(AccessDenied, access_error)
api.add_exception_handler(DjangoValidationError, validation_error)
api.add_exception_handler(IntegrityError, conflict_error)
api.add_exception_handler(ObjectDoesNotExist, missing_error)


class CsrfResponse(Schema):
    token: str


@api.get("/csrf", response=CsrfResponse, operation_id="csrf_bootstrap", auth=None)
@decorate_view(never_cache)
def csrf_bootstrap(request: HttpRequest) -> CsrfResponse:
    return CsrfResponse(token=get_token(request))
