# Code conventions

## Types and boundaries

Keep Python and TypeScript strictly typed. Avoid `Any`/`any`, unchecked casts
and type-checker suppressions. Validate untrusted input at boundaries rather
than asserting its type.

Use the generated API client and validators through a shared frontend API
boundary, not handwritten component contracts.

## Generated files

Change the source, then regenerate the API schema/client or typed Varlock loader
using the [development commands](development.md). Commit generated changes with
their source; do not edit generated output by hand.

## Configuration and security

Define backend configuration in `backend/.env.schema` and access it through the
generated typed `ENV` interface. Run Python application commands through
`varlock run -- ...`.

Never log secrets, resolved environment blobs, payment details or private
documents. Redaction annotations do not protect application logs. Keep workflow
permissions minimal, action references locked, and PR checks free of real
application credentials.

## Documentation

Keep human-facing documentation in `docs/`, focused on durable decisions and
non-obvious operational requirements. Do not duplicate configuration, test
inventories or implementation history. Legal texts retain their required locations.
