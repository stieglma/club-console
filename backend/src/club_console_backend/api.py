from typing import Any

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
from django.views.decorators.csrf import csrf_protect
from ninja import NinjaAPI, Schema
from ninja.decorators import decorate_view
from ninja.errors import ValidationError as RequestValidationError
from pydantic import Field

from .accounts.access import AccessDenied
from .accounts.api import admin as administration_router
from .accounts.api import router as authentication_router

api = NinjaAPI(title="Club Console API", version="0.1.0", docs_url=None)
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


class ExampleRequest(Schema):
    message: str = Field(min_length=1, max_length=100)


class ExampleResponse(Schema):
    message: str
    healthy: bool


class ValidationDetail(Schema):
    # Ninja removes Pydantic's input/url, but retains optional validation context.
    loc: list[str | int]
    msg: str
    type: str
    ctx: dict[str, Any] = Field(default_factory=dict)


class ValidationResponse(Schema):
    detail: list[ValidationDetail]


class CsrfResponse(Schema):
    token: str


@api.get("/csrf", response=CsrfResponse, operation_id="csrf_bootstrap")
@decorate_view(never_cache)
def csrf_bootstrap(request: HttpRequest) -> CsrfResponse:
    return CsrfResponse(token=get_token(request))


@api.post(
    "/example",
    response={200: ExampleResponse, 422: ValidationResponse},
    operation_id="example_echo",
)
@decorate_view(csrf_protect)
def example_echo(request: HttpRequest, payload: ExampleRequest) -> ExampleResponse:
    return ExampleResponse(message=payload.message, healthy=True)
