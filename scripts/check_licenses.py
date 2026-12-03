"""Offline license-policy gate; --refresh collects evidence, never grants approval.

Run with the backend's frozen environment (PyYAML is a declared dev dependency).
The evidence covers universal lockfiles, not just packages installed on this host.
"""

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / ".github/license-policy.json"
SBOM = ROOT / ".cache/licenses/sbom.cdx.json"


def load_sbom() -> dict:
    """Read the generated local/CI artifact, never a committed inventory."""
    try:
        return json.loads(SBOM.read_text())
    except FileNotFoundError as exc:
        raise LicenseError(
            "No cached SBOM. Install both frozen environments and pinned Syft, "
            "then run (cd backend && uv run --locked python "
            "../scripts/check_licenses.py --refresh). See docs/license-checking.md."
        ) from exc


class LicenseError(ValueError):
    """Missing evidence, unsupported input, or invalid policy."""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_yaml(path: Path) -> list[dict]:
    import yaml

    return list(yaml.safe_load_all(path.read_text()))


def evidence_source(root: Path, path: str) -> bytes:
    """Ignore guide prose, but retain every fenced example as a tooling input.

    Installation commands and reviewed guide pins must stay in fenced blocks.
    Hash all blocks, not just known pins, so new downloads also invalidate evidence.
    Other license inputs remain byte-for-byte fingerprints.
    """
    content = (root / path).read_bytes()
    if path != "docs/development.md":
        return content
    blocks: list[str] = []
    lines: list[str] | None = None
    marker = ""
    for line in content.decode().splitlines(keepends=True):
        if lines is None:
            opening = re.fullmatch(r" {0,3}(`{3,}|~{3,})([^\r\n]*)\r?\n?", line)
            if opening:
                marker = opening[1]
                lines = []
        elif re.fullmatch(
            rf" {{0,3}}{re.escape(marker[0])}{{{len(marker)},}}[ \t]*\r?\n?", line
        ):
            blocks.append("".join(lines))
            lines = None
        else:
            lines.append(line)
    if lines is not None:
        raise LicenseError(f"Unclosed code fence in {path}")
    if not blocks:
        raise LicenseError(f"No fenced tooling examples in {path}")
    return json.dumps(blocks, ensure_ascii=False).encode()


def fingerprints(root: Path) -> dict[str, str]:
    paths = [
        "LICENSE",
        "backend/pyproject.toml",
        "backend/.python-version",
        "backend/uv.lock",
        "backend/compose.yml",
        "frontend/package.json",
        "frontend/.node-version",
        "frontend/pnpm-lock.yaml",
        "frontend/pnpm-workspace.yaml",
        "lefthook.yml",
        "docs/development.md",
        ".github/syft.yml",
    ]
    paths += [
        str(p.relative_to(root)) for p in (root / "docs/third-party").rglob("*.txt")
    ]
    paths += [
        str(p.relative_to(root))
        for p in (root / ".github/workflows").iterdir()
        if p.suffix in {".yml", ".yaml", ".lock"}
    ]
    # Also guard local composite actions: their downloads need explicit review.
    paths += [
        str(p.relative_to(root))
        for p in (root / ".github/actions").rglob("*")
        if p.is_file()
    ]
    return {p: digest(evidence_source(root, p)) for p in sorted(paths)}


def closure(roots: list[str], edges: dict[str, list[str]]) -> set[str]:
    found: set[str] = set()
    pending = list(roots)
    while pending:
        key = pending.pop()
        if key in found:
            continue
        if key not in edges:
            raise LicenseError(f"Unresolved dependency: {key}")
        found.add(key)
        pending.extend(edges[key])
    return found


