# Agent guidance

## Read first

- [Project introduction and roadmap](docs/README.md): product intent and status
- [Contributing](docs/CONTRIBUTING.md): change process and contribution terms
- [Development guide](docs/development.md): setup, environment, commands, and CI
- [Code conventions](docs/code-conventions.md): coding and documentation rules
- [Security policy](docs/SECURITY.md): private reporting and synthetic-data policy

Keep human-facing documentation in `docs/`, not at the repository root. The legal
`LICENSE` remains at the root and must not be changed as incidental cleanup.

## Repository map and current scope

- `backend/`: independent Django/Django Ninja project, managed with uv and Poe
- `frontend/`: independent React/TypeScript/Vite+ project, managed with pnpm
- `docs/`: human-facing documentation (no package or workspace)
- `api/openapi.json`: committed API contract
- `scripts/`: change selection, selector tests, and publication scanning
- `.github/workflows/`: component CI and workflow/secret security checks

There is no root package or cross-language workspace. The app is a scaffold:
only an application shell and example API exist. Allauth dependencies are present,
but authentication flows and roadmap domain features are not implemented.
Use clear English prose; include German domain terms when they clarify club
concepts. Distinguish planned features from implemented behavior.

## Working rules

- Run language commands from their component directory. From the root, use
  `(cd backend && ...)` or `(cd frontend && ...)` explicitly.
- Use pinned tools and frozen installs; keep lockfiles consistent. Do not relax
  the 14-day dependency release-age policy to make an install pass.
- Python application commands need `varlock run -- ...`, not `--inject vars`.
  The latter is appropriate for Compose only. Never print resolved configuration
  or the `__VARLOCK_ENV` blob.
- `APP_ENV=test` selects public disposable fixtures. No real secrets are required
  for CI, but tests need PostgreSQL. Never use this profile with real data.
- Do not edit generated API/Varlock files manually. Regenerate them using the
  [documented commands](docs/development.md#api-contract) and commit the output.
- Keep changes focused; do not bypass hooks, weaken checks, or add broad analyzer
  exclusions. Report verification blockers honestly.

## Verification checklist

From the root, with the disposable PostgreSQL service running:

```sh
(cd backend && uv run --locked poe check)
(cd frontend && pnpm build)
markdownlint-cli2
python3 -m unittest discover -s scripts/tests
```

For workflow changes, also run `zizmor --offline --strict-collection
.github/workflows` and `gh actions-lock --verify-local --fail-on-warning`.
Regenerate the action lockfile and verify online when action references change.
Use `lefthook validate` after changing hook configuration.

Review diffs for secrets and non-synthetic data before committing. State which
checks were run and which could not run in the final handoff or PR description.
