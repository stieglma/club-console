"""Bundle original license/notice files from installed, policy-checked dependencies.

This delivers notices, not corresponding source or legal clearance. Run with the
backend's frozen environment. Supported component build tasks invoke this script.
"""

import argparse
import importlib.metadata
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path, PurePath

import check_licenses as licenses
import license_sbom

ROOT = licenses.ROOT
OUTPUTS = {
    "backend": ROOT / "backend/src/club_console_backend/_third_party_notices",
    "frontend": ROOT / "frontend/public/third-party",
}
NOTICE_NAMES = (
    "license",
    "licence",
    "copying",
    "notice",
    "copyright",
    "authors",
    "attribution",
    "thirdpartynotice",
    "thirdpartylicense",
    "third-party-notice",
    "third-party-license",
    "third_party_notice",
    "third_party_license",
)
HEADER = """Club Console — third-party notices

Club Console is licensed under PolyForm Noncommercial 1.0.0:
https://polyformproject.org/licenses/noncommercial/1.0.0
Its full terms are included separately in CLUB_CONSOLE_LICENSE.txt.
Club Console's own license does not replace the licenses of these components.
This bundle preserves original files from installed dependency artifacts.
The inventory is conservative: listed dependencies are not necessarily embedded
in the application. These notices are not a complete native-library inventory,
source-code offer, or certification of compliance. Source delivery, library
replacement rights and other obligations remain separately applicable.

"""


def run_json(command: list[str], directory: Path) -> dict:
    result = subprocess.run(command, cwd=directory, check=True, capture_output=True)
    return json.loads(result.stdout)


def installed_path(
    distribution: importlib.metadata.Distribution, relative: str | PurePath
) -> Path:
    located = distribution.locate_file(relative)
    if not isinstance(located, Path):
        raise licenses.LicenseError(
            "Notice generation requires filesystem-installed distributions"
        )
    return located


def backend_packages(scope: str) -> list[tuple[str, Path, list[Path]]]:
    command = ["uv", "tree", "--locked", "--format", "json"]
    command += ["--no-dev"] if scope == "production" else ["--all-groups"]
    tree = run_json(command, ROOT / "backend")
    if tree.get("schema", {}).get("version") != "preview":
        raise licenses.LicenseError("Unsupported uv tree JSON schema")
    packages: dict[str, tuple[str, Path, list[Path]]] = {}
    for entry in tree["resolution"].values():
        if entry.get("kind") != "package" or entry["name"] == "club-console-backend":
            continue
        name, version = entry["name"], entry["version"]
        distribution = importlib.metadata.distribution(name)
        if distribution.version != version:
            raise licenses.LicenseError(
                f"Installed Python version differs from lock: {name}"
            )
        root = installed_path(distribution, ".").resolve()
        files = []
        for file in distribution.files or []:
            if not any(part.endswith(".dist-info") for part in file.parts):
                continue
            if "licenses" in file.parts or file.name.lower().startswith(NOTICE_NAMES):
                files.append(installed_path(distribution, file))
        key = f"pypi:{name}@{version}"
        packages[key] = (key, root, files)
    return [packages[key] for key in sorted(packages)]


def frontend_packages(scope: str) -> list[tuple[str, Path, list[Path]]]:
    command = ["pnpm", "licenses", "list", "--json"]
    if scope == "production":
        command.append("--prod")
    inventory = run_json(command, ROOT / "frontend")
    packages: dict[str, tuple[str, Path, list[Path]]] = {}
    for rows in inventory.values():
        for item in rows:
            for path in item["paths"]:
                root = Path(path).resolve()
                metadata = json.loads((root / "package.json").read_text())
                if (
                    metadata["name"] != item["name"]
                    or metadata["version"] not in item["versions"]
                ):
                    raise licenses.LicenseError(
                        f"Installed npm metadata mismatch: {item['name']}"
                    )
                key = f"npm:{metadata['name']}@{metadata['version']}"
                files = [
                    file
                    for file in root.rglob("*")
                    if file.is_file()
                    and file.name.lower().startswith(NOTICE_NAMES)
                    and "node_modules" not in file.relative_to(root).parts
                ]
                candidate = (key, root, files)
                if key in packages and file_contents(
                    packages[key][1], packages[key][2]
                ) != file_contents(root, files):
                    raise licenses.LicenseError(
                        f"Conflicting installed notice files: {key}"
                    )
                packages[key] = candidate
    return [packages[key] for key in sorted(packages)]


