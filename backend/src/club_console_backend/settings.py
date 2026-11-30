"""Application settings consume Varlock's validated, typed configuration."""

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