def python_packages(lock: dict) -> list[dict]:
    packages = lock["package"]
    by_name = {p["name"]: p for p in packages}
    if len(by_name) != len(packages):
        raise LicenseError(
            "Multiple Python versions per name need explicit collector support"
        )
    project = by_name["club-console-backend"]
    production: set[str] = set()
    visited: set[tuple[str, tuple[str, ...]]] = set()
    pending = list(project.get("dependencies", []))
    while pending:
        dep = pending.pop()
        name = dep["name"]
        extras = tuple(sorted(dep.get("extra", [])))
        if (name, extras) in visited:
            continue
        visited.add((name, extras))
        production.add(name)
        p = by_name[name]
        pending.extend(p.get("dependencies", []))
        for extra in extras:
            pending.extend(p.get("optional-dependencies", {}).get(extra, []))
    result = []
    for p in packages:
        if p is project:
            continue
        if p.get("source") != {"registry": "https://pypi.org/simple"}:
            raise LicenseError(f"Unreviewed Python source: {p['name']}")
        result.append(
            {
                "id": f"pypi:{p['name']}@{p['version']}",
                "name": p["name"],
                "version": p["version"],
                "ecosystem": "pypi",
                "scope": "production" if p["name"] in production else "tooling",
            }
        )
    return result


def npm_packages(documents: list[dict]) -> list[dict]:
    result: dict[str, dict] = {}
    for doc in documents:
        if doc.get("lockfileVersion") != "9.0":
            raise LicenseError("Unsupported pnpm lockfile version")
        packages = doc.get("packages", {})
        snapshots = doc.get("snapshots", {})
        edges = {}
        for key, value in snapshots.items():
            edges[key] = [
                f"{name}@{version}"
                for section in ("dependencies", "optionalDependencies")
                for name, version in (value or {}).get(section, {}).items()
            ]
        prod_roots = []
        for importer in doc.get("importers", {}).values():
            for section in ("dependencies", "optionalDependencies"):
                prod_roots += [
                    f"{name}@{spec['version']}"
                    for name, spec in importer.get(section, {}).items()
                ]
        production = {key.split("(")[0] for key in closure(prod_roots, edges)}
        for key, package in packages.items():
            name, version = key.rsplit("@", 1)
            resolution = package.get("resolution", {})
            if (
                not name
                or not re.fullmatch(r"\d[^/@]*", version)
                or "integrity" not in resolution
            ):
                raise LicenseError(f"Unreviewed npm source: {key}")
            if resolution.get("tarball"):
                raise LicenseError(f"Custom npm tarball needs review: {key}")
            item = {
                "id": f"npm:{key}",
                "name": name,
                "version": version,
                "ecosystem": "npm",
                "scope": "production" if key in production else "tooling",
            }
            if item["id"] not in result or item["scope"] == "production":
                result[item["id"]] = item
    return list(result.values())


def action_packages(lock: dict) -> list[dict]:
    result = []
    for key, entry in lock["dependencies"].items():
        commit = entry["commit"].removeprefix("sha1-")
        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise LicenseError(f"Invalid action commit: {key}")
        repository = key.split("@", 1)[0]
        result.append(
            {
                "id": f"action:{key}",
                "name": repository,
                "version": commit,
                "ecosystem": "action",
                "scope": "tooling",
            }
        )
    return result


def expected_packages(root: Path) -> list[dict]:
    python = python_packages(tomllib.loads((root / "backend/uv.lock").read_text()))
    npm = npm_packages(read_yaml(root / "frontend/pnpm-lock.yaml"))
    actions = action_packages(read_yaml(root / ".github/workflows/actions.lock")[0])
    return sorted(python + npm + actions, key=lambda p: p["id"])


def fetch(url: str) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": "club-console-license-check"}
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read(8 * 1024 * 1024)
        except urllib.error.HTTPError as exc:
            if exc.code < 500 or attempt == 2:
                raise
        except (TimeoutError, urllib.error.URLError) as exc:
            if attempt == 2:
                raise LicenseError(f"Unable to fetch {url}: {exc}") from exc
    raise LicenseError(f"Unable to fetch {url}")


