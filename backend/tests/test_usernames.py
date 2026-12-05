"""Identity restrictions are enforced even when clients bypass validation."""

import pytest
from django.db import IntegrityError, transaction

from club_console_backend.accounts.models import User

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("username", ["a", "A.z_-019", ".", "-", "_", "a" * 150])
def test_exact_allowed_character_set_and_django_length(username):
    user = User(username=username)
    user.set_unusable_password()
    user.full_clean()
    user.save()


@pytest.mark.parametrize(
    "username",
    [
        "",
        "user@example.org",
        "invalid space",
        "ümlaut",
        "foo+bar",
        "bad\n",
        "bad\t",
        "漢字",
    ],
)
def test_database_rejects_invalid_username_without_model_validation(username):
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(username=username)


def test_database_rejects_case_collision_without_model_validation():
    User.objects.create(username="Some.User")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(username="some.USER")
