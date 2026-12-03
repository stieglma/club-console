# Production browser testing

## Strategy and current boundaries

Use Playwright Test, Chromium only, without Gherkin/Cucumber. Every test has a
purposeful title and explicit readable `test.step('Given …')`, `When …` and
`Then …` phases, visible in the HTML report and failure trace. Future feature
work should add journeys and fixtures under `frontend/e2e/`, not another runner.

The initial suite covers only implemented behavior:

- A visitor submits an echo through the real UI, generated API client and CSRF
  bootstrap/cookie/header flow.
- Empty and overlong messages produce accessible validation feedback; correcting
  either message recovers successfully against the real API.
- A nested SPA route survives refresh through Django.
- Original third-party notices and fingerprinted assets are delivered; the index
  revalidates and fingerprinted assets have immutable caching.
- Missing API/auth routes and static files return 404, never the SPA index.

There are no mocked APIs, Vite server, fake club features, authentication scope or
health-endpoint substitute. Echo is stateless: database migrations verify real
PostgreSQL connectivity, but the journey makes no persistence claim. Each test
gets a new Playwright context and cookie jar. Add domain seeding/reset fixtures
and real persistence assertions when a persistent feature exists; replace the
echo journey when a useful real feature supersedes it. Backend tests remain
pytest-django/PostgreSQL; Python Testcontainers is deferred to issue #11.

## Local runner and isolation

