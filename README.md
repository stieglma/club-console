# Club Console scaffold

Independent Django and React projects; no root language package or shared workspace.
Only an application shell and a schema-backed example API are implemented. Allauth
infrastructure is installed, but authentication URLs/flows and domain features are
intentionally absent. This is not production/deployment configuration.

## License

This project is **source-available, not open source**, under the unmodified
[PolyForm Noncommercial License 1.0.0](LICENSE)
(`PolyForm-Noncommercial-1.0.0`). It permits non-commercial use, including
self-hosting, modification, and redistribution, subject to its terms. It does
not grant a general right to commercial use or commercial SaaS. For a separate
commercial license, contact the repository owner
[@stieglma](https://github.com/stieglma) before using the software commercially.

The license expressly permits use by certain organizations (including charitable
organizations, educational institutions, and government institutions), regardless
of their funding. It also does not categorically prohibit genuinely
non-commercial hosting. The license text controls these permissions; this summary
adds no restrictions.

The copyright holder may use their own work commercially and offer it under
separate commercial terms. Third-party dependencies retain their own licenses.
Before accepting outside contributions, establish contribution terms that secure
the rights needed to include those contributions in separate commercial licenses;
the public non-commercial license alone does not grant that relicensing right.

## Pinned baseline

| Tool | Version |
| --- | --- |
| Node.js (current stable LTS) | 26.13.1 |
| pnpm | 12.23.0 |
| Python | 3.14.10 |
| uv / uv_build | 0.13.10 / 0.13.8 |
| Varlock (standalone CLI) | 1.25.0 |
| Poe the Poet / Lefthook | 0.49.0 / 2.2.4 |
| Gitleaks (standalone CLI) | 8.30.1 |
| gh-actions-lock CLI / verify action | 0.5.1 / verify/v0.5.1 |
| Django (LTS series) | 5.2.19 (`>=5.2.19,<5.3`) |
| Django Ninja / allauth | 1.8.0 / 65.22.1 |
| Ruff / ty / Skylos | 0.17.5 / 0.0.104 / 5.6.0 |
| django-types | 0.24.0 |
| Vite+ / React | 1.6.0 / 19.3.1 |
| TypeScript / Fallow | 6.0.3 / 3.43.1 |
| @hey-api/openapi-ts | 0.99.0 |
| Tailwind / shadcn CLI / Base UI | 4.3.5 / 4.23.0 / 1.9.0 |
| PostgreSQL local/CI image | postgres:19.0 |

Package versions were re-resolved to the newest compatible stable releases
eligible under the 14-day cooldown (see Dependency updates below), rather than
exempting recent bootstrap pins. Standalone tool versions are pinned separately.
Django 5.2's official
Python classifiers end at 3.14: newer Python minors are not supported by this
LTS. Python has no LTS channel. TypeScript 6.0.3 is the newest compatible release:
openapi-ts 0.99.0 needs the compiler API removed in TypeScript 7. The pinned ty
requires **django-types**, not django-stubs; never install both stub packages.
Other direct dependencies are exact-pinned in each manifest, and transitive
versions are recorded in `backend/uv.lock` and `frontend/pnpm-lock.yaml`. Upgrade
Django within its LTS series and regenerate the lock deliberately.

## Setup (commands start at repository root)

Install Node **26.13.1** using your Node version manager (also recorded in
`frontend/.node-version`), Docker with Compose v2, the exact package managers,
and the standalone Varlock CLI (no backend Node project is needed):

```sh
npm install --global pnpm@12.23.0 lefthook@2.2.4
# Install GitHub CLI separately; authenticate with gh auth login for online locking.
gh extension install github/gh-actions-lock --pin v0.5.1
curl -LsSf https://astral.sh/uv/0.13.10/install.sh | sh
# Globally isolated CLI, not a backend/frontend dependency.
uv tool install zizmor==1.33.1
curl -fsSL https://varlock.dev/install.sh -o /tmp/install-varlock.sh
sh /tmp/install-varlock.sh --version=1.25.0 --dir="$HOME/.local/bin"
export PATH="$HOME/.local/bin:$PATH"
# Install standalone Gitleaks 8.30.1 from its upstream release for your platform.
# It is already installed globally on the baseline development machine.
# No backend/frontend dependency or repository installer is needed.
gitleaks version

cd backend
uv python install 3.14.10
uv sync --frozen
# Disposable test database; loopback port 5432 must be available.
APP_ENV=test varlock run --inject vars -- docker compose up -d --wait
cd ../frontend
pnpm install --frozen-lockfile
cd ..
lefthook install
```

`backend/.python-version`, uv's required-version setting, the frontend Node
engine, and `packageManager` pin match CI. `frontend/pnpm-workspace.yaml` contains
single-project pnpm policy only; it does not join backend/frontend packages.
Its strict release-age policy applies to direct and transitive dependencies,
with no exemptions; Fallow's optional agent-skill installation is denied.
Vite/Vitest overrides align plugin types and tests with Vite+'s bundled versions;
keep those overrides aligned when upgrading Vite+. Lefthook is installed
globally for local development, not as a project dependency. CI runs
the project checks directly and neither installs nor runs Lefthook.
SonarQube Cloud analysis is configured in CI using secretless GitHub OIDC authentication.

Optional development processes, in separate terminals, from the root. Backend
commands intentionally fail until real secret values are supplied (see below):

```sh
cd backend
varlock run -- uv run python manage.py migrate
varlock run -- uv run uvicorn club_console_backend.asgi:application --reload
```

```sh
cd frontend
pnpm dev
```

`POST /api/example` accepts `{ "message": "Hello" }` (1–100 characters) and
returns `{ "message": "Hello", "healthy": true }`; invalid input returns 422.
No frontend API integration is enabled. The only shadcn component is the Base UI
Button (`components.json`, initialized with `shadcn init --base base --preset nova`).

## Backend environment: Varlock

`backend/.env.schema` is the committed configuration contract: required values,
non-secret defaults, types, port bounds, and `@sensitive` secret annotations.
`DJANGO_SECRET_KEY` and `POSTGRES_PASSWORD` have **no defaults and no configured
secret source**. Provider choice, provider plugins, access credentials, and real
values are deliberately left out. Once a source is chosen, wire it into Varlock;
values already injected into the process are supported in the meantime. Do not
add plaintext secrets to committed files or copy a placeholder `.env` file.
Local override files and Varlock state are ignored; only the schema and explicit
public test fixtures are allowlisted. `@sensitive` marks values for redaction;
it does not supply or encrypt a secret by itself.

The schema's `@generatePythonEnv` generates
`backend/src/club_console_backend/env.py`. This self-contained module provides
typed `ENV` attributes, `load_env()`, and `SENSITIVE_KEYS`; no Python settings
library is required. Django's application settings use these attributes directly,
including coerced boolean and integer values. Defaults/validation stay in the
schema, not duplicated `os.environ` lookups in application settings.

From `backend/`, `varlock load --agent` validates without revealing secrets and
currently fails for the intentionally unset development secrets. Start Python
commands through **`varlock run -- ...`**, retaining its default injection of the
`__VARLOCK_ENV` blob. The generated lazy loader requires that blob and fails
clearly when it is missing. **Do not use `--inject vars` for Python application
commands**; it remains appropriate for Compose, which only needs raw variables.
Never log the blob or environment: it contains resolved secrets, and this Python
integration does not automatically redact in-process logs.

The generated module contains types/loader code, **not resolved values**, and is
committed so package builds and offline tests/export can import it without a
secret provider. Regenerate after schema edits with
`(cd backend && uv run --locked poe env-codegen)`; `varlock load`/`run` also
regenerate it automatically. Use the pinned CLI and commit updated generated
output unchanged. Ruff excludes this exact generated file; ty still checks it,
and Skylos natively recognizes its generated header. All handwritten Python
remains analyzed.

`APP_ENV` defaults to `development`; explicitly selecting `APP_ENV=test` loads
`backend/.env.test`. Its signing key and database password are **public,
disposable test fixtures, not real secrets**. The test gate uses this profile
through Varlock, as does the local test Compose command. CI's PostgreSQL service
uses the same public fixture credentials. Never use this profile for a real
application. `base_settings.py` holds shared Django infrastructure;
`settings.py` reads typed runtime config and `test_settings.py` supplies isolated
public fixtures without importing runtime `ENV`. Offline schema export and
direct pytest therefore need neither a config blob nor access to a secret
provider. Test settings ignore application signing keys/database credentials from
the host; only test database host/port can be overridden.

Django is timezone-aware; `DJANGO_TIME_ZONE` defaults to `Europe/Berlin`. Test
settings use PostgreSQL (never SQLite), a local email backend and fast test-only
password hashing. Tests create/drop `test_club_console`; the local/CI PostgreSQL
user has CREATEDB.

### GitHub Actions integration

The backend job uses commit-locked `dmno-dev/varlock-action` **1.0.5** to validate
and load the explicit public test profile from `backend/`. It exports variables
for later steps and masks sensitive values. This does **not** create repository
secrets or automatically read GitHub's Secrets store: real values would require
explicit `secrets` wiring or a Varlock provider, neither configured here. PR
checks, including fork PRs, require no real credentials and retain read-only
permissions.

The action has no CLI-version input and otherwise auto-installs an unpinned
version if missing, so CI first installs and verifies standalone **1.25.0**.
The action's env output does not provide the generated Python loader's config
blob; the Poe aggregate therefore still launches Python with `varlock run`.
No secret-bearing JSON outputs or cross-job secret forwarding are used. Offline
API-contract export continues to use isolated test settings, without this action.

## Mandatory gates

From the repository root, with PostgreSQL running:

```sh
(cd backend && uv sync --frozen && uv run --locked poe check)
(cd frontend && pnpm install --frozen-lockfile && pnpm build)
```

Backend tasks live in `[tool.poe.tasks]` in `backend/pyproject.toml`, using the
locked Poe the Poet dev dependency. uv itself has no package.json-style task
runner: `[project.scripts]` is for installed Python entry points, not task
sequences. There is no separate `check.sh`. List tasks with
`(cd backend && uv run --locked poe --help)`.

Use `uv run --locked poe check-static` for test-profile validation followed by
the fast static gates, or individual
Poe tasks: `format-check`, `lint`, `typecheck`, `deadcode`, `env-check`,
`env-codegen`, `django-check`, `migration-check`, `test`, and `package-build`. All task commands
run from `backend/`; the environment is configured in `[tool.poe.env]` rather
than a dotenv loader. `check-gates` is the internal gate sequence; use `check`
as the complete entry point, including Varlock validation.

The backend aggregate requires Varlock **1.25.0**, validates `.env.schema` using
`APP_ENV=test`, then runs these gates in order (stopping at the first failure)
under test settings with `UV_LOCKED=true`:

```text
uv run ruff format --check .
uv run ruff check .
uv run ty check
uv run skylos . --strict
uv run python manage.py check
uv run python manage.py makemigrations --check --dry-run
uv run pytest
uv build
```

`(cd backend && APP_ENV=test varlock load --agent)` validates the test profile
alone. Missing required values or invalid types/bounds fail before a child
command starts. The CI backend job installs the same pinned standalone CLI.

Skylos 5.6.0's verified `--strict` flag fails on any reported finding (an ordinary
scan alone does not). This policy runs **local static dead-code analysis only**;
no `setup`, cloud, upload, agent, dependency-network scan, or generated workflows.
Skylos natively recognizes Django decorators/settings and generated migrations;
only `accounts.models.User` has an explicit entry-point declaration because
`AUTH_USER_MODEL` loads it by string. Ruff only exempts generated migration help
strings from line-length lint; formatting and other lint still apply.

