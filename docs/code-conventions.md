# Code conventions

## Hooks

Use Lefthook for pre-commit checks. Install the hooks with `lefthook install`
after cloning; setup and check commands are in the
[development guide](development.md#checks).

## Types

Keep Python and TypeScript as strictly typed as possible. Annotate interfaces,
handle missing values explicitly, and avoid `Any`/`any`, unchecked casts, and
type-checker suppressions. Validate untrusted input rather than asserting its type.

## Generated files

Change the source, not the generated output. The current build tracks the API
schema, generated client, and Varlock module so changes are reviewable and builds
can consume them without running generators. Regenerate them using the
[development commands](development.md#api-contract).

## Secrets

Use Varlock for secrets and environment configuration. Define configuration in
`backend/.env.schema` and access it through the generated typed `ENV` interface.
Run Python application commands through `varlock run -- ...`.

## Security and data

- Do not log secrets, resolved environment blobs, member payment details, or
  private documents. Redaction annotations are not automatic application logging
  protection.
- Keep workflow permissions minimal, action references locked, and PR checks free
  of real application credentials.

## Documentation

Keep documentation in `docs/`; only the root `AGENTS.md` is an entry point for
coding assistants. The legal `LICENSE` file remains at the root.
