# Code conventions

Prefer small, explicit changes that follow nearby code. Keep business rules out
of UI rendering and transport plumbing as domain features are introduced. Do not
add speculative abstractions or dependencies just to anticipate roadmap items.

## Python and Django

- Use Python 3.14 and the existing Django 5.2 LTS/Django Ninja stack.
- Let Ruff format code and enforce the configured lint rules. Use type annotations
  for new interfaces and keep ty passing. The project uses `django-types`, not
  `django-stubs`.
- Use Django migrations for model changes. Commit migrations and verify
  `makemigrations --check --dry-run` stays clean.
- Use timezone-aware dates/times and the configured timezone rather than naive
  timestamps or hard-coded local-time assumptions.
- Keep environment validation/defaults in `.env.schema`; application settings
  consume typed `ENV` attributes rather than ad-hoc `os.environ` lookups.
- Test behavior with pytest/pytest-django in `backend/tests/`. Tests use PostgreSQL,
  not SQLite. Include validation failures and permission boundaries when relevant.
- Keep Skylos strict checks passing. Add narrowly explained entry points only for
  code genuinely loaded indirectly; do not disable dead-code analysis broadly.

## TypeScript and React

- Use strict TypeScript, including `noUncheckedIndexedAccess`. Handle missing
  values explicitly rather than silencing the compiler with `any` or assertions.
- Use functional React components and the existing Tailwind/Base UI conventions.
  The `@/` alias resolves to `frontend/src/`.
- Keep components focused; use the existing tooling before introducing another
  state, styling, or validation library.
- Use Vite+ formatting/linting, TypeScript checks, and Fallow dead-code checks.
  Do not add unused code just to consume a dependency.
- Write tests with the existing Testing Library/Vitest setup in `frontend/tests/`.
  Test observable behavior rather than implementation details.

## API and generated files

- Change the backend schema/source first, then regenerate the contract/client as
  described in the [development guide](development.md#api-contract).
- Commit `api/openapi.json` and the entire `frontend/src/api/generated/` output
  together. Do not hand-edit generated API files.
- Regenerate `backend/src/club_console_backend/env.py` from `.env.schema` with the
  pinned Varlock CLI. Do not reformat or patch generated output.
- Keep generator exclusions narrow. Handwritten code must remain covered by
  format, lint, types, tests, and dead-code analysis.

## Security and data

- Use synthetic fixtures only. Never use real or anonymized production data.
- Do not log secrets, resolved environment blobs, member payment details, or
  private documents. Redaction annotations are not automatic application logging
  protection.
- Do not treat soft deletion as GDPR erasure or describe planned controls as
  implemented compliance guarantees.
- Keep workflow permissions minimal, action references locked, and PR checks free
  of real application credentials. Follow the [security policy](SECURITY.md).

## Documentation

- Keep documentation in `docs/`; only the root `AGENTS.md` is an entry point for
  coding assistants. The legal `LICENSE` file remains at the root.
- Use clear English prose; include German domain terms when they clarify club
  concepts. Distinguish planned features from implemented behavior.
- Start each page with one level-one heading, use sequential heading levels, and
  label fenced code blocks with a language (`sh`, `json`, `text`, etc.).
- Use relative links between repository documents. State each command's working
  directory and avoid instructions that depend on undocumented local state.
- Run the globally installed `markdownlint-cli2` from the root. Hooks assume it
  exists; CI uses the Markdownlint action. Both use the shared configuration,
  excluding dependency/cache/build artifacts.
- Keep lines readable (normally around 80 characters). Markdown line length is
  not enforced because tables, links, and shell commands can legitimately be long.
- Update the relevant guide when behavior changes instead of adding setup details
  back into the project introduction.
