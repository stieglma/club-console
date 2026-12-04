"""Application settings consume Varlock's validated, typed configuration."""

from .accounts.configuration import validate_policy
from .base_settings import *  # noqa: F403
from .env import ENV

SECRET_KEY = ENV.DJANGO_SECRET_KEY
DEBUG = ENV.DJANGO_DEBUG
ALLOWED_HOSTS = [host.strip() for host in ENV.DJANGO_ALLOWED_HOSTS.split(",")]
TIME_ZONE = ENV.DJANGO_TIME_ZONE
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": ENV.POSTGRES_DB,
        "USER": ENV.POSTGRES_USER,
        "PASSWORD": ENV.POSTGRES_PASSWORD,
        "HOST": ENV.POSTGRES_HOST,
        "PORT": ENV.POSTGRES_PORT,
    }
}

FRONTEND_ENABLED = ENV.FRONTEND_ENABLED
AUTH_TOTP_REQUIRED = ENV.AUTH_TOTP_REQUIRED
DISABLE_DEFAULT_ADMIN_ACCOUNT = ENV.DISABLE_DEFAULT_ADMIN_ACCOUNT
APP_URL = ENV.APP_URL.rstrip("/")
BOOTSTRAP_PASSWORD_FILE = ENV.BOOTSTRAP_PASSWORD_FILE
AUTH_MFA_ENCRYPTION_KEY = ENV.AUTH_MFA_ENCRYPTION_KEY
PRODUCTION = ENV.APP_ENV == "production"
validate_policy(
    production=PRODUCTION,
    totp=AUTH_TOTP_REQUIRED,
    debug=DEBUG,
    app_url=APP_URL,
    key=AUTH_MFA_ENCRYPTION_KEY,
)
SESSION_COOKIE_SECURE = PRODUCTION
CSRF_COOKIE_SECURE = PRODUCTION
