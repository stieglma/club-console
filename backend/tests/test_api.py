import pytest
from django.contrib.auth import get_user_model
from django.test import Client

pytestmark = pytest.mark.django_db


def test_removed_example_endpoint_is_not_available(client: Client) -> None:
    assert client.get("/api/example").status_code == 404
    assert (
        client.post(
            "/api/example", {"message": "Hello"}, content_type="application/json"
        ).status_code
        == 404
    )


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


def test_custom_user_uses_postgresql() -> None:
    from django.db import connection

    assert connection.vendor == "postgresql"
    user = get_user_model().objects.create_user(
        username="scaffold-test", email="scaffold@example.org"
    )
    assert get_user_model().objects.get(pk=user.pk).username == "scaffold-test"