Frontend individual scripts (run after `cd frontend`): `pnpm format:check`,
`pnpm lint` (`vp lint --deny-warnings`), `pnpm typecheck`, `pnpm deadcode`
(`fallow dead-code --fail-on-issues`), `pnpm test` (`vp test run`), and
`pnpm api:check`. `pnpm check` runs the first five; `pnpm build` runs those,
contract verification, **then** the production build. `pnpm build:production` is
only the final primitive used by CI after prerequisite jobs succeed.

TypeScript is strict with `noUncheckedIndexedAccess`; generated code is also
type-checked. Formatting/lint/Fallow exclude generated API output and dependency/
build artifacts, not handwritten application code. Fallow discovers the Vite
runtime entry and has explicit test/config/script support entries. Its only
unused-dependency exceptions are `zustand` (required bootstrap dependency; no
artificial feature just to consume it) and `zod` (used in excluded generated
schemas). Dev/optional unused dependencies are errors too.

## Git hooks (Lefthook)

`lefthook.yml` uses the globally installed `lefthook` command (minimum 2.2.4;
the setup command installs exactly 2.2.4). There is no frontend or root package
dependency. Run `lefthook install` at the repository root to install/reinstall
hooks. Hooks are installed in this checkout, but each new clone needs this
command. Use `lefthook validate` to check hook configuration locally; Lefthook
is not part of CI or either project's aggregate checks.

