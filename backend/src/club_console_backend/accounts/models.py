from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """Custom user established before the first migration; no added domain fields."""
