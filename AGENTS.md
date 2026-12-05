# Agent guidance

## Read if required

Consult these only when relevant to the task:

- [Project introduction and roadmap](docs/README.md): product intent and planning
- [Development guide](docs/development.md): setup, environment, commands, or CI questions
- [Security policy](docs/SECURITY.md): vulnerability reporting or data-handling questions

Keep human-facing documentation in `docs/`, not at the repository root. The legal
`LICENSE` remains at the root and must not be changed as incidental cleanup.

## Repository map

- `backend/`: independent Django/Django Ninja project, managed with uv and Poe
- `frontend/`: independent React/TypeScript/Vite+ project, managed with pnpm
- `docs/`: human-facing documentation (no package or workspace)
- `api/openapi.json`: ignored, generated API contract
- `scripts/`: license tooling, its tests, and publication scanning
- `.github/scripts/`: workflow job selection, result aggregation, and their tests
- `.github/workflows/`: component CI and workflow/secret security checks

There is no root package or cross-language workspace.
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
  [documented commands](docs/development.md#api-contract). API output is ignored;
  keep generated Varlock output tracked.
- Keep changes focused; do not bypass hooks, weaken checks, or add broad analyzer
  exclusions. Report verification blockers honestly.
- Do not add implementation narratives, test inventories, or speculative future
  guidance to project documentation as incidental feature work. Keep rationale
  in the issue or PR. Update documentation only when explicitly requested or
  needed to keep existing user/developer instructions accurate.

## Verification checklist

From the root, with the disposable PostgreSQL service running:

```sh
(cd backend && uv run --locked poe check)
(cd frontend && pnpm build)
markdownlint-cli2
python3 -m unittest discover -s scripts/tests
python3 -m unittest discover -s .github/scripts/tests
```

For workflow changes, also run `zizmor --offline --strict-collection
.github/workflows` and `gh actions-lock --verify-local --fail-on-warning`.
Regenerate the action lockfile and verify online when action references change.
Use `lefthook validate` after changing hook configuration.

Review diffs for secrets and non-synthetic data before committing. State which
checks were run and which could not run in the final handoff or PR description.
