from typing import Any

from django.http import HttpRequest
from django.middleware.csrf import get_token
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from ninja import NinjaAPI, Schema
from ninja.decorators import decorate_view
from pydantic import Field

api = NinjaAPI(title="Club Console API", version="0.1.0", docs_url=None)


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