def collect(item: dict) -> dict:
    item = dict(item)
    if item["ecosystem"] == "action":
        # Fetch at the locked commit, not at a moving tag. Custom terms remain
        # unknown until an exact digest has been reviewed in policy.
        base = f"https://raw.githubusercontent.com/{item['name']}/{item['version']}/"
        for filename in ("LICENSE", "LICENSE.txt", "LICENSE.md", "license", "COPYING"):
            try:
                raw = fetch(base + filename)
                item.update(
                    declared="LicenseRef-ReviewRequired",
                    evidence=base + filename,
                    evidence_sha256=digest(raw),
                    license_text=raw.decode("utf-8"),
                )
                return item
            except urllib.error.HTTPError as exc:
                if exc.code != 404:
                    raise
        raise LicenseError(f"No license text found for {item['id']}")
    if item["ecosystem"] == "pypi":
        url = f"https://pypi.org/pypi/{item['name']}/{item['version']}/json"
        info = json.loads(fetch(url))["info"]
        declaration = info.get("license_expression") or info.get("license")
        if not declaration:
            declaration = " | ".join(
                c for c in info.get("classifiers", []) if c.startswith("License ::")
            )
    else:
        name = urllib.parse.quote(item["name"], safe="")
        url = f"https://registry.npmjs.org/{name}/{item['version']}"
        info = json.loads(fetch(url))
        declaration = info.get("license") or ""
        if isinstance(declaration, dict):
            declaration = declaration.get("type", "")
    if not isinstance(declaration, str):
        raise LicenseError(f"Unexpected license metadata for {item['id']}")
    item.update(
        declared=declaration, evidence=url, evidence_sha256=digest(declaration.encode())
    )
    return item


def allowed_expression(expression: str, allowed: set[str]) -> bool:
    """Parse a strict SPDX-expression subset; unknown IDs/exceptions fail closed.

    WITH is one indivisible license+exception decision, never ignored. Both
    branches are always parsed, including a branch not needed to satisfy OR.
    """
    tokens = re.findall(r"\(|\)|[^\s()]+", expression)
    index = 0

    def atom() -> bool:
        nonlocal index
        if index >= len(tokens):
            raise LicenseError("Incomplete license expression")
        token = tokens[index]
        index += 1
        if token == "(":
            value = disjunction()
            if index >= len(tokens) or tokens[index] != ")":
                raise LicenseError("Unbalanced license expression")
            index += 1
            return value
        if token in {"AND", "OR", "WITH", ")"}:
            raise LicenseError("Invalid license expression")
        if index < len(tokens) and tokens[index] == "WITH":
            index += 1
            if index >= len(tokens) or tokens[index] in {"AND", "OR", "WITH", "(", ")"}:
                raise LicenseError("Missing SPDX exception")
            token += " WITH " + tokens[index]
            index += 1
        return token in allowed

    def conjunction() -> bool:
        nonlocal index
        value = atom()
        while index < len(tokens) and tokens[index] == "AND":
            index += 1
            right = atom()
            value = value and right
        return value

    def disjunction() -> bool:
        nonlocal index
        value = conjunction()
        while index < len(tokens) and tokens[index] == "OR":
            index += 1
            right = conjunction()
            value = value or right
        return value

    result = disjunction()
    if index != len(tokens):
        raise LicenseError("Unexpected license-expression tokens")
    return result


