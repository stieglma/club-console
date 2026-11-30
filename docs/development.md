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
curl -X POST http://127.0.0.1:8000/api/example \
  -H 'Content-Type: application/json' \
  -d '{"message":"Hello"}'
```

This returns `{"message":"Hello","healthy":true}`. Authentication flows and domain
features are not implemented, and the frontend does not yet call the example API.

In a frontend terminal:

```sh
cd frontend
pnpm dev
```

Open the URL printed by Vite (normally `http://localhost:5173`). To stop, interrupt
the two development servers, then remove the disposable database:

```sh
(cd backend && APP_ENV=test varlock run --inject vars -- docker compose down --volumes)
```

No persistent named database volume is configured. Do not rely on this Compose
setup for data storage.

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
