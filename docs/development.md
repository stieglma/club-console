# Development guide

Club Console has independent projects in `backend/` (Django/Django Ninja) and
`frontend/` (React/TypeScript/Vite+). There is no root language package or shared
workspace. Docker Compose currently runs PostgreSQL only, not the application.

All commands below start at the **repository root** unless stated otherwise.

## Getting started

### Prerequisites

Install Git, Docker with Compose v2, and these pinned tools. Check the manifests
and workflows when updating versions; this table is not a substitute for them.

| Tool | Version | Source of truth |
| --- | --- | --- |
| Node.js | 26.13.1 | `frontend/.node-version`, `frontend/package.json` |
| pnpm | 12.23.0 | `frontend/package.json` |
| Python | 3.14.10 | `backend/.python-version` |
| uv | 0.13.10 | `backend/pyproject.toml` |
| Varlock CLI | 1.25.0 | Backend Poe tasks and CI |
| Lefthook | 2.2.4 | `lefthook.yml` minimum version |
| Gitleaks | 8.30.1 | `.github/workflows/security.yml` |
| Zizmor | 1.33.1 | `.github/workflows/security.yml` |
| gh-actions-lock | 0.5.1 | `.github/workflows/security.yml` |
| Syft | 1.57.1 | License CI; needed locally only for SBOM refresh/verification |
| markdownlint-cli2 | 0.24.0 | Global CLI; matches CI action v25.0.0 |

Install Node with your preferred version manager, GitHub CLI separately, and
Gitleaks from its upstream release for your platform. Install the remaining
standalone tools (review downloaded installers before executing them):

```sh
npm install --global pnpm@12.23.0 lefthook@2.2.4 markdownlint-cli2@0.24.0
curl -LsSf https://astral.sh/uv/0.13.10/install.sh -o /tmp/install-uv.sh
sh /tmp/install-uv.sh
export PATH="$HOME/.local/bin:$PATH"
uv tool install zizmor==1.33.1
curl -fsSL https://varlock.dev/install.sh -o /tmp/install-varlock.sh
sh /tmp/install-varlock.sh --version=1.25.0 --dir="$HOME/.local/bin"
gh auth login
gh extension install github/gh-actions-lock --pin v0.5.1
gitleaks version
```

The standalone CLIs above are machine-level tools, including Markdownlint.
Hooks assume `markdownlint-cli2` is already on PATH; there is no documentation
package or workspace. Poe, Ruff, ty, and other Python development tools come
from the backend lockfile. CI uses the Markdownlint action directly.

### Install dependencies and hooks

```sh
(cd backend && uv python install 3.14.10 && uv sync --frozen)
(cd frontend && pnpm install --frozen-lockfile)
lefthook install
lefthook validate
```

Run `lefthook install` for every new clone. CI runs checks directly, without
installing Lefthook.

### Start a disposable local preview

This route uses committed **public test fixtures**, not development secrets.
Use it only on your own machine with synthetic data. It is not a deployment
recipe. PostgreSQL binds to loopback port 5432; that port must be available.

Start the database:

```sh
(cd backend && APP_ENV=test varlock run --inject vars -- docker compose up -d --wait)
```

In a backend terminal, run migrations and the API with the same test profile:

```sh
cd backend
APP_ENV=test varlock run -- uv run python manage.py migrate
APP_ENV=test varlock run -- uv run uvicorn club_console_backend.asgi:application --reload
```

The API runs at `http://127.0.0.1:8000`. For example, in another terminal:

```sh
cookies=$(mktemp)
token=$(curl --fail -sS -c "$cookies" http://127.0.0.1:8000/api/csrf |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
curl --fail -b "$cookies" -X POST http://127.0.0.1:8000/api/example \
  -H 'Content-Type: application/json' -H "X-CSRFToken: $token" \
  -d '{"message":"Hello"}'
rm "$cookies"
unset token
```

This returns `{"message":"Hello","healthy":true}`. The anonymous POST enforces
Django CSRF checks; a request without the cookie and header receives HTTP 403.
Authentication flows and domain features are not implemented.