def evaluate(
    items: list[dict], policy: dict, release: bool = False
) -> tuple[list[str], list[dict]]:
    errors = []
    decisions = []
    ids = {item["id"] for item in items}
    for section in ("declarations", "conditional"):
        for key in policy.get(section, {}):
            if key not in ids:
                errors.append(f"Stale {section} entry: {key}")
    for item in items:
        expression = item["declared"].strip()
        override = policy.get("declarations", {}).get(item["id"])
        if override:
            if override["sha256"] != item["evidence_sha256"] or not override.get(
                "reason"
            ):
                errors.append(
                    f"{item['id']}: declaration review is stale or undocumented"
                )
                continue
            expression = override["expression"]
        if "sbom_expression" in item and item["sbom_expression"] != expression:
            errors.append(
                f"{item['id']}: SBOM license differs from reviewed declaration"
            )
            continue
        allowed = set(policy["allowed"][item["scope"]])
        approval = policy.get("conditional", {}).get(item["id"])
        if approval:
            if (
                approval["expression"] != expression
                or not approval.get("obligations")
                or approval.get("scope", "tooling") != item["scope"]
            ):
                errors.append(
                    f"{item['id']}: conditional approval does not match evidence"
                )
                continue
            if release and not approval.get("release_approved", False):
                errors.append(
                    f"{item['id']}: release obligations still require sign-off"
                )
        try:
            # A conditional decision approves this exact expression, not its
            # individual licenses globally. Still parse every branch strictly.
            accepted = allowed_expression(expression, allowed) or bool(approval)
        except LicenseError:
            accepted = False
        if not accepted:
            errors.append(
                f"{item['id']} [{item['scope']}]: unapproved license {expression!r}"
            )
        decisions.append(
            {
                **item,
                "expression": expression,
                "obligations": approval["obligations"] if approval else [],
                "accepted": accepted,
            }
        )
    return errors, decisions


def check_snapshot(root: Path, evidence: dict, expected: list[dict]) -> None:
    if evidence.get("schema") != 1 or evidence.get("inputs") != fingerprints(root):
        raise LicenseError(
            "Evidence inputs changed. Run --refresh, review tooling/download changes "
            "and the evidence diff."
        )
    actual = [
        {k: item[k] for k in ("id", "name", "version", "ecosystem", "scope")}
        for item in evidence["packages"]
    ]
    if actual != expected:
        raise LicenseError(
            "Evidence does not cover exactly the current locked packages"
        )
    if len({p["id"] for p in actual}) != len(actual):
        raise LicenseError("Duplicate evidence entries")
    for item in evidence["packages"]:
        if not item.get("evidence") or not re.fullmatch(
            r"[0-9a-f]{64}", item.get("evidence_sha256", "")
        ):
            raise LicenseError(f"Missing evidence for {item['id']}")
        if (
            item["ecosystem"] != "action"
            and digest(item["declared"].encode()) != item["evidence_sha256"]
        ):
            raise LicenseError(f"Declaration digest mismatch: {item['id']}")


def check_tools(root: Path, policy: dict) -> list[dict]:
    """Standalone downloads are reviewed declarations, not inferred from shell."""
    tools = policy["standalone"]
    if not tools:
        raise LicenseError("Standalone tooling inventory is empty")
    for tool in tools:
        if not tool.get("obligations") or not tool.get("evidence"):
            raise LicenseError(f"Undocumented standalone tool: {tool['id']}")
        references = [(tool["source"], tool["pin"])] + tool.get("references", [])
        for path, pin in references:
            content = evidence_source(root, path).decode()
            source = (
                "\n".join(json.loads(content))
                if path == "docs/development.md"
                else content
            )
            matches = (
                source.strip() == pin if path.endswith("-version") else pin in source
            )
            if not matches:
                raise LicenseError(
                    f"Standalone tool pin changed: {tool['id']} in {path}"
                )
        if not allowed_expression(
            tool["expression"], set(policy["allowed"]["tooling"])
        ):
            raise LicenseError(f"Unapproved standalone tool: {tool['id']}")
    return tools


