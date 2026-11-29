"""Export without an HTTP server, database access, or production credentials."""

import json
import os
from pathlib import Path

import django

os.environ["DJANGO_SETTINGS_MODULE"] = "club_console_backend.test_settings"
django.setup()

from club_console_backend.api import api  # noqa: E402

output = Path(__file__).resolve().parents[2] / "api" / "openapi.json"
output.parent.mkdir(exist_ok=True)
output.write_text(
    json.dumps(api.get_openapi_schema(), indent=2, sort_keys=True) + "\n",
    encoding="utf-8",
)
