# Issue 9 implementation plan

## Agreed scope

Implement <https://github.com/stieglma/club-console/issues/9> using the existing
independent Django and React projects. This plan records the owner's decisions.
Authentication flows, deployment infrastructure, containers, release archives,
and CI browser gating are out of scope.

- Use ServeStatic 4.4.1's native `ServeStaticASGI` inside the existing
  Uvicorn/ASGI process for production static serving. The owner explicitly
  approved this switch, superseding the original BlackNoise 1.2.0 choice.
  Preserve the serving architecture; do not silently substitute a WSGI bridge
  or another serving design if it is unsuitable.
- Keep running the application simple: documented `uv run --locked poe ...`
  commands for explicit assembly and serving. No Node process in production.
- Build the frontend once into a backend-owned assembled build directory, keeping
  generated third-party notices. Do not put frontend assets in the Python wheel.
  Do not create a tar bundle, container, or dependency distribution format.
- Assembly and backend source belong to the same checkout/revision. Stop/restart
  the server for a new assembly; never build at application startup or mutate a
  running release. Describe rollback as restoring the matching revision and its
  assembled output, not as independently releasing frontend and backend.
- Enforce CSRF on the anonymous echo POST now, without adding authentication.
- Provide and run a repeatable local browser smoke test against the assembled
  application and real Django/Uvicorn. Do not add a required browser CI job.
- File a follow-up issue discussing E2E scope and CI strategy (when/how to run,
  cost, required versus optional checks, browser provisioning and diagnostics).

## Implementation sequence

### 1. Dependencies and serving design

Inspect the pinned Django Ninja, allauth, generator and runtime APIs before
coding. Select exact eligible ServeStatic and Playwright versions, respecting
both package managers' 14-day release-age floor. Verify ServeStatic works with
Python 3.14, Django 5.2 and Uvicorn and supports the required cache policy. Keep
lockfiles, license inventory tooling and notices consistent. Ask the supervisor
if a material incompatibility requires an architectural change.

The approved superseding selection on 2026-11-30 is **ServeStatic 4.4.1**:
PyPI artifacts uploaded 2026-11-14 are eligible; 4.5.0 (2026-11-23) is too young.
No age-policy exception is permitted. The exact published source exports
`ServeStaticASGI` with `add_files(root, prefix)`, `autorefresh=False`, a 60-second
short cache and `immutable_file_test` accepting a URL regex string. Register only
assets/notices and use the existing anchored Vite fingerprint pattern, not its
default Django-style hash pattern. No `collectstatic`, storage backend, duplicate
hashing, optional extras or WSGI bridge is needed. The wrapper depends only on
`asgiref`; Starlette and AnyIO still serve Skylos/MCP tooling and are retained by
normal lock resolution rather than removed manually.