In a frontend terminal:

```sh
cd frontend
pnpm dev
```

Open the URL printed by Vite (normally `http://localhost:5173`). The echo form
calls relative `/api/...` URLs through Vite's proxy to `http://127.0.0.1:8000`.
Keep the browser on the Vite origin: cookies, the CSRF bootstrap and unsafe
requests share that origin. The proxy preserves the browser Host/Origin; no CORS
or trusted-origin bypass is needed. To use another local API port, change the
proxy target in `frontend/vite.config.ts`, not browser application URLs.

To stop, interrupt the two development servers, then remove the disposable database:

```sh
(cd backend && APP_ENV=test varlock run --inject vars -- docker compose down --volumes)
```

No persistent named database volume is configured. Do not rely on this Compose
setup for data storage.

## Assembled application (one process)

After installing both frozen environments and refreshing the license SBOM as
[described below](#dependency-updates), stop any running assembled server, then:

```sh
(cd backend && uv run --locked poe assemble)
(cd backend && APP_ENV=test uv run --locked poe serve)
```

Open `http://127.0.0.1:8000`. Assembly runs `pnpm build` **once**, including all
frontend checks, generated API freshness, notice generation and notice
verification. It copies that output to the Git-ignored `backend/build/frontend`,
staging a replacement so stale files disappear and a failed build leaves the
previous output intact. Backend wheels do **not** contain the frontend. There is
no archive, container or independent frontend release format.

`poe serve` enables `FRONTEND_ENABLED` through Varlock and starts only Uvicorn,
without building or requiring Node at runtime. It fails clearly if the assembled
index is absent. Outside the disposable preview, omit `APP_ENV=test` and supply
approved application secrets/configuration as described below. The command
binds loopback port 8000; external TLS/proxy/deployment infrastructure is not
implemented here. API-only development, tests and schema export leave
`FRONTEND_ENABLED=false` and do not require a frontend build.

[ServeStatic **4.4.1**](https://pypi.org/project/servestatic/4.4.1/) wraps Django
with its native `ServeStaticASGI` inside the existing Uvicorn process. Only
`/assets/` and `/third-party/` from the assembled directory are registered through
`add_files`; there is no WSGI bridge, Django static middleware, `collectstatic`,
second fingerprinting pass or production Node process. Vite owns asset hashes.

This owner-approved choice supersedes BlackNoise 1.2.0. At selection on
**2026-11-30**, PyPI's 4.4.1 artifacts (uploaded **2026-11-14**) satisfy the mandatory
14-day floor; 4.5.0 (**2026-11-23**) is too young and is not selected. The lock was
resolved with the existing age policy, without exceptions. ServeStatic requires
Python >=3.10, explicitly classifies 3.14, and depends only on the already-used
`asgiref` (no optional compression/minification extras). The native wrapper is
framework-independent; the packaged upstream test matrix lists Django only
through 5.1, so compatibility with our Python 3.14/Django 5.2/Uvicorn versions is
verified by the real ASGI tests, full backend gate and local Chromium smoke.

Upstream has recent [releases and fixes](https://github.com/Archmonger/ServeStatic/blob/4.4.1/CHANGELOG.md).
The published [security advisory](https://github.com/Archmonger/ServeStatic/security/advisories/GHSA-q353-2cxp-ppfh)
(CVE-2026-91117, NUL-path crash) affects <=4.3.3 and is fixed since 4.3.4; 4.4.1
contains the fix. On the selection date, OSV reported no vulnerabilities for
4.4.1. These checks are a point-in-time review, not a security guarantee; reassess
upstream advisories and compatibility on updates. Its original MIT license
(Copyright 2024 Mark Bakhit) is included in generated backend notices after the
shared SBOM refresh. Starlette/AnyIO remain tooling dependencies of Skylos/MCP,
not ServeStatic runtime dependencies; normal lock resolution retains them.

Django owns the guarded SPA index: browser GET/HEAD with `Accept: text/html` may
navigate to `/` or extensionless frontend paths (including nested refreshes).
The index uses `Cache-Control: no-cache`. Fingerprinted Vite `/assets/` files
receive ServeStatic's long-lived public immutable cache policy (ten years);
non-fingerprinted assets and notices receive only its short public cache (60
seconds). Missing files, traversal and backend namespaces never return the SPA.
The roots and children of `/api`, `/accounts`, `/_allauth`, `/admin`, `/static`,
`/assets` and `/third-party` are reserved. `/static` is reserved, not newly
configured Django admin/static hosting. `/index.html` is not a public asset URL.

Assembly and backend source must come from the **same checkout/revision**.
Never assemble over a running server: ServeStatic inventories files at startup,
but reads their contents later. Stop, assemble and restart for every revision.
Rollback means restoring the matching backend revision **and its assembled
output** (or reassembling that revision), then restarting, not deploying an old
frontend against a different API. No build occurs at application startup.

### Local production browser smoke

With the disposable PostgreSQL service running and license cache refreshed:

```sh
(cd frontend && pnpm exec playwright install chromium)
# On Linux hosts missing browser system libraries, provision them explicitly:
(cd frontend && pnpm exec playwright install-deps chromium)
(cd frontend && pnpm smoke)
```

Playwright **1.65.1** is pinned development tooling, eligible under the same
14-day floor. The smoke command is for POSIX local development: it assembles
once, runs migrations using explicit public disposable fixtures on loopback
PostgreSQL port 5432, starts real Uvicorn on an available loopback port, waits
up to 30 seconds for readiness and launches real Chromium. It checks page load,
nested-route refresh, real generated-SDK echo/CSRF success, notices and HTTP
routing/cache behavior. It never uses Vite as the production test server.
Missing tools, browser libraries, browser installation or PostgreSQL fail the
command rather than silently skipping. Its Uvicorn process group is terminated
on success, failure and interruption. Traces and failure screenshots are stored
under Git-ignored `frontend/test-results/issue-9-smoke/`; inspect traces with
`(cd frontend && pnpm exec playwright show-trace test-results/issue-9-smoke/trace.zip)`.
Do not use this runner with real data or publish diagnostics containing real data.

Unit tests do not need a browser. This smoke is intentionally **not a required CI
browser gate**. Broader E2E scope, CI cadence/cost, required versus optional checks,
browser provisioning and diagnostics are tracked in
[issue #12](https://github.com/stieglma/club-console/issues/12), not implemented policy.

## Backend environment

`backend/.env.schema` defines configuration, validation, defaults, and sensitive
fields. The default profile is `development`; `DJANGO_SECRET_KEY` (at least 50
characters) and `POSTGRES_PASSWORD` have no defaults or configured secret provider.
For development outside the disposable preview, supply real values through an
approved secret source or an already-injected process environment. Do not put
secrets in commands, committed files, or a copied placeholder `.env`.

With those values available, start Compose and Python commands from `backend/`:

```sh
varlock load --agent
varlock run --inject vars -- docker compose up -d --wait
varlock run -- uv run python manage.py migrate
varlock run -- uv run uvicorn club_console_backend.asgi:application --reload
```

Python commands need Varlock's default `__VARLOCK_ENV` blob. **Do not use
`--inject vars` for Python application commands**; that option is for Compose.
Never print the blob or resolved environment: it contains secrets, and in-process
Python logs are not automatically redacted. `@sensitive` marks values for
redaction; it does not supply or encrypt them.

The schema generates `backend/src/club_console_backend/env.py`. After schema
changes, regenerate and commit it unchanged:

```sh
(cd backend && uv run --locked poe env-codegen)
```

The generated file contains loader code and types, not secret values.
`APP_ENV=test` explicitly loads `.env.test`, whose key/password are public,
disposable fixtures. Never use it with real data. Offline schema export and direct
pytest use isolated `test_settings.py` and do not need development secrets or a
Varlock blob. Tests still need PostgreSQL and create/drop `test_club_console`;
the database role needs CREATEDB. Test settings use fast test-only password
hashing and a local email backend. The default application timezone is
`Europe/Berlin`.

## Checks

Full gates from the root, with PostgreSQL running:

```sh
(cd backend && uv run --locked poe check)
(cd frontend && pnpm build)
markdownlint-cli2
python3 -m unittest discover -s scripts/tests
```

The backend aggregate validates the public test profile through Varlock, then
runs formatting, lint, types, dead-code analysis, Django checks, migration
freshness, tests with coverage, and package build. Frontend build runs its checks,
API contract verification, then the production build.

For quicker iteration:

| Directory | Command | Purpose |
| --- | --- | --- |
| `backend/` | `uv run --locked poe check-static` | Environment validation, format, lint, types, dead code |
| `backend/` | `uv run --locked poe test` | PostgreSQL tests and coverage |
| `backend/` | `uv run --locked poe --help` | List all available tasks |
| `frontend/` | `pnpm check` | Format, lint, types, dead code, tests |
| `frontend/` | `pnpm test` | Unit tests and coverage |
| Root | `markdownlint-cli2` | Lint repository Markdown |

Backend fixes: `(cd backend && uv run --locked ruff format .)` and
`(cd backend && uv run --locked ruff check --fix .)`.
Frontend formatting: `(cd frontend && pnpm format)`.
Markdown linting does not automatically rewrite files; fix reported issues and
rerun. `.markdownlint-cli2.jsonc` defines rules, file discovery, and exclusions
for dependencies, caches, and build output.

### Git hooks and CI

Pre-commit runs a staged secret scan unconditionally, plus applicable project
static checks, Markdown linting, workflow audits/lock coverage, and hook-config
validation. The Markdown hook checks all repository Markdown when Markdown or
its configuration changes, rather than only individual staged files.
Hooks do not auto-stage or apply fixes.

Pre-push runs only the additional checks: backend Django/migration checks,
PostgreSQL tests and package build; API contract verification and the frontend
production build; and online workflow-lock provenance verification. It does not
repeat pre-commit's static checks, frontend tests, Markdown lint, or offline
workflow audits. PostgreSQL and authenticated `gh` access are required.
CI independently runs the full applicable gates.

Run the backend push-only checks with
`(cd backend && uv run --locked poe check-integration)` and frontend push-only
checks with `(cd frontend && pnpm api:check && pnpm build:production)`.

To run hooks manually:

```sh
lefthook run pre-commit --force
lefthook run pre-push --force
```

CI uses `scripts/ci_changes.py` to select affected application jobs. Backend
changes also verify the API contract; frontend/API changes run frontend gates.
Changes to CI or the selector select all jobs. Markdown has a separate job
included in `CI required`, selected when Markdown files or the lint configuration
change (including deleted/renamed files). When selected, it lints all repository
Markdown. Unrelated application-only changes skip it; documentation-only PRs
are checked without application builds. Secret scanning remains unfiltered in
`Workflow security required`.

## API contract

Both frozen dependency installs are required, but no running server, database,
or real secrets are needed:

```sh
(cd frontend && pnpm api:update)
(cd frontend && pnpm api:check)
```

Commit `api/openapi.json` and all of `frontend/src/api/generated/` together.
Never edit generated output by hand. Verification regenerates the full artifact
tree, detects added/removed/changed output, and leaves it available for inspection.
Schema-only export:

```sh
(cd backend && uv run --locked python scripts/export_openapi.py)
```

### API runtime boundary and serialization

`frontend/src/api/echo.ts` is the shared boundary: it calls the generated fetch
SDK and executes generated Zod validators for the local request, CSRF bootstrap,
success and expected HTTP 422 responses. Components do not own API interfaces or
validators. Credentials remain `same-origin`. Each submission/retry first calls
GET `/api/csrf`, which establishes Django's `csrftoken` cookie and returns a
masked `token` in a schema-owned, non-cacheable response. The POST then sends
that token in `X-CSRFToken`. Ninja exempts its outer dispatch from middleware
CSRF checks; the echo operation explicitly uses its supported `decorate_view`
with Django `csrf_protect`, before request validation. Tests enable real CSRF
checks for absent/invalid tokens, valid cookie/header and hostile Origin.
This prevents anonymous cross-site POSTs; it does **not** implement cookie
authentication, login, authorization or CORS.

The API retains POST `/api/example`, a 1–100-character `message`, and required,
non-null success fields `message` and `healthy`. Ninja's native HTTP 422 body is
`{"detail":[...]}`: each item has required `loc` (string/integer segments), `msg`
and `type`; `ctx` is an optional, non-null object for validation constraints.
Ninja removes Pydantic's raw `input` and documentation `url`. The schema describes
that response without replacing Ninja's runtime error handler. HTTP 403 CSRF
and unexpected statuses are not claimed to use a universal JSON error envelope.

The boundary distinguishes local/server input validation, transport rejection,
unexpected HTTP status and malformed expected responses. An invalid JSON/schema
body at HTTP 200 **or 422** is a response-contract error, not a network/input
error. Unexpected statuses take precedence over their body format. The UI shows
only fixed safe error messages, never raw bodies, validation input/context or
exception text; success displays the validated echo as React text.

Omission is not explicit null: generated optional properties may be absent;
nullable properties may carry JSON `null` only if the schema permits it. The
current request/success fields do not permit null, and omitted validation `ctx`
is not serialized as null by Ninja. Future PATCH operations must model
"unchanged" (omitted) separately from "clear" (explicit null) where allowed;
no PATCH endpoint or duplicate handwritten frontend contract is introduced.

Allauth remains a separate future contract: the pinned headless URLs use
`browser/v1/` and `app/v1/` beneath a future `/_allauth/` mount. The reserved
`/accounts` and `/_allauth` namespaces are **not enabled routes** today. Do not
merge an eventual allauth specification into the Ninja contract or assume the
anonymous bootstrap implements its session/authentication protocol.

## Dependency updates

Direct dependencies are pinned in each manifest; Django stays on the 5.2 LTS
series. Do not install both `django-types` and `django-stubs`: the pinned ty setup
uses `django-types`.

Both package managers apply a 14-day release-age floor; do not bypass it with
broad exceptions. pnpm's strict policy also checks frozen installs. uv's cutoff
applies to resolution, not a fresh age audit of an arbitrarily edited lockfile.
Review every lockfile change. Production dependencies and development tooling
also have an offline [license-policy gate](license-checking.md). Run it with
`(cd backend && uv run --locked poe licenses)`. The shared inventory is
`.cache/licenses/sbom.cdx.json` (CycloneDX 1.6), consumed by both policy and notices.
It is generated, Git-ignored build data, not a committed inventory. On a fresh
checkout, and after dependency, workflow, standalone-tool, or guarded documentation
changes, install both frozen environments and the pinned Syft CLI, then generate
or refresh the cache:

```sh
(cd backend && uv run --locked python ../scripts/check_licenses.py --refresh)
```

See the license guide for checksum-verified Syft installation or `--syft` for a
non-PATH executable. Refresh fetches public metadata but never grants approval.
Subsequent policy checks and notice builds use the cache offline. CI generates one
SBOM with the pinned Action, checks it, retains it as the `dependency-sbom` workflow
artifact, and shares it with both build jobs. Review the generated artifact and
commit only policy, dependency, and source changes. Component builds also generate
and verify original dependency license/notice bundles: the frontend serves
`third-party/` and backend
wheel/source archives include `_third_party_notices/`. Use
`(cd backend && uv run --locked poe package-build)`, not bare `uv build`, when
preparing packages so that notice generation and archive verification run.
Release compliance is a separate, currently blocked `--release` gate; see the
license guide before publishing artifacts.

For intentional updates:

```sh
(cd backend && uv lock --upgrade && uv lock --check)
(cd frontend && pnpm update)
```

Run both full gates afterward. Keep Vite/Vitest overrides aligned with Vite+.
After changing workflow action references, regenerate and verify their lock:

```sh
gh actions-lock
gh actions-lock --verify --fail-on-warning
```

Commit both workflow and lockfile changes. Local pre-commit verification is
offline coverage checking; pre-push and CI verify upstream provenance online.