def file_contents(root: Path, files: list[Path]) -> dict[str, bytes]:
    contents = {}
    for path in sorted(files):
        if not path.resolve().is_relative_to(root.resolve()):
            raise licenses.LicenseError(f"Notice file escapes package root: {path}")
        relative_path = path.relative_to(root)
        if ".." in relative_path.parts:
            raise licenses.LicenseError(f"Noncanonical notice path: {path}")
        relative = relative_path.as_posix()
        contents[relative] = path.read_bytes()
    if not contents or not any(
        name.rsplit("/", 1)[-1].lower().startswith(("license", "licence", "copying"))
        and raw.strip()
        for name, raw in contents.items()
    ):
        raise licenses.LicenseError(
            f"No nonempty original license file found in {root}"
        )
    return contents


def bundle(components: list[dict], document: dict) -> dict[str, bytes]:
    if not components:
        raise licenses.LicenseError("Refusing to emit an empty notice bundle")
    output: dict[str, bytes] = {}
    manifest = []
    sections = [HEADER]
    for component in components:
        key = component["bom-ref"]
        declaration = license_sbom.expression(component)
        source = component["externalReferences"][0]["url"]
        originals = license_sbom.evidence_files(component)
        if not originals or not any(
            not name.startswith("supplemental/") for name in originals
        ):
            raise licenses.LicenseError(
                f"No original license/notice files in SBOM: {key}"
            )
        directory = (
            re.sub(r"[^a-zA-Z0-9_.-]", "-", key)
            + "-"
            + licenses.digest(key.encode())[:8]
        )
        records = []
        sections.append(
            f"\n{'=' * 72}\n{key}\nDeclared license: {declaration}\n"
            f"Upstream metadata: {source}\n"
        )
        for relative, raw in originals.items():
            if Path(relative).is_absolute() or ".." in Path(relative).parts:
                raise licenses.LicenseError("Unsafe original notice path in SBOM")
            # Serve third-party files as plain text, never as active HTML/JS or
            # project-authored Markdown. Preserve original paths in the manifest.
            destination = f"files/{directory}/{relative}.txt"
            output[destination] = raw
            records.append(
                {
                    "path": destination,
                    "original_path": relative,
                    "sha256": licenses.digest(raw),
                }
            )
            sections.append(
                f"\n--- {relative} ---\n" + raw.decode("utf-8", errors="replace") + "\n"
            )
        manifest.append(
            {
                "id": key,
                "expression": declaration,
                "evidence": source,
                "files": records,
            }
        )
    project_license = license_sbom.project_license(document)
    output["sbom.cdx.json"] = (
        json.dumps(license_sbom.subset(document, components), indent=2) + "\n"
    ).encode()
    output["CLUB_CONSOLE_LICENSE.txt"] = project_license
    output["manifest.json"] = (
        json.dumps(
            {
                "schema": 1,
                "generator": "club-console-notices",
                "packages": manifest,
                "project_license": {
                    "path": "CLUB_CONSOLE_LICENSE.txt",
                    "sha256": licenses.digest(project_license),
                },
            },
            indent=2,
        )
        + "\n"
    ).encode()
    output["THIRD_PARTY_NOTICES.txt"] = "".join(sections).encode()
    return output


def write_bundle(output: Path, contents: dict[str, bytes]) -> None:
    if output.is_symlink():
        raise licenses.LicenseError("Refusing to replace a symlink notice directory")
    if output.exists():
        manifest = output / "manifest.json"
        if (
            not manifest.is_file()
            or json.loads(manifest.read_text()).get("generator")
            != "club-console-notices"
        ):
            raise licenses.LicenseError(
                "Refusing to replace a directory not owned by the notice generator"
            )
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        stage = Path(directory) / "notices"
        stage.mkdir()
        for name, raw in contents.items():
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        if output.exists():
            shutil.rmtree(output)
        stage.rename(output)


