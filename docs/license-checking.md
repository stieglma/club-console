# Dependency license checks and notices

License policy and build notices use one generated CycloneDX 1.6 SBOM at
`.cache/licenses/sbom.cdx.json`. It is Git-ignored; commit policy, scoped reviews,
scripts, tests, and reviewed fallback texts, not generated inventories.

## Generate or refresh the local cache

Install the pinned Syft version listed in the
[development prerequisites](development.md#prerequisites) from its
[upstream release](https://github.com/anchore/syft/releases/tag/v1.57.1), verifying
the checksum for your platform. Then, from the repository root:

```sh
(cd backend && uv sync --frozen)
(cd frontend && pnpm install --frozen-lockfile)
(cd backend && uv run --locked python ../scripts/check_licenses.py --refresh)
```

Use `--syft /path/to/syft` if it is not on PATH. Generation needs network access;
subsequent checks and notice builds use the cache offline. Regenerate after
lockfile, workflow, guarded tool-pin, or relevant license-text changes. A missing
or stale cache fails with instructions rather than skipping the gate.

## Check and maintain policy

```sh
(cd backend && uv run --locked poe licenses)
```

The check needs the frozen backend environment, but no database or application
secrets. `.github/license-policy.json` separates production and tooling rules.
Unknown licenses, incomplete inventory, ambiguous expressions, and changed
version/digest-scoped reviews fail. SPDX `AND` requires every term; `OR` permits
an approved choice; `WITH` requires exact license-plus-exception approval.

When updating dependencies or tools:

- Inspect their license terms and original notices, not just metadata identifiers.
- Review new shell downloads and update standalone-tool declarations; discovery
  does not interpret arbitrary shell commands.
- Keep corrections, conditional obligations, and fallback texts version-scoped
  with provenance and content digests. Do not add blanket package exemptions.
- Check account entitlements separately. The Gitleaks Action approval is limited
  to the reviewed personal-account repository; organization transfer needs review.

### Testcontainers metadata reviews

Testcontainers is development-only tooling. Its mature pinned 12.2.1 release
introduces three packages with legacy npm `licenses` arrays but no `license`
field. The version-scoped declarations in `.github/license-policy.json` bind the
empty declaration digest to reviewed installed files:

- `ssh2@1.17.0/LICENSE` and `buildcheck@0.0.7/LICENSE`: Brian White MIT text,
  consistent with the version-specific npm metadata/upstream mscdex repositories.
- `cpu-features@0.0.10/LICENSE`: Brian White MIT; its bundled
  `deps/cpu_features/LICENSE` also contains Apache-2.0 and the Android
  `ndk_compat` BSD-2-Clause terms. The correction retains all three with `AND`.
  The generated full SBOM preserves both original files, including bundled terms.

These are exact-version metadata corrections, not general acceptance of empty
licenses or clearance for redistribution. Optional native npm build scripts
remain unapproved; ordinary local Docker E2E does not need them.

## CI and delivered notices

The required license job installs both frozen environments, runs pinned
Syft/Anchore tooling, enriches the SBOM, and checks policy and lock coverage.
Successful runs retain the full **`dependency-sbom`** artifact for 14 days.
Both build jobs download that exact artifact from the same workflow run.
CI fetches declarations each run; inspect artifacts when reviewing updates.

Supported builds generate and verify notice bundles:

- `(cd frontend && pnpm build)` delivers `dist/third-party/`, linked from the app.
- `(cd backend && uv run --locked poe package-build)` embeds notices in both wheel
  and source archive. Bare `uv build` bypasses generation; use the Poe task.

Bundles contain original license/notice bytes, readable consolidated notices,
file hashes, an artifact-specific SBOM, and a separate copy of the project license.
Missing originals or installed-file mismatches fail the build. Delivered original
files receive a `.txt` suffix without changing their bytes. Supplemental/fallback
text provenance is recorded in [third-party texts](third-party/README.md).

## Release gate and coverage limits

```sh
(cd backend && uv run --locked python ../scripts/check_licenses.py --release)
```

This gate is currently blocked by unresolved redistribution obligations. It must
precede any future publication step. An SBOM and notices are not legal clearance:
covered-source delivery, applicable replacement/reverse-engineering rights, and
complete native/vendored-library coverage need artifact-specific review.

The inventory covers universal Python/npm locks, locked Actions, and declared
standalone tools. Original files reflect the generator host, not every platform.
Tool binaries' internal dependencies and OS/container contents are not exhaustively
covered. Tool-use approval does not approve redistributing a development environment;
notice export also fails on tooling packages that omit original license files.
