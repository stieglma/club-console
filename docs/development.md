# Development guide

`backend/` and `frontend/` are independent projects. There is no root package or
cross-language workspace. Commands below start at the repository root unless
stated otherwise.

## Getting started

### Prerequisites

Install Git, Docker with Compose v2, and GitHub CLI. Use the Node version in
`frontend/.node-version`; Python and application tooling are pinned in the
component manifests and lockfiles. Install the local hook tools:

```sh
npm install --global pnpm@12.23.0 lefthook@2.2.4 markdownlint-cli2@0.24.0
curl -LsSf https://astral.sh/uv/0.13.10/install.sh -o /tmp/install-uv.sh
# Review downloaded installers before executing them.
sh /tmp/install-uv.sh
export PATH="$HOME/.local/bin:$PATH"
uv tool install zizmor==1.33.1
gh auth login
gh extension install github/gh-actions-lock --pin v0.5.1
```

Install Gitleaks from its upstream release, matching the version in
`.github/workflows/security.yml`. Syft is also needed to generate license evidence;
see [license checks](license-checking.md#generate-or-refresh-the-local-cache).

### Install dependencies and hooks

```sh
(cd backend && uv python install 3.14.10 && uv sync --frozen)
(cd frontend && pnpm install --frozen-lockfile)
export PATH="$PWD/frontend/node_modules/.bin:$PATH"
lefthook install
```

Set that PATH entry in each development terminal so backend commands and hooks
can find the locked Varlock CLI. Refresh the [license cache](license-checking.md#generate-or-refresh-the-local-cache)
before building. Install hooks in every clone.

### Disposable local preview

`APP_ENV=test` uses public disposable credentials. Use only synthetic data;
never point this profile at real data. The local PostgreSQL service needs port
5432 and does not provide persistent storage.

```sh
(cd backend && APP_ENV=test varlock run --inject vars -- docker compose up -d --wait)
```

In a backend terminal:

```sh
cd backend
APP_ENV=test varlock run -- uv run --locked python manage.py migrate
APP_ENV=test AUTH_TOTP_REQUIRED=false varlock run -- uv run --locked uvicorn club_console_backend.asgi:application --reload
```

In a frontend terminal:

```sh
cd frontend
pnpm dev
```

Open the URL printed by Vite. Its `/api/` and `/_allauth/` proxies target Django
on port 8000. `APP_URL` is the canonical frontend origin; assembled delivery
defaults to `http://127.0.0.1:8000`.

ASGI startup initializes the bootstrap account after migrations and logs the path
of an owner-only temporary-password file, never its contents. Read that file
privately, log in with username `admin`, and change the temporary password before
using business functionality. If required, enroll an authenticator next. Remove
the file after secure delivery. There are no default passwords or setup links.
Restarting never requires the file or rotates an existing password.

After stopping both servers, remove the disposable database:

```sh
(cd backend && APP_ENV=test varlock run --inject vars -- docker compose down --volumes)
```

## Assembled application (one process)

With the disposable database running and license evidence current:

```sh
(cd backend && uv run --locked poe assemble)
(cd backend && APP_ENV=test uv run --locked poe serve)
```

Open `http://127.0.0.1:8000`. Assembly builds the frontend into ignored
`backend/build/frontend`; Uvicorn serves it with the API. Stop the assembled
server before rebuilding, then restart it. Keep frontend output and backend
source on the same revision. API-only work does not require assembly.

For production-browser tests, see [E2E testing](testing.md). That runner provisions
its own database rather than using the Compose service.

## Backend environment

Define configuration in `backend/.env.schema`. Outside the disposable test
profile, supply required values through an approved secret source or process
environment. Do not commit credentials or put them in command arguments.

Run Python application commands through `varlock run -- ...`. Use
`varlock run --inject vars -- ...` for Compose only: Python requires Varlock's
`__VARLOCK_ENV` blob. Never print that blob or resolved configuration; Varlock
redaction does not protect application logs.

After changing the schema, regenerate and commit the typed loader:

```sh
(cd backend && uv run --locked poe env-codegen)
```

Backend tests use separate test settings and need PostgreSQL, but no real secrets.
The database role must be able to create and drop the test database.

### Authentication configuration and recovery

Outside disposable tests, supply a dedicated `AUTH_MFA_ENCRYPTION_KEY`: a Fernet
key (32 random bytes, URL-safe base64 encoded), independent of the Django signing
key. Back it up separately from the database. Losing it makes stored TOTP and
recovery-code material unreadable; operator recovery then requires fresh setup.
Changing it without re-encrypting existing data is not key rotation.

`AUTH_TOTP_REQUIRED` defaults to `true`. Explicit `false` is allowed only outside
`APP_ENV=production`: users can proceed without enrollment and enroll later under
account security. Enrolled accounts still require a TOTP
or recovery code at login, even in development. Existing registrations are never
removed by this setting. Production
requires TOTP, `DJANGO_DEBUG=false`, and an explicit HTTPS `APP_URL`; it uses secure
HttpOnly session cookies. Login sessions last eight hours, and sensitive changes
require password and second-factor authentication within five minutes.

The bootstrap password file defaults to a private per-instance directory under
the system temporary directory. `BOOTSTRAP_PASSWORD_FILE` optionally chooses
another location (replacing `BOOTSTRAP_LINK_FILE`); its parent must already exist,
be owned by the process user, and have mode `0700`. The file has mode `0600` and
must be outside the served frontend tree. Startup does not inspect it again after
account creation. If the temporary password is lost, use explicit operator
recovery with the stable account UUID shown in account administration:

```sh
(cd backend && varlock run -- uv run --locked python manage.py recover_account ACCOUNT_UUID)
```

Use `recover_account --bootstrap` instead when recovering the designated fallback
without knowing its UUID. Recovery invalidates all sessions and interrupted login
flows, replaces the password, requires a user password change, audits the operation,
and writes the replacement temporary password to a private file. It retains any
existing authenticator; add `--reset-authenticator` only when explicitly recovering
a lost authenticator as well (this also removes its recovery codes). Recovery does
not activate disabled accounts or override bootstrap-disable policy. Verify
identity, deliver passwords, and notify affected users securely outside the
application; there is no SMTP or public signup/forgot-password flow.

Accounts are provisioned manually under account administration, using usernames
of 1–150 ASCII letters, numbers, hyphens, underscores or periods. Login and database
uniqueness are case-insensitive. No email input is used. Creation and administrative
password replacement show a backend-generated temporary password once; closing
the dialog discards it. Lost passwords must be replaced, not retrieved. Password
replacement preserves the existing second factor; lost-authenticator reset is a
separate action. Users change temporary passwords through the ordinary allauth
password-change flow before admission to business functionality.

Before upgrading an existing deployment, back up the database and privately check
usernames for invalid characters or case collisions. The migration stops without
merging accounts or printing identifying values if correction is needed. Resolve
conflicts explicitly before retrying. Existing UUID-style usernames remain valid
and can be renamed administratively. The migration removes setup grants and
transitions administrative pending state to active without clearing the password
change requirement. Old setup links and sessions no longer work; accounts with
unusable passwords need a new temporary password through operator recovery or
account administration. Existing authenticator encryption is retained; the new
session format encrypts entire session payloads and expires legacy sessions.

Create and finish setting up a personal technical-admin account before setting
`DISABLE_DEFAULT_ADMIN_ACCOUNT=true` and restarting. The retained bootstrap account
is identified independently of its editable username. Re-enabling requires a
configuration change and restart and does not bypass password or TOTP checks.
The audit screen records administrative changes to accounts, groups, and access
configuration, not personal login, password-change, or setup history. Administrative
records have no automatic purge in this version; establish a retention policy
before using real personal data.

## Checks

With the disposable PostgreSQL service running:

```sh
(cd backend && uv run --locked poe check)
(cd frontend && pnpm build)
markdownlint-cli2
python3 -m unittest discover -s scripts/tests
python3 -m unittest discover -s .github/scripts/tests
```

For faster iteration, use `uv run --locked poe check-static` or `poe test` from
`backend/`, and `pnpm check` or `pnpm test` from `frontend/`. Available backend
tasks are listed by `uv run --locked poe --help`.

Formatting:

```sh
(cd backend && uv run --locked ruff format .)
(cd frontend && pnpm format)
```

### Hooks and CI

`lefthook.yml` defines local checks. Pre-commit checks staged changes; pre-push
runs independent build/integration gates and conditionally runs E2E. Push only the
checked-out branch and keep the checkout clean for E2E. Backend tests need the
Compose database; E2E additionally needs Docker and Chromium. See
[testing policy](testing.md) for selection and prerequisites.

CI selection lives in `.github/scripts/ci_changes.py`; the stable required check
combines selected job results. Workflow changes also require:

```sh
zizmor --offline --strict-collection .github/workflows
gh actions-lock --verify-local --fail-on-warning
```

Run `lefthook validate` after changing hook configuration. After changing action
references, regenerate and verify the action lock, then commit it with the workflow:

```sh
gh actions-lock
gh actions-lock --verify --fail-on-warning
```

## API contract

Both dependency environments must be installed. No running server, database or
real secrets are required. The exporter combines Ninja endpoints with the enabled
browser-only subset of allauth's maintained contract; disabled authentication
routes are not exported:

```sh
(cd frontend && pnpm api:generate)
```

The source of truth is the backend API definitions and pinned generation tooling.
`api/openapi.json` and `frontend/src/api/generated/` are ignored build artifacts;
never edit or commit them. The command above exports the backend schema first,
then generates the SDK, TypeScript types and Zod runtime validators, removing
obsolete output. Run it after a clean checkout (with both dependency environments
installed) and again after changing backend API definitions or generator settings.

`pnpm dev`, `pnpm check`, `pnpm test`, `pnpm typecheck`, `pnpm lint`,
`pnpm deadcode`, `pnpm build:production` and `pnpm build` generate fresh artifacts
before consuming them. Use `pnpm check` to catch frontend incompatibilities after
API changes, or `pnpm build` for checks and a production build. Combined pipelines
generate once; the internal `check:generated` and `build:generated` scripts require
fresh generation earlier in the same pipeline and are not clean-checkout entry
points. Refresh generation and restart the dev server after backend API changes.
Generation itself needs no server, database or real secrets; other commands retain
their usual prerequisites.

To export only the backend schema (without refreshing the frontend client):

```sh
(cd backend && uv run --locked python scripts/export_openapi.py)
```

Use the generated SDK and response validators through the shared frontend API
boundary. Browser requests stay same-origin; unsafe requests require CSRF
protection. Treat transport, HTTP and response-contract failures separately;
never display raw server errors.

## Dependency updates

Keep direct dependencies pinned and lockfiles consistent. Both package managers
apply a 14-day release-age floor; do not bypass it. Review lifecycle scripts
before approving them in `frontend/pnpm-workspace.yaml`.

```sh
(cd backend && uv lock --upgrade && uv lock --check)
(cd frontend && pnpm update)
```

Django stays on the 5.2 LTS series. The backend uses `django-types`, not
`django-stubs`. Keep Vite/Vitest overrides aligned with Vite+.

After dependency or tooling changes, refresh the
[license evidence](license-checking.md), review new terms and notices, and run
both component gates. Use `poe package-build`, not bare `uv build`, to generate
and verify backend notices. Publishing also requires the separate
[release gate](license-checking.md#release-gate-and-coverage-limits).
