"""Fail-closed runtime authentication policy validation."""

from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured


def validate_policy(
    *, production: bool, totp: bool, debug: bool, app_url: str, key: str
) -> None:
    try:
        Fernet(key.encode("ascii"))
    except (ValueError, UnicodeError) as error:
        raise ImproperlyConfigured(
            "AUTH_MFA_ENCRYPTION_KEY must be a Fernet key"
        ) from error
    url = urlsplit(app_url)
    if (
        url.scheme not in {"http", "https"}
        or not url.netloc
        or url.username
        or url.password
        or url.query
        or url.fragment
        or url.path not in {"", "/"}
    ):
        raise ImproperlyConfigured("APP_URL must be a canonical origin")
    if production and (not totp or debug or url.scheme != "https"):
        raise ImproperlyConfigured(
            "Production requires TOTP, HTTPS APP_URL, and DEBUG=false"
        )
