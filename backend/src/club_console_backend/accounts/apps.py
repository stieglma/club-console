from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "club_console_backend.accounts"

    def ready(self):
        from . import signals  # noqa: F401
