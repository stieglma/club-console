"""Export without an HTTP server, database access, or production credentials."""

import json
import os
from pathlib import Path

import django
from django.conf import settings

os.environ["DJANGO_SETTINGS_MODULE"] = "club_console_backend.test_settings"
settings.HEADLESS_SERVE_SPECIFICATION = True
django.setup()

from allauth.headless.spec.internal.schema import get_schema  # noqa: E402

from club_console_backend.accounts.middleware import ALLOWED  # noqa: E402
from club_console_backend.api import api  # noqa: E402

schema = api.get_openapi_schema()


# allauth maintains a separate contract. Include only enabled browser methods,
# preserving its upstream schemas rather than hand-copying authentication payloads.
def openapi31(value):
    """Convert upstream 3.0 nullable fields before merging into Ninja's 3.1 schema."""
    if isinstance(value, list):
        return [openapi31(item) for item in value]
    if not isinstance(value, dict):
        return value
    nullable = value.get("nullable", False)
    converted = {
        key: (
            f"example-{key.replace('_', '-')}"
            if key in {"access_token", "session_token"} and isinstance(item, str)
            else openapi31(item)
        )
        for key, item in value.items()
        if key != "nullable"
    }
    return {"anyOf": [converted, {"type": "null"}]} if nullable else converted


headless = openapi31(get_schema())
# Specialize the maintained union to the configured username-only browser
# surface. Do not advertise disabled email/phone/social login in the SDK.
components = headless["components"]["schemas"]
login_identity = components["Login"]["allOf"][1]
login_identity["anyOf"] = [
    choice
    for choice in login_identity["anyOf"]
    if choice.get("required") == ["username"]
]
components["User"]["properties"].pop("email", None)
components["AuthenticationMethod"]["oneOf"] = [
    choice
    for choice in components["AuthenticationMethod"]["oneOf"]
    if choice["properties"]["method"].get("enum") in (["password"], ["mfa"])
]
for choice in components["AuthenticationMethod"]["oneOf"]:
    choice["properties"].pop("email", None)
    if "username" in choice["properties"]:
        choice["title"] = "Authenticated by username login"
for path, definition in headless["paths"].items():
    route = path.split("/v1/", 1)[-1]
    if route not in ALLOWED:
        continue
    operations = {
        method: operation
        for method, operation in definition.items()
        if method.upper() in ALLOWED[route]
    }
    if operations:
        if route == "account/authenticators/totp":
            response = operations["get"]["responses"]["404"]
            if "$ref" in response:
                response = headless["components"]["responses"][
                    response["$ref"].split("/")[-1]
                ]
            info = response["content"]["application/json"]["schema"]
            headless["components"]["schemas"]["HeadlessTotpSetupInfo"] = info
            response["content"]["application/json"]["schema"] = {
                "$ref": "#/components/schemas/HeadlessTotpSetupInfo"
            }
        schema["paths"]["/_allauth/browser/v1/" + route] = operations
# Follow reference reachability so deferred flows do not enter the client contract.
pending = [schema["paths"]]
references = set()
while pending:
    value = pending.pop()
    if isinstance(value, dict):
        reference = value.get("$ref")
        if (
            reference
            and reference.startswith("#/components/")
            and reference not in references
        ):
            references.add(reference)
            _, _, category, name = reference.split("/")
            component = headless.get("components", {}).get(category, {}).get(name)
            if component is not None:
                existing = schema.setdefault("components", {}).setdefault(category, {})
                if name in existing and existing[name] != component:
                    raise RuntimeError(f"Contract component collision: {name}")
                existing[name] = component
                pending.append(component)
        pending.extend(value.values())
    elif isinstance(value, list):
        pending.extend(value)

output = Path(__file__).resolve().parents[2] / "api" / "openapi.json"
output.parent.mkdir(exist_ok=True)
output.write_text(
    json.dumps(schema, indent=2, sort_keys=True) + "\n",
    encoding="utf-8",
)
