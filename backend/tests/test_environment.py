"""Exercise settings in fresh interpreters so the lazy ENV cache is isolated."""

import json
import os
import subprocess
import sys


def run_python(
    code: str, overrides: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment.pop("__VARLOCK_ENV", None)
    environment.update(overrides or {})
    return subprocess.run(
        [sys.executable, "-c", code],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def test_generated_module_import_is_lazy() -> None:
    result = run_python("import club_console_backend.env")
    assert result.returncode == 0, result.stderr


def test_application_settings_require_varlock_blob() -> None:
    result = run_python("import club_console_backend.settings")
    assert result.returncode != 0
    assert "__VARLOCK_ENV is not set" in result.stderr


def test_application_settings_consume_typed_blob_not_raw_variables() -> None:
    values = {
        "APP_ENV": "test",
        "FRONTEND_ENABLED": False,
        "AUTH_TOTP_REQUIRED": True,
        "DISABLE_DEFAULT_ADMIN_ACCOUNT": False,
        "APP_URL": "http://127.0.0.1:8000",
        "BOOTSTRAP_PASSWORD_FILE": "",
        "AUTH_MFA_ENCRYPTION_KEY": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
        "DJANGO_SECRET_KEY": "public-test-key-" + "0" * 50,
        "DJANGO_DEBUG": True,
        "DJANGO_ALLOWED_HOSTS": "localhost, example.test ",
        "DJANGO_TIME_ZONE": "UTC",
        "POSTGRES_DB": "fixture_database",
        "POSTGRES_USER": "fixture_user",
        "POSTGRES_PASSWORD": "public-test-password",
        "POSTGRES_HOST": "127.0.0.1",
        "POSTGRES_PORT": 5544,
    }
    blob = json.dumps(
        {"config": {key: {"value": value} for key, value in values.items()}}
    )
    result = run_python(
        """
from club_console_backend import settings
from club_console_backend.env import ENV, SENSITIVE_KEYS
assert settings.DEBUG is True
assert settings.TIME_ZONE == "UTC"
assert settings.ALLOWED_HOSTS == ["localhost", "example.test"]
assert settings.DATABASES["default"]["PORT"] == 5544
assert isinstance(ENV.POSTGRES_PORT, int)
assert settings.DATABASES["default"]["NAME"] == "fixture_database"
assert settings.SECRET_KEY == "public-test-key-" + "0" * 50
assert SENSITIVE_KEYS == {
    "DJANGO_SECRET_KEY", "POSTGRES_PASSWORD", "AUTH_MFA_ENCRYPTION_KEY"
}
""",
        {"__VARLOCK_ENV": blob, "DJANGO_DEBUG": "false", "POSTGRES_PORT": "1"},
    )
    assert result.returncode == 0, result.stderr


def test_offline_test_settings_do_not_inherit_application_secrets() -> None:
    result = run_python(
        """
from club_console_backend import test_settings
assert test_settings.SECRET_KEY.startswith("test-only-not-for-production-")
assert test_settings.DATABASES["default"]["PASSWORD"] == "local-only-password"
assert test_settings.DATABASES["default"]["NAME"] == "club_console"
""",
        {
            "DJANGO_SECRET_KEY": "unrelated-host-key",
            "POSTGRES_PASSWORD": "unrelated-host-password",
            "POSTGRES_DB": "unrelated-host-database",
        },
    )
    assert result.returncode == 0, result.stderr