- **Pre-commit:** always scan staged contents with standalone Gitleaks
  (`gitleaks git --pre-commit --staged --redact --ignore-gitleaks-allow`), with no
  language/path filter. This reads the index, not just working-tree files;
  missing Gitleaks or a finding fails the hook. For staged `.github/workflows/**`
  changes, run `zizmor --offline --strict-collection .github/workflows` and check
  action-lock coverage offline with `gh actions-lock --verify-local --fail-on-warning`.
  Zizmor 1.33.1 is installed globally via uv; findings or invalid workflow inputs
  fail the hook. Offline auditing keeps pre-commit fast and independent of tokens.
  For staged `backend/**` changes, run Ruff format/lint, ty,
  Skylos and Varlock's public test-profile validation. For staged `frontend/**`
  changes, run format/lint/strict types/Fallow and the fast unit test. Changes to
  `lefthook.yml` validate hook configuration. Project jobs run in parallel and
  check whole projects, not just individual changed files, for dependency/type
  correctness. Backend validation regenerates the schema-derived Python module
  before static analysis (in the same job, avoiding concurrent generator writes).
  There are no handwritten-code fixes or automatic staging.
- **Pre-push:** always run online action-lock provenance verification and both
  complete project aggregates, including PostgreSQL tests,
  Django/migration checks, package build, API contract freshness and the gated
  frontend production build. This is deliberately unfiltered: a backend schema
  change must still check the frontend contract. PostgreSQL must be running.
