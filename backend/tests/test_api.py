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


@pytest.mark.parametrize("payload", [{"message": ""}, {}, {"message": "x" * 101}])
def test_example_validation_failure(client: Client, payload: dict[str, str]) -> None:
    response = client.post("/api/example", payload, content_type="application/json")
    assert response.status_code == 422
    assert response.json()["detail"]


def test_custom_user_uses_postgresql() -> None:
    from django.db import connection

    assert connection.vendor == "postgresql"
    user = get_user_model().objects.create_user(username="scaffold-test")
    assert get_user_model().objects.get(pk=user.pk).username == "scaffold-test"
