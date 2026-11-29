from django.http import HttpRequest
from ninja import NinjaAPI, Schema
from pydantic import Field

api = NinjaAPI(title="Club Console API", version="0.1.0", docs_url=None)


class ExampleRequest(Schema):
    message: str = Field(min_length=1, max_length=100)


class ExampleResponse(Schema):
    message: str
    healthy: bool


@api.post("/example", response=ExampleResponse, operation_id="example_echo")
def example_echo(request: HttpRequest, payload: ExampleRequest) -> ExampleResponse:
    return ExampleResponse(message=payload.message, healthy=True)
