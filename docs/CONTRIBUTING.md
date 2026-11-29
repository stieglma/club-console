# Contributing to Club Console

Thanks for helping build Club Console. The project is in early development;
the [README roadmap](README.md#roadmap--planned-features) describes goals rather
than existing functionality.

## Before you start

- Discuss substantial features, architectural changes, or new dependencies in an
  issue before implementing them. Small fixes and documentation improvements
  can go straight to a pull request.
- Read the [development guide](development.md) for setup and commands, and
  follow the [code conventions](code-conventions.md).
- Use only synthetic data. Never submit real member records, production exports
  (even anonymized), credentials, or private documents in code, issues, or PRs.
- Report vulnerabilities privately through the [security policy](SECURITY.md),
  not a public issue or PR.

## Contribution terms

The repository uses the [PolyForm Noncommercial License 1.0.0](../LICENSE), not an
open-source license. The copyright holder may offer their own work under
separate commercial terms.

Before submitting an outside code contribution, contact the maintainer to agree
on contribution terms that permit its inclusion in separate commercial licenses.
The public non-commercial license alone does not grant that relicensing right.
This guide does not establish a contributor license agreement or transfer rights.
Do not include third-party code without checking its license and attribution
requirements with the maintainer.

## Pull request workflow

1. Create a focused branch from `main`.
2. Install dependencies and hooks using the
   [getting-started instructions](development.md#getting-started).
3. Implement the change with tests for new behavior and regressions.
4. Update relevant documentation. If the API changes, regenerate and commit the
   [API contract and client](development.md#api-contract).
5. Run the [checks](development.md#checks) for affected components and
   Markdown. Before pushing, the hook also runs both full project gates and
   online workflow-lock verification; PostgreSQL must be running.
6. Review `git diff` and the staged diff for unintended files and sensitive data.
   A clean secret scan is not a substitute for manual review.
7. Open a PR against `main`. Explain the problem, approach, verification commands
   and results, and any limitations. Link the related issue if one exists.
   Add screenshots for intentional UI changes using synthetic data only.

Keep commits and PRs focused. Do not bypass failing hooks or checks to get a
change through. If a check cannot run, describe the blocker in the PR.

## CI and review

CI selects application checks and Markdown linting according to changed paths.
Markdown/configuration changes select the Markdown job, which lints all repository
Markdown; unrelated application-only changes skip it. Secret detection runs for
every PR, including documentation-only changes.
The stable required summaries are `CI required` and `Workflow security required`.
Applicable application checks include tests, builds, contract freshness, and
SonarQube Cloud quality gates. Fork and Dependabot PRs skip only Sonar analysis
because its OIDC authentication is unavailable there.

Workflow dependencies are locked in `.github/workflows/actions.lock`. After
changing an action reference, run `gh actions-lock` and
`gh actions-lock --verify --fail-on-warning` and commit the updated lockfile.
Never use `pull_request_target` to expose privileged credentials to PR code.

For release/publication review, also run `sh scripts/scan-before-publication.sh`.
Maintainers must verify private vulnerability reporting, available secret
scanning/push protection, and required status/code-scanning protections in GitHub
settings; repository files do not enable those protections automatically.