def validate_sbom(
    root: Path, document: dict, policy: dict
) -> tuple[list[str], list[dict]]:
    import license_sbom

    evidence = license_sbom.read(document)
    check_snapshot(root, evidence, expected_packages(root))
    expected_tools = sorted(
        [
            {key: tool[key] for key in ("id", "expression", "evidence")}
            for tool in policy["standalone"]
        ],
        key=lambda tool: tool["id"],
    )
    if sorted(evidence["standalone"], key=lambda tool: tool["id"]) != expected_tools:
        raise LicenseError(
            "SBOM standalone-tool inventory differs from reviewed policy"
        )
    if license_sbom.project_license(document) != (root / "LICENSE").read_bytes():
        raise LicenseError("SBOM application license text differs from LICENSE")
    return evaluate(evidence["packages"], policy)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Fetch locked-version evidence; does not approve licenses",
    )
    parser.add_argument(
        "--release", action="store_true", help="Also block unresolved release sign-offs"
    )
    parser.add_argument(
        "--report",
        type=Path,
        help="Write a JSON inventory with decisions (not a notice bundle)",
    )
    parser.add_argument(
        "--scan", type=Path, help="CycloneDX 1.6 output from the pinned Syft action"
    )
    parser.add_argument(
        "--syft",
        default="syft",
        help="Pinned local Syft executable for refresh/verification",
    )
    parser.add_argument(
        "--verify-installed",
        action="store_true",
        help="Verify scanner coverage and installed notice files against the SBOM",
    )
    args = parser.parse_args()
    try:
        policy = json.loads(POLICY.read_text())
        if policy.get("schema") != 1:
            raise LicenseError("Unsupported policy schema")
        event_path = os.environ.get("GITHUB_EVENT_PATH")
        if event_path:
            event = json.loads(Path(event_path).read_text())
            if (
                event.get("repository", {}).get("owner", {}).get("type")
                != policy["repository_owner_type"]
            ):
                raise LicenseError(
                    "Repository owner type changed: review the Gitleaks Action "
                    "EULA/key entitlement"
                )
        expected = expected_packages(ROOT)
        import license_sbom

        scanner: dict = {}
        if args.refresh or args.verify_installed:
            scanner = (
                json.loads(args.scan.read_text())
                if args.scan
                else license_sbom.scan(ROOT, args.syft)
            )
            license_sbom.scanner_mapping(scanner, expected)
        if args.refresh:
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                packages = list(pool.map(collect, expected))
            document = license_sbom.create(
                packages,
                fingerprints(ROOT),
                policy,
                scanner,
                license_sbom.installed_files(policy),
            )
            SBOM.parent.mkdir(parents=True, exist_ok=True)
            SBOM.write_text(json.dumps(document, indent=2) + "\n")
        else:
            document = load_sbom()
        if args.verify_installed:
            by_id = {c["bom-ref"]: c for c in document["components"]}
            for key, files in license_sbom.installed_files(policy).items():
                stored = {
                    name: raw
                    for name, raw in license_sbom.evidence_files(
                        by_id.get(key, {})
                    ).items()
                    if not name.startswith("supplemental/")
                }
                if key not in by_id or stored != files:
                    raise LicenseError(
                        f"Installed notice files differ from SBOM: {key}"
                    )
        tools = check_tools(ROOT, policy)
        errors, decisions = validate_sbom(ROOT, document, policy)
        if args.release:
            errors, decisions = evaluate(
                license_sbom.read(document)["packages"], policy, True
            )
        if args.release:
            errors += policy["release_blockers"]
        if args.report:
            args.report.write_text(
                json.dumps(
                    {"packages": decisions, "standalone": tools, "errors": errors},
                    indent=2,
                )
                + "\n"
            )
        for error in errors:
            print(error, file=sys.stderr)
        conditional = sum(bool(p["obligations"]) for p in decisions)
        print(
            f"License policy: {len(decisions)} locked components, "
            f"{len(tools)} standalone tools, "
            f"{conditional} conditional decisions; {len(errors)} failures."
        )
        print(
            "Metadata gate only; not legal clearance or a release notice/source bundle."
        )
        return int(bool(errors))
    except (LicenseError, OSError, ValueError, KeyError) as exc:
        print(f"License check failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
