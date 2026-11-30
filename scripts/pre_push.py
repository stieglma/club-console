"""Read all pre-push updates once and gate the exact working revision."""

import re
import subprocess
import sys
from pathlib import Path


class PushRejected(RuntimeError):
    pass


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], check=True, capture_output=True
    ).stdout.decode("utf-8", errors="surrogateescape")


def docs_only(path: str) -> bool:
    return path.startswith("docs/") or path.lower().endswith(".md")


def outgoing_paths(local: str, remote_sha: str, remote: str) -> list[str] | None:
    if remote_sha.strip("0"):
        try:
            # Include every outgoing commit, not just HEAD or the net diff. The
            # extra diff also covers forced rewinds with no new commits.
            commits = git("rev-list", f"{remote_sha}..{local}").splitlines()
            paths = git(
                "diff", "--name-only", "--no-renames", "-z", remote_sha, local, "--"
            ).split("\0")[:-1]
        except subprocess.CalledProcessError:
            return None  # Remote object missing: conservative selection.
    else:
        # Only use tracking ancestry for the actual destination remote. Never
        # infer safety from unrelated remotes or the latest local commit.
        if not remote:
            return None
        try:
            base = git("symbolic-ref", f"refs/remotes/{remote}/HEAD").strip()
            if not base.startswith(f"refs/remotes/{remote}/"):
                return None
            commits = git("rev-list", f"{base}..{local}").splitlines()
        except subprocess.CalledProcessError:
            return None
        # Do not exclude every tracking ref: a stale/deleted topic branch could
        # otherwise hide all of the new branch's outgoing application commits.
        paths = []
    for commit in commits:
        paths.extend(
            git(
                "diff-tree",
                "--root",
                "-m",
                "--no-commit-id",
                "--name-only",
                "--no-renames",
                "-r",
                "-z",
                commit,
                "--",
            ).split("\0")[:-1]
        )
    return paths


def select_e2e(updates: str, remote: str) -> bool:
    lines = updates.splitlines()
    if not lines:
        raise PushRejected(
            "Missing Git pre-push ref updates on stdin; "
            "run git push with the installed hook."
        )
    head = git("rev-parse", "HEAD").strip()
    selected = False
    for line in lines:
        fields = line.split()
        if len(fields) != 4:
            raise PushRejected("Malformed Git pre-push ref update.")
        local_ref, local_sha, _, remote_sha = fields
        if not all(
            re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", sha)
            for sha in [local_sha, remote_sha]
        ):
            raise PushRejected("Invalid object ID in Git pre-push update.")
        if not local_sha.strip("0"):
            continue  # Deleting a ref does not execute its old code.
        paths = outgoing_paths(local_sha, remote_sha, remote)
        if paths is not None and all(docs_only(path) for path in paths):
            continue
        tip = git("rev-parse", f"{local_sha}^{{commit}}").strip()
        if tip != head:
            raise PushRejected(
                f"Code ref {local_ref} does not point to current HEAD. "
                "Check out that tip and push it separately; "
                "E2E tests only this checkout."
            )
        selected = True
    if selected:
        if git("status", "--porcelain", "--untracked-files=no"):
            raise PushRejected(
                "Selected E2E push requires clean tracked files, including the index. "
                "Commit or stash changes first."
            )
        untracked = git("ls-files", "--others", "--exclude-standard", "-z").split("\0")[
            :-1
        ]
        if any(not docs_only(path) for path in untracked):
            raise PushRejected(
                "Selected E2E push has non-ignored untracked application files. "
                "Commit, remove or move them outside the checkout."
            )
    return selected


def run_checks(selected: bool) -> None:
    root = Path(__file__).resolve().parents[1]
    # Deliberately serial: API generation and frontend dist/notice assembly must
    # not race each other or the E2E production assembly. Keep independent gates.
    commands = [
        (root, ["gh", "actions-lock", "--verify", "--fail-on-warning"]),
        (root / "backend", ["uv", "run", "--locked", "poe", "check-integration"]),
        (root / "frontend", ["pnpm", "api:check"]),
        (root / "frontend", ["pnpm", "build:production"]),
    ]
    if selected:
        commands.append((root / "frontend", ["pnpm", "e2e"]))
    else:
        print(
            "E2E not selected: outgoing updates contain "
            "only documentation or deletions.",
            flush=True,
        )
    for cwd, command in commands:
        subprocess.run(command, cwd=cwd, check=True)


def main() -> None:
    updates = sys.stdin.read()  # Sole stdin consumer, via Lefthook use_stdin.
    try:
        remote = sys.argv[1] if len(sys.argv) > 1 else ""
        selected = select_e2e(updates, remote)
        run_checks(selected)
        if selected:
            # Refuse a revision/working-tree change during a long check as well.
            select_e2e(updates, remote)
    except (PushRejected, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Pre-push rejected: {error}") from error


if __name__ == "__main__":
    main()