def verify_directory(contents: dict[str, bytes], directory: Path) -> None:
    for name, raw in contents.items():
        if (directory / name).read_bytes() != raw:
            raise licenses.LicenseError(f"Built notice mismatch: {name}")


def verify_archives(contents: dict[str, bytes], wheel: Path, source: Path) -> None:
    prefix = "club_console_backend/_third_party_notices/"
    with zipfile.ZipFile(wheel) as archive:
        for name, raw in contents.items():
            if archive.read(prefix + name) != raw:
                raise licenses.LicenseError(f"Wheel notice mismatch: {name}")
    with tarfile.open(source, "r:gz") as archive:
        for name, raw in contents.items():
            matches = [
                entry
                for entry in archive.getmembers()
                if entry.name.endswith("/src/" + prefix + name)
            ]
            if len(matches) != 1:
                raise licenses.LicenseError(f"Source archive notice missing: {name}")
            stream = archive.extractfile(matches[0])
            if stream is None or stream.read() != raw:
                raise licenses.LicenseError(f"Source archive notice mismatch: {name}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("component", choices=OUTPUTS)
    parser.add_argument("--scope", choices=("production", "all"), default="production")
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--verify-packages",
        action="store_true",
        help="Check the backend wheel and sdist contain every generated notice",
    )
    parser.add_argument(
        "--verify-build",
        action="store_true",
        help="Check the frontend dist directory contains every generated notice",
    )
    args = parser.parse_args()
    try:
        if args.scope == "all" and not args.output:
            raise licenses.LicenseError(
                "--scope all requires --output; do not ship development-tool notices "
                "as the production inventory"
            )
        if args.verify_packages and args.component != "backend":
            raise licenses.LicenseError(
                "--verify-packages only supports backend archives"
            )
        if args.verify_build and args.component != "frontend":
            raise licenses.LicenseError("--verify-build only supports frontend output")
        policy = json.loads(licenses.POLICY.read_text())
        document = licenses.load_sbom()
        errors, _ = licenses.validate_sbom(ROOT, document, policy)
        if errors:
            raise licenses.LicenseError("License policy failed: " + "; ".join(errors))
        licenses.check_tools(ROOT, policy)
        packages = (
            backend_packages if args.component == "backend" else frontend_packages
        )(args.scope)
        by_id = {
            component["bom-ref"]: component for component in document["components"]
        }
        selected = []
        for key, root, files in packages:
            if key not in by_id:
                raise licenses.LicenseError(
                    f"Installed artifact missing from SBOM: {key}"
                )
            originals = file_contents(root, files) if files else {}
            fallback = policy.get("notice_fallbacks", {}).get(key)
            if not files and fallback:
                raw = (ROOT / fallback["path"]).read_bytes()
                if licenses.digest(raw) != fallback["sha256"]:
                    raise licenses.LicenseError(
                        f"Reviewed notice fallback changed: {key}"
                    )
                originals = {"LICENSE (reviewed upstream fallback)": raw}
            stored = {
                name: raw
                for name, raw in license_sbom.evidence_files(by_id[key]).items()
                if not name.startswith("supplemental/")
            }
            if stored != originals:
                raise licenses.LicenseError(
                    f"Installed license/notice files differ from SBOM: {key}"
                )
            selected.append(by_id[key])
        contents = bundle(selected, document)
        if args.verify_packages:
            project = licenses.tomllib.loads(
                (ROOT / "backend/pyproject.toml").read_text()
            )["project"]
            base = ROOT / "backend/dist" / f"club_console_backend-{project['version']}"
            verify_archives(
                contents,
                Path(str(base) + "-py3-none-any.whl"),
                Path(str(base) + ".tar.gz"),
            )
        elif args.verify_build:
            verify_directory(contents, ROOT / "frontend/dist/third-party")
        else:
            write_bundle(args.output or OUTPUTS[args.component], contents)
        verified = args.verify_packages or args.verify_build
        print(
            f"{args.component}: {'verified packaged' if verified else 'generated'} "
            f"notices for {len(packages)} installed dependency artifacts."
        )
        return 0
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"Notice generation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
