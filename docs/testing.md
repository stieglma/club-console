# End-to-end testing

## Policy

Use Playwright Test without Gherkin. Give each test a descriptive name and
explicit `test.step('Given …')`, `When …` and `Then …` phases.

Cover meaningful user journeys through the production frontend and real backend.
Keep business-rule permutations and validation edge cases in frontend/backend
unit or integration tests. Use synthetic data and isolated fixtures.

## Running locally

Install dependencies and refresh license evidence as described in the
[development guide](development.md). A Docker-compatible runtime with
Testcontainers cleanup support must be available.

```sh
(cd frontend && pnpm exec playwright install chromium)
# Linux hosts may also need browser system libraries:
(cd frontend && pnpm exec playwright install-deps chromium)
(cd frontend && pnpm e2e)
# Also exercise the explicit development-only TOTP opt-out:
(cd frontend && E2E_TOTP_REQUIRED=false pnpm e2e)
```

The runner owns its disposable PostgreSQL container, builds the production app,
and cleans up its server and database. Do not run other builds, assembly or API
generation concurrently in the same checkout. Authentication is enabled: a setup
project uses the private bootstrap link to set a synthetic password, enroll TOTP,
and save a test-only session for the browser projects. `E2E_TOTP_REQUIRED=false`
uses optional enrollment instead; initial password setup remains mandatory and
enrolled accounts still require a second factor at login. The runner removes its
private link directory during cleanup. Browser artifacts contain synthetic
session credentials and recovery codes; never reuse these fixtures with real data.
`pnpm smoke` is an alias for `pnpm e2e`.

## Execution

- **Pre-push:** Lefthook selects E2E from the current branch's push-file diff,
  excluding `docs/**` and Markdown. A first push without tracking history may
  select all tracked files.
- **PR CI:** run when E2E tests, infrastructure or relevant dependencies change;
  ordinary application-only changes do not select it. See `.github/scripts/ci_changes.py`
  for the authoritative paths. Main pushes use the same selection.

Ordinary application changes rely on the solo developer's installed pre-push
hooks. Bot/web edits do not run those hooks. Revisit coverage when adding
contributors.

## Pre-push constraints

Install hooks with `lefthook install` and push only the checked-out branch.
E2E requires a clean working tree, including the index and non-ignored untracked
files. Commit or stash changes first. Missing prerequisites fail the push rather
than silently skipping E2E.

Existing backend integration gates still need their separate disposable test
PostgreSQL service; the E2E runner does not provision that service.

## Failures

See `frontend/test-results/` and `frontend/playwright-report/` locally, or the
failed CI job's diagnostic artifact. Keep failures visible; do not mask flaky
tests with retries.