Install the pinned environments and refresh the license SBOM following
[development setup](development.md#dependency-updates), then:

```sh
(cd frontend && pnpm exec playwright install chromium)
# Linux browser libraries, if not already provisioned:
(cd frontend && pnpm exec playwright install-deps chromium)
(cd frontend && pnpm e2e)
```

A Docker-compatible runtime must be available to Node Testcontainers, including
its Ryuk cleanup container. Do not disable Ryuk or approve optional native npm
build scripts merely to run E2E: the standard local Docker TCP/Unix-socket path
works without them. Remote/rootless runtimes need their normal Testcontainers
host/socket configuration and must support published ports and cleanup.
Missing Docker, browser binaries, libraries or other prerequisites fail clearly.
`pnpm smoke` is a compatibility alias; invoke the runner, not bare Playwright.

The same runner is used locally and in CI. It provisions the digest-pinned
PostgreSQL 19 image using Testcontainers 12.2.1, a fresh database and public
synthetic credentials, with a dynamically assigned host port. No E2E Compose
service exists. It never uses the preview database on 5432, nor any inherited
real database credentials. It discards inherited `__VARLOCK_ENV` before running
Varlock, assembles the entire production frontend into `backend/build/frontend`,
migrates PostgreSQL, starts real Uvicorn on an available loopback port and runs
the suite. Python application commands use `varlock run --`, not `--inject vars`.

The runner removes its server process group and database/volumes in `finally`,
including build, migration and browser failures. Signals request graceful cleanup;
a separate watchdog bounds stalled setup and Ryuk reclaims partial containers on
process death. Do not run assembly/build/API generation concurrently in the same
checkout or serve a previous assembly while rebuilding it. Hook gates are serial;
CI jobs have separate checkouts and do not share mutable build/DB output.

Limits: one worker, zero automatic retries, 30 seconds per test, three minutes
for the browser suite, 60 seconds for database readiness and 30 seconds for app
readiness. The runner watchdog is ten minutes plus at most 20 seconds to stop its
worker; the CI browser job is bounded to 15 minutes including installs. The first
image/browser downloads may dominate runtime. On the implementation host with
cached Docker/browser images, all six journeys took 2.1 seconds and the full
isolated build/migrate/test/teardown run took 14.8 seconds. These are observations,
not a performance promise.

## Execution matrix

| Entry point | E2E policy | Revision |
| --- | --- | --- |
| `pnpm e2e` / `pnpm smoke` | Explicit, always builds a complete app | Current working files |
| Installed Git pre-push hook | Non-doc outgoing changes; once across all refs | Clean current HEAD only |
| Automatic PR CI | Same-repository test-infrastructure changes only; forks skip | Normal PR merge revision |
| Push to main CI | Same infrastructure selection (all if range unknown) | Pushed revision |
| Manual PR workflow | Explicit same-repository PR number; forks rejected | Resolved immutable PR head SHA |

### Automatic CI selection

`scripts/ci_changes.py` selects E2E for any changed/deleted path matching:

- `frontend/e2e/**` (including future fixtures).
- `frontend/scripts/e2e*` (runner, lifecycle helper and its tests).
- `frontend/playwright.config.ts`.
- `frontend/package.json`, `frontend/pnpm-lock.yaml`,
  `frontend/pnpm-workspace.yaml`, `backend/pyproject.toml`, `backend/uv.lock`.
- `.github/workflows/ci.yml`, `.github/workflows/e2e-manual.yml`, or
  `.github/actions/**`.
- `scripts/ci_changes.py`, `scripts/ci_required.py`, `scripts/pre_push.py`,
  `lefthook.yml`, `.lefthook/pre-push/**`, and their source-named `scripts/tests/test_ci_changes.py`,
  `test_ci_required.py`, `test_pre_push.py`, plus `test_e2e_manual.py` resolver
  tests.

Ordinary UI/API/domain changes, API contract changes, and unit tests alone do not
select automatic E2E. Dependency declarations/locks are included because they
control the runner, browser and production assembly environment. Full PR diffs
and pushed ranges include removed paths and both sides of renames. Unknown ranges
select all gates conservatively. A selected E2E run builds both halves even for
backend-only or test-only changes. No build-artifact plumbing or shared DB exists.

The E2E job is a dependency of stable **CI required**. Its failure or
cancellation fails the aggregate. An intentional unselected or fork-PR skip
passes; a selected but unexpectedly skipped same-repository E2E job fails.
Automatic PR E2E requires the head repository's full name to equal the target
repository exactly. Main pushes retain path-selected E2E. Other existing gates
remain unchanged.

### Manual PR dispatch and security

After the workflows reach the default branch, open **Actions → Manual PR
production E2E → Run workflow**, select the default branch and enter the PR
number. CLI equivalent (substitute a real number):

```sh
gh workflow run e2e-manual.yml --ref main -f pr=12
```

The trusted default-branch resolver validates the number and reads the PR API
without checking out or executing PR code. It requires the API head repository's
full name to equal the target repository exactly: forks, missing heads and
lookalike names are rejected before checkout or execution. It snapshots the
current immutable head SHA; the browser job checks out that SHA from the target
repository and verifies `git rev-parse HEAD`. A later PR update does not change
what this run tests. The resolution summary and E2E job summary record PR number
and SHA; inspect that SHA rather than assuming the workflow run's default-branch
SHA is the tested commit. Missing or invalid SHAs fail explicitly.

The solo developer trusts principals who can push branches to this repository.
This same-repository boundary applies to both automatic and manual browser jobs;
fork E2E is not supported. Trusted same-repository code uses normal dependency
caching and the existing pinned `pnpm/setup` action, which provisions both Node.js
and pnpm and installs frozen frontend dependencies. The strict explicit deny-script
policy and 14-day release-age floor remain in force.

The execution job has read-only contents permission, no secrets, no OIDC and no
persisted checkout credentials. Only the separate resolver has read-only PR API
access. Execution uses a hosted runner, never `pull_request_target` or a privileged
follow-up workflow. Inputs and API metadata are not interpolated into shell
source. The workflow and installation steps come from the trusted dispatch
revision, while app/test source and frozen dependencies come from the resolved
head. Actions are covered by the committed provenance lock.

Automatic/manual jobs deliberately duplicate only provisioning/execution/artifact
YAML: local reusable workflow calls cause incompatible findings in the pinned
Zizmor/actionlint/Syft toolchain. A regression test keeps both recipes aligned;
all application lifecycle and test logic stays in the same `pnpm e2e` runner and
suite. No analyzer exclusions or license-scanner exceptions are required.

Manual dispatch produces an Actions run/summary, not a required check claiming to
run on the PR merge commit. It does not replace or post a misleading automatic
**CI required** status. Compare the recorded head SHA before using it as review
evidence. The solo developer intentionally uses installed hooks; bot and web
edits do not run hooks and can use this dispatch. Do not expand to every-PR or
nightly E2E solely because hooks can technically be bypassed. Revisit this policy
when the contributor model changes.

## Strict pre-push policy

Run `lefthook install` in each clone. Lefthook's single `use_stdin: true` script
passes Git's complete ref-update stream to `scripts/pre_push.py`; nothing else
consumes it. A script entry intentionally avoids Lefthook's implicit
current-branch push-file filter, which could skip deletion/other-ref updates. Git
arguments are forwarded without shell interpolation. A manually forced hook
without that stream fails with instructions.
The selector examines every outgoing commit plus the endpoint diff, not just the
last commit or net changes. Earlier code followed by docs still selects E2E,
even if that code was reverted before the tip.

Only paths under `docs/` and Markdown (`.md`, case-insensitive) anywhere count as
docs-only. Everything else, including unknown paths, lockfiles, hooks, scripts
and Markdown lint configuration, selects E2E. New branches compare against the
actual destination remote's tracked default-branch ancestry, not arbitrary stale
topic refs; missing ancestry/remote objects
select conservatively. Fetch current remote refs for an accurate new-branch
range. Deletions do not execute old code. Mixed and multi-ref pushes select one
suite, not one per ref.

For selected E2E pushes:

- Every relevant outgoing code tip must equal current HEAD. Another code tip is
  rejected: check it out and push separately. Several refs at HEAD run E2E once;
  genuinely docs-only refs may point elsewhere.
- All tracked files, including staged changes, must be clean. Commit or stash
  changes before pushing. The policy rechecks revision/cleanliness after the
  gates too, rejecting changes made during a long check.
- Non-ignored untracked non-documentation files are rejected because they could
  affect the build. Commit/remove/move them outside the checkout. Ignored build
  caches and local scratch areas remain ignored; do not hide application inputs
  in them.

No temporary checkouts/worktrees are created. Existing online Actions lock
verification, backend integration/tests/package build and frontend contract and
production-build gates still run even when E2E skips. They finish serially before
the one E2E assembly, preventing API/build/notice-output races and database
mutation overlap. Backend integration still requires the separate disposable
preview/test database described in the development guide; E2E owns its database.

Regression tests use synthetic repositories and an actual Lefthook stdin capture,
not network pushes. Run `python3 -m unittest discover -s scripts/tests` from root
and `(cd frontend && pnpm e2e:unit)` for lifecycle failure/cancellation tests.

## Failure evidence

Playwright retains traces and screenshots only on failure in
`frontend/test-results/browser/`; Uvicorn output is in
`frontend/test-results/server.log`, and the HTML report is in
`frontend/playwright-report/`. Local results are replaced on the next run. Use
`(cd frontend && pnpm exec playwright show-report)` or open a trace locally.
CI uploads only these diagnostic paths on failure and retains them for seven
days. It never uploads environment blobs, `.env` files, resolved configuration,
database data or credentials. Public-fixture browser/server output is still
review evidence: do not introduce real data or secrets into E2E fixtures/logs.
A build/container failure may occur before browser artifacts exist; inspect the
failed step's bounded log rather than interpreting absent artifacts as a skip.