- **Timing policy:** any check normally taking **more than five seconds belongs
  on pre-push**, not pre-commit. All current pre-commit jobs were measured over
  three warm runs and stayed under five seconds; the combined parallel hook was
  also verified under five seconds. Database-dependent checks, regeneration and
  builds remain pre-push even while this small scaffold makes them fast. As
  tests/analysis grow, remeasure and move slow jobs; do not use timeouts that
  silently skip checks. CI runs the full gates for each affected component.

To run manually from the root:

```sh
lefthook run pre-commit --force
lefthook run pre-push --force
```

`--force` runs even with no staged/pushed files. Optional machine-local Lefthook
configuration is ignored by Git; the committed configuration has no bypasses.

## Secret detection and first publication

### Publication and test-data policy

**Only synthetic data belongs in this repository or its test fixtures.** Create
examples from scratch; do not use real member/customer records, database dumps,
support exports, or anonymized/pseudonymized production data. Never commit
private documents, internal URLs, private screenshots, private keys, or real
application passwords. This applies to source, fixtures, generated files, commit
messages, and material uploaded to issues, pull requests, or CI artifacts.

Secret scanners cannot reliably identify these materials or arbitrary passwords
and unfamiliar key formats. `.gitignore` adds targeted database/dump/key rules
and root-level `local-private/`, `support-exports/`, and `database-dumps/` holding
areas. Prefer storing sensitive material outside the checkout entirely. Ignore
rules are accident prevention, **not a security boundary**: they do not untrack
existing files or prevent force-adds, and no pattern list covers every secret.
Do not broadly ignore JSON, CSV, documents, or images as a substitute for review.
Review the actual staged diff and publication candidates manually before pushing;
a clean scanner result is not evidence that content is safe to publish.

Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

### Secret scanning

Gitleaks is a globally installed machine tool, not a backend/frontend dependency.
The pre-commit gate scans the index. `.github/workflows/security.yml` uses
commit-locked `gitleaks/gitleaks-action@v3.0.0` with scanner version **8.30.1**
and full-depth checkout. The shared security job also has `security-events: write`
for Zizmor's SARIF upload; other repository access remains read-only. It scans event commit ranges on
pushes/PRs and full fetched history on manual runs, without language/path filters.
The action handles installation; there is no repository installer. PR comments
and SARIF artifact uploads are disabled. This personally owned repository needs
no action license key; organization-owned repositories require `GITLEAKS_LICENSE`.
Only GitHub's automatic job token is used, not application credentials.
The required `Workflow security required` check includes Gitleaks; no standalone
`gitleaks` check is emitted.
Scanner output is redacted. Local hook/publication scans disable inline
`gitleaks:allow` bypasses; the action uses its upstream scanner defaults.

