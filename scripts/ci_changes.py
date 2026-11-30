"""Select CI jobs from the full PR diff or pushed commit range (no API file limits)."""

import json
import os
import subprocess
from pathlib import Path


def classify(paths: list[str]) -> dict[str, bool]:
    shared = any(
        path
        in {
            ".github/workflows/ci.yml",
            "scripts/ci_changes.py",
            "scripts/check_licenses.py",
            "scripts/build_license_notices.py",
            "scripts/license_sbom.py",
            ".github/license-policy.json",
            ".github/syft.yml",
        }
        or path.startswith(("scripts/tests/", ".github/actions/"))
        for path in paths
    )
    backend = shared or any(path.startswith("backend/") for path in paths)
    frontend = shared or any(path.startswith(("frontend/", "api/")) for path in paths)
    workflows = any(
        path.startswith((".github/workflows/", ".github/actions/"))
        or path
        in {
            "scripts/ci_changes.py",
            "zizmor.yml",
            "zizmor.yaml",
            ".github/zizmor.yml",
            ".github/zizmor.yaml",
        }
        or path.startswith("scripts/tests/")
        for path in paths
    )
    markdown = shared or any(
        path.lower().endswith(".md") or path == ".markdownlint-cli2.jsonc"
        for path in paths
    )
    return {
        "markdown": markdown,
        "backend": backend,
        "frontend": frontend,
        "contract": backend or frontend,
        "actions": workflows,
        "zizmor": workflows,
    }


def changed_paths(event: dict, event_name: str) -> list[str] | None:
    if event_name == "pull_request":
        base = event["pull_request"]["base"]["sha"]
        head = event["pull_request"]["head"]["sha"]
        revision_range = f"{base}...{head}"
    elif event_name == "push" and event.get("before", "").strip("0"):
        if event.get("forced", False):
            # The replaced commit may be unreachable in a fresh checkout.
            # Select every check rather than depend on rewritten history.
            return None
        revision_range = f"{event['before']}..{event['after']}"
    else:
        return None  # Manual runs and initial pushes run everything.
    result = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", revision_range, "--"],
        check=True,
        capture_output=True,
    )
    # --no-renames includes both old and new paths when files move between components.
    return result.stdout.decode("utf-8", errors="surrogateescape").split("\0")[:-1]


def main() -> None:
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    paths = changed_paths(event, os.environ["GITHUB_EVENT_NAME"])
    selected = (
        dict.fromkeys(
            ["backend", "frontend", "contract", "markdown", "actions", "zizmor"], True
        )
        if paths is None
        else classify(paths)
    )
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
        for name, enabled in selected.items():
            output.write(f"{name}={str(enabled).lower()}\n")
    print(json.dumps(selected, sort_keys=True))


if __name__ == "__main__":
    main()
