# End-to-end testing

## Policy

Use Playwright Test without Gherkin. Give each test a descriptive name and
explicit `test.step('Given …')`, `When …` and `Then …` phases.

Cover meaningful user journeys through the production frontend and real backend.
Keep business-rule permutations and validation edge cases in frontend/backend
unit or integration tests. Use only synthetic data; add persistence assertions
and isolated domain fixtures when the feature needs them.

## Running locally

Install dependencies and refresh license evidence as described in the
[development guide](development.md). A Docker-compatible runtime with
Testcontainers cleanup support must be available.

```sh
(cd frontend && pnpm exec playwright install chromium)
# Linux hosts may also need browser system libraries:
(cd frontend && pnpm exec playwright install-deps chromium)
(cd frontend && pnpm e2e)
```

The runner owns its disposable PostgreSQL container, builds the production app,
and cleans up its server and database. Never point it at real data. Do not run
other builds, assembly or API generation concurrently in the same checkout.
`pnpm smoke` is an alias for `pnpm e2e`.

## Execution

- **Pre-push:** run E2E for any non-documentation change across the entire outgoing
  range. Only `docs/**` and Markdown files count as documentation-only.
- **PR CI:** run when E2E tests, infrastructure or relevant dependencies change;
  ordinary application-only changes do not select it. See `scripts/ci_changes.py`
  for the authoritative paths. Main pushes use the same selection.
- No manual dispatch workflow. On-demand execution and outside-contributor policy
  are deferred until needed.

The solo developer intentionally relies on installed pre-push hooks for ordinary
application changes. Bot/web edits do not run hooks. Revisit this policy when the
contributor model changes, not merely because hooks can technically be bypassed.

## Pre-push constraints

Install hooks with `lefthook install`. For a selected E2E push:

- Outgoing code tips must equal checked-out `HEAD`; push other tips separately.
- Tracked files and the index must be clean. Non-ignored untracked application
  files are rejected because they could alter the tested build.
- Multiple refs at the same code tip run the suite once. Missing prerequisites
  fail the push rather than silently skipping E2E.

Existing backend integration gates still need their separate disposable test
PostgreSQL service; the E2E runner does not provision that service.

## Failures

See `frontend/test-results/` and `frontend/playwright-report/` locally, or the
failed CI job's diagnostic artifact. Do not put real data, secrets or resolved
configuration into fixtures, logs or uploaded artifacts. Keep failures visible;
do not mask flaky tests with retries.