Before the first public push, and again after any publication changes, run:

```sh
sh scripts/scan-before-publication.sh
```

This scans the real staged index, a temporary snapshot of all tracked and
non-ignored untracked publication candidates, and all existing local refs/history
(`--all --full-history`). It does not change the real index or create a commit.
Ignored, untracked local files are not publication candidates; force-added files
are included. Fetch any other history intended for publication before running it.
The initial branch and remote had no published commits; the first scan covered
publication candidates, the index, and all existing local refs (including tool
checkpoint history), with no findings. A clean scan is not a permanent approval:
rerun immediately before publication.

No scanner exceptions are currently necessary, including for `backend/.env.test`.
Keep the default Gitleaks rules. If a public fixture later triggers a rule, allow
only the exact known public value in its exact file and rule; never exclude the
whole env file, directories, broad token patterns, or create a blanket baseline.
Real credentials accidentally added beside a fixture must remain detectable.

### GitHub repository settings (separate from CI)

Enable **Private vulnerability reporting** under **Settings → Security → Code
security** (or the repository's Security tab), and verify that the private
[Report a vulnerability](https://github.com/stieglma/club-console/security/advisories/new)
form is available to reporters. Adding `SECURITY.md` does not enable this setting;
its enabled status has not been verified here. Do not publish until a working
private reporting route is available.

In **Settings → Security → Advanced Security** (or **Code security**), explicitly
**enable Secret scanning and Push protection** when available. Verify both are
enabled; a workflow does not enable them. With repository admin access, the
corresponding REST update is:

```sh
gh api --method PATCH repos/stieglma/club-console --input - <<'JSON'
{"security_and_analysis":{"secret_scanning":{"status":"enabled"},"secret_scanning_push_protection":{"status":"enabled"}}}
JSON
gh api repos/stieglma/club-console --jq '.security_and_analysis'
```

The explicit enable request was attempted during setup, but GitHub returned
`422: Secret scanning is not available for this repository` for the current
private repository. **Neither protection is confirmed enabled.** Enable the
necessary GitHub Secret Protection entitlement, or revisit these settings when
the repository becomes public, and verify both statuses **before publishing**.
Do not change visibility merely to work around the entitlement restriction.

These layers catch different failures: local hooks can be skipped/not installed;
CI detects leaks only after they reach GitHub; push protection blocks supported
patterns before publication. None detects every secret. If a real credential is
found, revoke/rotate it and remove it from publication contents/history before
pushing; do not suppress the finding just to pass the gate.

## API contract

From the root (both frozen installs required; **no server, database, or production
secrets needed**):

```sh
(cd frontend && pnpm api:update)  # export schema, regenerate client/SDK/types/Zod
(cd frontend && pnpm api:check)   # regenerate and fail if any artifact differs
```

Schema-only export: `(cd backend && uv run --locked python scripts/export_openapi.py)`.
The stable operation ID is `example_echo`. `frontend/openapi-ts.config.ts` pins
the Fetch, SDK, TypeScript and Zod plugin configuration. The generator cleans its
output directory before generation. Verification snapshots complete artifact
file trees before and after regeneration, detecting changed, added, removed,
untracked, and ignored output files, without relying on tracked-only `git diff`.
It leaves regenerated output for inspection and never commits it. Commit
`api/openapi.json` and **all** of `frontend/src/api/generated/` after updates.
Allauth client integration and response-validation wiring are deferred.

## Dependency updates and workflow locking

`.github/dependabot.yml` checks daily at 06:00 Europe/Berlin, with a **14-day
cooldown** for ordinary version updates. Python (`uv`, `/backend`) and JavaScript
(`npm`/pnpm, `/frontend`) each have their own group. GitHub Actions and backend
Compose image updates are ungrouped; there are no multi-ecosystem groups. Django
minor/major updates are ignored to preserve the selected 5.2 LTS series.
Dependabot security updates are not delayed by its version-update cooldown.

The package-manager policies independently enforce the same age floor:

- `frontend/pnpm-workspace.yaml`: `minimumReleaseAge: 20160` (14 days in minutes),
  strict resolution, rejection of missing publish timestamps, and
  `trustLockfile: false` so frozen installs also verify locked dependencies.
  There are no release-age exclusions or silent fallbacks.
- `backend/pyproject.toml`: `exclude-newer = "14 days"` under `[tool.uv]`, using
  uv's rolling duration support. uv filters each distribution's upload time,
  including transitive dependencies. Frozen installs reproduce `uv.lock`; the
  cutoff governs lock resolution, not a fresh age audit of an arbitrary edited
  lockfile. Review lock changes and use `uv lock --check` to check consistency.

After an intentional update, regenerate and review lockfiles with
`(cd backend && uv lock --upgrade)` and `(cd frontend && pnpm update)`, then run
both project aggregates. If pnpm rejects a pre-policy lockfile, inspect it first,
then use `pnpm clean --lockfile && pnpm install` in `frontend/` to re-resolve
under the policy; never add broad exceptions or disable strict mode.

`gh-actions-lock` pins direct/transitive actions to verified commits and repository
identities in `.github/workflows/actions.lock`. Exact release tags in `ci.yml`
let Dependabot discover updates; the lockfile records their immutable commit
SHAs. PostgreSQL is separately digest-pinned because container images are not
covered by this lockfile. No action dependencies are excluded from locking.

After changing workflow `uses:` references (including a Dependabot update), run
these commands at the root and include the workflow **and** lockfile changes:

```sh
gh actions-lock
gh actions-lock --verify --fail-on-warning
```

`gh actions-lock --verify-local --fail-on-warning` is the fast, offline pre-commit
coverage check; it does not prove upstream provenance. Pre-push runs online
`--verify --fail-on-warning` too (requires authenticated `gh`). The shared
security job conditionally runs the online verification action for workflow/local
action/lockfile changes; it fails on mismatches or warnings and never fixes/commits files.
A bot PR that doesn't update `actions.lock` must have its lock regenerated and
reviewed before merge. Consider enabling GitHub's repository setting to require
workflow dependency lockfiles; no remote repository settings are changed here.

## CI

`.github/workflows/ci.yml` runs for PRs targeting `main`, including synchronized
updates, and pushes to `main`, with read-only repository permissions by default,
commit-locked actions, exact tools, lockfile-keyed caches and frozen installs.
Job-level filtering uses `scripts/ci_changes.py` and full Git history: PRs use
the merge-base diff to the PR head, and pushes use the complete before/after
range. Deleted files and both sides of renames are included. Detection errors
fail CI rather than silently skipping checks. Initial pushes and manual workflow
runs select every applicable job. The selector's tests run in the CI `changes` job.
Workflows themselves are not path-filtered, so stable required checks always run.

| Changes | Jobs selected |
| --- | --- |
| `backend/**` | Backend checks/build, API contract check, backend Sonar |
| `frontend/**` or `api/**` | Frontend checks/build, API contract check, frontend Sonar |
| `.github/workflows/ci.yml`, local actions, or selector/tests | All CI jobs |
| Workflows, Actions lockfile, local actions, Zizmor configuration | Actions lock verification and Zizmor |
| Documentation-only | Selector tests and required summaries; secret detection still runs |

Backend changes run the API contract check even if `api/openapi.json` was not
updated, catching stale contracts/generated clients. Backend-only changes do not
build the frontend: the contract check proves the committed API/client remain
current. A single `frontend-checks-and-build` job verifies the API contract first,
then conditionally runs frontend format/lint/types/Fallow/tests, the production
build, and Sonar. On backend-only changes it runs only the contract verification
and its prerequisite setup. Backend checks run every backend gate with PostgreSQL.
Secret detection remains unfiltered.

Sonar analysis runs directly after the checks in each component's existing job:
- `backend-checks-and-build` scans `stieglma_club-console_backend` using local XML coverage.
- `frontend-checks-and-build` scans `stieglma_club-console_frontend` using local LCOV coverage.

There are no separate Sonar jobs or coverage artifact uploads/downloads. Each
component job checks out full Git history, uses its component as the scanner base
directory, and reads its own `sonar-project.properties`. Tests are in
`backend/tests` and `frontend/tests`; generated API client/Varlock code is
excluded. Backend `poe test` produces `backend/coverage.xml` with branch coverage;
frontend `pnpm test` produces `frontend/coverage/lcov.info`, including untested
sources. Paths are component-relative, with no report rewriting or cross-run
artifact reuse. If a component is unchanged, its entire Sonar analysis is skipped;
the separate Sonar project retains its last analysis, not a partial replacement.
Coverage/scanner files are ignored and remain local to the job. Frontend checks,
contract verification, the production build, and the quality gate share one job;
a failure in any of them fails that job.

Only the two component checks jobs receive `id-token: write` (a job-scoped
permission). Authentication runs immediately before each scan. Both projects must
be bound to this repository using Sonar's monorepo setup, organization-level Secretless analysis
must be enabled, and Automatic Analysis must be disabled. No stored `SONAR_TOKEN`
is needed: each auth action obtains a short-lived token scoped to its explicit
project key and passes it only to its scanner. Each scan waits for its quality
gate and fails the job if the gate fails.

Fork and Dependabot PRs skip only the Sonar authentication/scan steps because
OIDC permission is unavailable; their applicable normal checks and coverage
generation still run. Never switch
to `pull_request_target` to bypass that restriction. Account for these skipped
analyses in your contribution/merge policy. The always-running `CI required`
summary fails on failed/cancelled dependencies, including change detection, and
accepts intentional skips. Require it in GitHub instead of the old combined
`SonarQube` check or individual conditional checks.

`.github/workflows/security.yml` runs on every PR/push and manual dispatch, with
one stable `Workflow security required` job. Gitleaks always runs. The same
change selector conditionally enables Actions lock verification and Zizmor for
relevant workflow/configuration changes (all enabled on manual dispatch).
Zizmor push uploads remain restricted to `main`. Detection errors fail the job.
Independent audits continue after earlier failures without masking those failures;
there is no separate change-detector or security-summary job.

Zizmor uses the official `zizmorcore/zizmor-action` with pinned Zizmor 1.33.1 and
strict input collection. It runs online audits and uploads SARIF to GitHub code
scanning (`advanced-security: true`). Only the shared security job receives
`security-events: write`; component jobs separately receive the OIDC permission
described above, and other jobs remain read-only. Ordinary `pull_request`
code-scanning uploads are supported for fork PRs; never switch this workflow to
`pull_request_target` or expose a personal token to contributor code. Push scans
keep the default-branch alert baseline current. Local hooks retain blocking
offline audits.

### Required merge protection (GitHub settings)

A successful security job means its applicable tools succeeded, **not that Zizmor
reported no findings**. Configure both status checks and code-scanning protection:

1. Under Settings → Rules → Rulesets, create an **active branch ruleset** targeting
   the default branch, separate from `enforce-prs`, with **no bypass actors**.
   This lets the solo maintainer bypass review approval in `enforce-prs` without
   also bypassing CI or security gates.
2. Require these status checks after their first runs: `CI required`,
   and `Workflow security required`. Remove the standalone `gitleaks` and old
   `SonarQube` requirements. Select GitHub Actions as the source and require branches
   to be up to date before merging.
3. Enable **Require code scanning results** and select **zizmor** after its first
   SARIF upload. Set the security-alert threshold to **Low or higher** and the
   other-alert threshold to **All alerts** for the strictest available policy.
   This blocks qualifying new findings as well as missing/incomplete required
   analysis; review any pre-existing default-branch alerts separately. If this
   policy requires a fresh Zizmor upload on every PR, retain unfiltered Zizmor
   execution instead of the conditional audit; a successful summary cannot replace
   a required code-scanning analysis.
4. Keep the ruleset active, not in evaluation mode. If a new tool cannot yet be
   selected, let this PR's scan finish and refresh the settings; do not assume
   requiring the job alone enforces findings. Remote rulesets are not configured
   by committing these files.

Stop the disposable local database from the root with
`(cd backend && APP_ENV=test varlock run --inject vars -- docker compose down --volumes)`;
no persistent named volume is configured.
