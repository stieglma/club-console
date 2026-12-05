"""Isolated public test fixtures; offline export/pytest never load real secrets."""

import os

from .base_settings import *  # noqa: F403

SECRET_KEY = "test-only-not-for-production-000000000000000000000000000000"
DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
TIME_ZONE = "Europe/Berlin"
# Only test database connection coordinates may be overridden. Never inherit a
# production signing key, database name, or database password from the host.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "club_console",
        "USER": "club_console",
        "PASSWORD": "local-only-password",
        "HOST": os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        "PORT": int(os.environ.get("POSTGRES_PORT", "5432")),
    }
}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

FRONTEND_ENABLED = False
AUTH_TOTP_REQUIRED = True
DISABLE_DEFAULT_ADMIN_ACCOUNT = False
APP_URL = "http://testserver"
BOOTSTRAP_PASSWORD_FILE = ""
AUTH_MFA_ENCRYPTION_KEY = "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="
PRODUCTION = False