The package explicitly classifies Python 3.14; its packaged upstream Django test
matrix ends at 5.1, so the real local ASGI/full-backend/browser checks establish
compatibility with our Django 5.2 runtime. Its MIT original is inspected and
exported by the existing SBOM/notices tooling. Recent upstream releases show
maintenance; CVE-2026-91117 affects <=4.3.3 and is patched since 4.3.4, including
4.4.1. OSV found no vulnerabilities for 4.4.1 on the selection date. See the
[development guide](../development.md#assembled-application-one-process) for
published source/advisory links and operational constraints.

Use the ASGI wrapper only for assembled static assets/notices, not as an API or
SPA catch-all. Django owns a guarded index fallback. Explicitly reserve backend
namespaces before that fallback: `/api`, `/accounts`, `/_allauth`, `/admin`,
`/static`, `/assets`, `/third-party`, including prefix roots and children.
The allauth prefixes are reservations only, not newly enabled auth routes;
verify the pinned headless allauth conventions and document the future boundary.

### 2. Backend API contract and security

Retain POST `/api/example`, request message length 1–100, and response fields
`message` and `healthy`. Describe Ninja's actual HTTP 422 `detail` response with
schema-owned required/optional/nullable fields, including actual validation
location/message/type/context shape where applicable. Do not introduce a custom
universal error envelope or change runtime validation semantics to fit types.

Add a small same-origin CSRF bootstrap endpoint that establishes a Django CSRF
cookie and returns a token usable by the frontend. Its response is schema-owned
and generated if included in the application API. Explicitly protect the Ninja
echo operation using supported Django/Ninja behavior; middleware presence alone
is not proof. Send CSRF tokens in the standard unsafe-request header; retain
same-origin credentials and do not enable CORS or disable protections.

Test with CSRF checks enabled: missing cookie/token, invalid token, valid
cookie/token, and hostile origin. Keep endpoint success, 422, message boundary,
and security tests distinct. Test authentication remains unimplemented; do not
claim anonymous CSRF enforcement implements cookie authentication.

Regenerate OpenAPI and all generated client/types/Zod files using documented
commands, never by editing generated files. Preserve freshness verification.
Document omission versus explicit null and the future PATCH implication without
adding PATCH endpoints or duplicate frontend contracts.

### 3. Frontend API boundary and UI

Configure Vite to proxy relative `/api/...` requests to local Django. No
hard-coded backend host in browser application code. Preserve one browser origin
and explain the development flow and any supported local proxy configuration.

Create one small shared API boundary that invokes the generated SDK and executes
generated Zod response validators for successful responses and expected 422
responses. Validate CSRF bootstrap responses too. Inspect generator options for
supported validation hooks, or parse explicitly within the boundary; never in
components. Do not hand-maintain request/response interfaces or validators.

Classify expected validation failures, transport failures, unexpected HTTP/server
failures, and malformed or schema-invalid responses separately. A malformed
successful response is a contract error, not a network error. Define precedence
for malformed 422 responses consistently and test it. Do not display raw bodies,
server validation input/context, stack traces, or exception messages.

Replace the disabled scaffold button with an accessible neutral echo form using
the existing styling/components. Keep the application title and notices link.
Provide clear idle, loading, success, input-validation-error, network-error,
unexpected HTTP/server-error and response-contract-error states. Handle retries
and repeated submissions without stale UI; disable submission while pending.
Use user-facing safe messages and accessible labels/status/error announcements.
No domain feature, authentication UI, or new routing framework is needed.

Add deterministic tests at both the shared boundary and component levels:
success, local/server validation, network rejection, unexpected status, invalid
JSON/schema, generated validator execution, loading and retry transitions, CSRF
bootstrap and unsafe header behavior. Mock HTTP at a seam that still exercises
the real generated SDK and generated response validators.

### 4. Assembly, routing and cache behavior

Add explicit assembly and serving Poe tasks. Assembly calls the existing
frontend production build exactly once, including notice generation and
verification, then stages its output into a Git-ignored backend-owned build
location. Prefer safe replacement rather than leaving stale files. Include
simple revision/provenance information if useful; do not invent a distribution
system. A serving command starts Uvicorn only, with no frontend build and no
Node requirement. Fail clearly if the configured assembled output is absent.
Keep API-only development and schema export/tests usable without a frontend
build, using explicit delivery configuration where needed. New configuration
belongs in Varlock schema; regenerate its typed file if changed.

Serve `/` and frontend routes as the SPA for appropriate browser GET/HEAD
requests. Unknown API/backend namespaces and missing files must not become
successful index responses. Reject traversal and do not expose arbitrary files.
Fingerprint-generated `/assets/...` files get long-lived immutable caching;
`index.html` must revalidate (`no-cache` or equivalent). Non-fingerprinted
notices must not accidentally get immutable caching. Test GET and HEAD,
content types, direct navigation, cache headers, unknown API routes, missing
assets/notices and backend prefix roots/children. Exercise the real ASGI serving
layer, not only Django test-client routing that bypasses the static wrapper.

### 5. Real browser smoke test

Add pinned Playwright development tooling and a documented local command. The
smoke runner assembles once (or accepts an explicitly preassembled location),
starts real Uvicorn using public disposable test configuration and PostgreSQL,
waits for readiness with a bounded timeout, runs a real browser, and cleans up
its process even on failure. Do not run Vite as the production test server.
Do not silently skip missing prerequisites or browser installation.

Exercise page loading, a frontend nested-route refresh, real echo submission
through generated SDK/CSRF/Django, displayed success, and availability of notices.
Routing/cache integration tests may supplement browser assertions via HTTP.
Keep unit tests independent of browser installation. No CI workflow changes are
needed unless required to keep existing non-browser checks correct.

### 6. Documentation and verification

Update `docs/development.md` (and relevant existing docs) with API integration,
CSRF acquisition/enforcement, reserved URLs, allauth contract separation,
serialization semantics, development proxy, chosen static mechanism, assembly,
serve, restart/rollback, browser installation and smoke commands. Distinguish
implemented functionality from future authentication and E2E CI work.

Run the repository gates with disposable PostgreSQL:

```sh
(cd backend && uv run --locked poe check)
(cd frontend && pnpm build)
markdownlint-cli2
python3 -m unittest discover -s scripts/tests
```

Also run the new local production browser smoke and targeted ASGI delivery tests.
Refresh the license SBOM using documented pinned tooling after dependency changes
and verify notices. If workflow files change, run the prescribed Zizmor/action
lock checks; if hooks change, run `lefthook validate`. Do not bypass hooks, relax
checks or add broad analyzer exclusions. Report blockers honestly.

## Handoff and publication

The implementation child works in the current branch and checkout, does not
spawn further agents, and does not create/push a PR. Return changed files,
architectural details, dependency choices, test evidence, blockers and any
remaining decisions. The supervisor reviews the diff, fixes small issues,
files/links the E2E follow-up, and creates a PR referencing `Closes #9` with
verification results and the follow-up link. Review for secrets and synthetic
data before committing/pushing. No automatic merge is authorized.
