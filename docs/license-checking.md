# Dependency license checks and notices

Policy and notice generation share the ignored SBOM at
`.cache/licenses/sbom.cdx.json`. Commit reviewed policy and source changes, not
generated inventories. Passing the policy gate is not legal clearance to publish.

## Generate or refresh the local cache

Install Syft from its [upstream releases](https://github.com/anchore/syft/releases),
using the version pinned in `.github/workflows/ci.yml` and verifying the release
checksum. Then run:

```sh
(cd backend && uv sync --frozen)
(cd frontend && pnpm install --frozen-lockfile)
(cd backend && uv run --locked python ../scripts/check_licenses.py --refresh)
```

Use `--syft /path/to/syft` if it is not on PATH. Refresh needs network access;
subsequent checks use the cache offline. Refresh after dependency, workflow,
reviewed tool-pin or license-evidence changes. It never grants new approvals.

The development guide contributes its fenced code examples, not surrounding
prose, to the cache fingerprint. Keep installation commands and reviewed tool
pins in fenced blocks: changing or adding an example, including a new download,
requires a refresh; editing prose alone does not. Lockfiles, hook/workflow
configuration and license texts remain fingerprinted byte-for-byte. Existing
caches need one refresh when adopting this narrower fingerprint.

## Maintain policy

```sh
(cd backend && uv run --locked poe licenses)
```

The check needs no database or application secrets.
`.github/license-policy.json` distinguishes production dependencies from tooling.
Unknown terms, incomplete inventories and stale reviews fail the gate.

For dependency and tool changes:

- Review original license and notice files, not just package metadata.
- Keep metadata corrections, conditional obligations and fallback texts scoped
  to the reviewed version and content digest; do not add blanket exemptions.
- Declare standalone tools explicitly; discovery cannot interpret arbitrary
  download scripts.
- Review account entitlements separately. Moving this personal-account repository
  to an organization requires reviewing the Gitleaks Action entitlement.

## Delivered notices

Frontend builds include `dist/third-party/`; backend `poe package-build` includes
notices in wheel and source archives. Use those build commands rather than
bypassing notice generation. CI retains the checked `dependency-sbom` artifact
for dependency reviews.

Bundles preserve original license/notice texts and include artifact-specific
inventory. Supplemental and fallback text provenance is documented in
[third-party texts](third-party/README.md).

## Release gate and coverage limits

Before publishing artifacts:

```sh
(cd backend && uv run --locked python ../scripts/check_licenses.py --release)
```

Release is currently blocked by the obligations listed in the policy. Native and
vendored components, covered-source delivery and applicable replacement rights
need artifact-specific review. The inventory does not exhaustively cover internal
tool dependencies or OS/container contents. Approval to use a development tool
does not approve redistributing that tool or a development environment.
