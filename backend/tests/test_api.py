import pytest
from django.contrib.auth import get_user_model
from django.test import Client

pytestmark = pytest.mark.django_db


def test_example_success(client: Client) -> None:
    response = client.post(
        "/api/example", {"message": "Hello"}, content_type="application/json"
    )
    assert response.status_code == 200
    assert response.json() == {"message": "Hello", "healthy": True}


@pytest.mark.parametrize(
    "message",
    ["x", "x" * 100, "😀", "😀" * 51, "😀" * 100, "e\u0301" * 50, "👨‍👩‍👧‍👦" * 14],
)
def test_example_message_boundaries(client: Client, message: str) -> None:
    response = client.post(
        "/api/example", {"message": message}, content_type="application/json"
    )
    assert response.status_code == 200
    assert response.json()["message"] == message


@pytest.mark.parametrize(
    ("payload", "error_type", "context"),
    [
        ({"message": ""}, "string_too_short", {"min_length": 1}),
        ({}, "missing", None),
        ({"message": "x" * 101}, "string_too_long", {"max_length": 100}),
        ({"message": "😀" * 101}, "string_too_long", {"max_length": 100}),
        ({"message": "e\u0301" * 51}, "string_too_long", {"max_length": 100}),
        ({"message": "👨‍👩‍👧‍👦" * 15}, "string_too_long", {"max_length": 100}),
    ],
)
def test_example_validation_failure(
    client: Client, payload: dict[str, str], error_type: str, context: dict | None
) -> None:
    from club_console_backend.api import ValidationResponse

    response = client.post("/api/example", payload, content_type="application/json")
    assert response.status_code == 422
    data = response.json()
    ValidationResponse.model_validate(data)
    detail = data["detail"][0]
    assert detail["loc"] == ["body", "payload", "message"]
    assert detail["type"] == error_type
    assert isinstance(detail["msg"], str)
    assert detail.get("ctx") == context
    assert "input" not in detail
    assert "url" not in detail


def test_csrf_bootstrap_sets_cookie_without_authentication() -> None:
    client = Client(enforce_csrf_checks=True)
    response = client.get("/api/csrf")
    assert response.status_code == 200
    assert response.json()["token"]
    assert client.cookies["csrftoken"]
    assert "no-store" in response["Cache-Control"]
    assert "sessionid" not in client.cookies
    # Only the constrained browser flow is exposed; anonymous sessions are 401.
    assert client.get("/_allauth/browser/v1/auth/session").status_code == 401
    assert client.get("/_allauth/browser/v1/auth/signup").status_code == 404
    assert client.get("/accounts/login/").status_code == 404


@pytest.mark.parametrize(
    "mode", ["missing-cookie", "missing-token", "invalid", "hostile"]
)
def test_example_csrf_rejects(mode: str) -> None:
    client = Client(enforce_csrf_checks=True)
    token = client.get("/api/csrf").json()["token"]
    if mode == "missing-cookie":
        client.cookies.clear()
    headers = {"X-CSRFToken": token}
    if mode == "missing-token":
        headers.clear()
    elif mode == "invalid":
        headers["X-CSRFToken"] = "a" * 64
    elif mode == "hostile":
        headers["Origin"] = "https://hostile.example"
    response = client.post(
        "/api/example",
        {"message": "Hello"},
        content_type="application/json",
        headers=headers,
    )
    assert response.status_code == 403


def test_example_csrf_accepts_same_origin_cookie_and_token() -> None:
    client = Client(enforce_csrf_checks=True)
    token = client.get("/api/csrf").json()["token"]
    response = client.post(
        "/api/example",
        {"message": "Hello"},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
        HTTP_ORIGIN="http://testserver",
    )
    assert response.status_code == 200
    assert response.json() == {"message": "Hello", "healthy": True}


def test_custom_user_uses_postgresql() -> None:
    from django.db import connection

    assert connection.vendor == "postgresql"
    user = get_user_model().objects.create_user(
        username="scaffold-test", email="scaffold@example.org"
    )
    assert get_user_model().objects.get(pk=user.pk).username == "scaffold-test"
