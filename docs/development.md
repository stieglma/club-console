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

The API runs at `http://127.0.0.1:8000`. In a frontend terminal:

```sh
cd frontend
pnpm dev
```

Open the URL printed by Vite (normally `http://localhost:5173`). Vite proxies
`/api/` requests to Django on port 8000, keeping browser requests same-origin.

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

Open `http://127.0.0.1:8000`. Assembly builds the frontend once, including checks
and third-party notices, into Git-ignored `backend/build/frontend`. Serving starts
Uvicorn without a frontend build or Node runtime requirement. For non-test use,
omit `APP_ENV=test` and supply configuration as described below.

ServeStatic serves assets and notices inside the ASGI process; Django serves the
SPA at `/` and frontend routes. API errors and missing files do not fall back to
the SPA. Fingerprinted assets use immutable caching; the index must revalidate.

Stop the server before assembling, then restart it. Keep backend source and
frontend output on the same revision; restore both together when rolling back.
API-only development and schema generation do not require assembly.

### Isolated production browser journeys

The Playwright suite builds and assembles the real app, provisions its own
PostgreSQL container on a dynamically assigned port, migrates it, and serves
Django/Uvicorn. No Compose database is needed; an existing preview database on
5432 is left untouched. With Docker running and the license cache refreshed:

```sh
(cd frontend && pnpm exec playwright install chromium)
# On Linux hosts missing browser system libraries, provision them explicitly:
(cd frontend && pnpm exec playwright install-deps chromium)
(cd frontend && pnpm e2e)
```

`pnpm smoke` remains an alias. See [the E2E strategy](testing.md) for the initial
journeys, diagnostics, pre-push policy, and PR CI selection.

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
python3 -m unittest discover -s .github/scripts/tests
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

Pre-push preserves backend Django/migration checks, PostgreSQL tests and package
build, API contract verification and the frontend production build, and online
workflow-lock provenance verification. It then runs isolated production E2E once
for non-documentation outgoing changes. These gates are serial: API regeneration,
notice generation, frontend build and E2E assembly cannot race in the hook.
E2E assembly currently includes the full frontend build/check sequence.
PostgreSQL for backend integration, authenticated `gh`, Docker and Chromium are
required. Missing tools fail rather than skip. CI independently runs its selected
gates; see [testing policy](testing.md).

Run the backend push-only checks with
`(cd backend && uv run --locked poe check-integration)` and frontend push-only
checks with `(cd frontend && pnpm api:check && pnpm build:production)`.

To run hooks manually:

```sh
lefthook run pre-commit --force
# Pre-push needs Git's real full ref-update stream; invoke it through git push.
# Use the component commands above for manual integration/build checks.
```

CI uses `.github/scripts/ci_changes.py` to select affected application jobs. Backend
changes also verify the API contract; frontend/API changes run frontend gates.
Changes to the main CI workflow or selector select all jobs. Markdown has a separate job
included in `CI required`, selected when Markdown files or the lint configuration
change (including deleted/renamed files). When selected, it lints all repository
Markdown. Unrelated application-only changes skip it; documentation-only PRs
are checked without application builds. E2E is automatically selected only for
[the listed test-infrastructure paths](testing.md#automatic-ci-selection), not
ordinary application-only PRs. Secret scanning remains unfiltered in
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

Use the generated SDK and response validators through a shared frontend API
boundary, not handwritten component contracts. Browser requests stay same-origin;
unsafe requests require a CSRF cookie and token header. Validation errors retain
Ninja's HTTP 422 format. Treat transport, HTTP and response-contract failures
separately, and never display raw server errors. Optional and nullable fields
are defined by the schema: omission and explicit `null` are not interchangeable.

## Dependency updates

Direct dependencies are pinned in each manifest; Django stays on the 5.2 LTS
series. Do not install both `django-types` and `django-stubs`: the pinned ty setup
uses `django-types`.

Both package managers apply a 14-day release-age floor; do not bypass it with
broad exceptions. pnpm's strict policy also checks frozen installs. uv's cutoff
applies to resolution, not a fresh age audit of an arbitrarily edited lockfile.
Review every lockfile change. Lifecycle scripts are denied unless reviewed;
`frontend/pnpm-workspace.yaml` explicitly denies Testcontainers' optional
`cpu-features`/`ssh2` native optimizations (the suite uses Docker locally, not SSH)
and `protobufjs`'s advisory version-scheme postinstall. New unreviewed scripts still
fail a fresh CI install rather than being silently accepted. Production dependencies
and development tooling also have an offline
[license-policy gate](license-checking.md). Run it with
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
