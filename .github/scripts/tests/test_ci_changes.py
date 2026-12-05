"""Run with python3 -m unittest discover -s .github/scripts/tests."""

import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "ci_changes", Path(__file__).resolve().parents[1] / "ci_changes.py"
)
assert SPEC is not None and SPEC.loader is not None
ci_changes = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ci_changes)


class ChangeSelectionTests(unittest.TestCase):
    def test_docs_skip_expensive_jobs(self):
        for path in [
            "docs/README.md",
            "docs/development.md",
            "backend/notes.MD",
            "AGENTS.md",
            ".markdownlint-cli2.jsonc",
        ]:
            with self.subTest(path=path):
                result = ci_changes.classify([path])
                self.assertTrue(result["markdown"])
                if not path.startswith("backend/"):
                    self.assertFalse(result["backend"])
                    self.assertFalse(result["frontend"])
                    self.assertFalse(result["contract"])

    def test_application_only_changes_skip_markdown(self):
        for path in [
            "backend/src/api.py",
            "frontend/src/App.tsx",
            "frontend/openapi-ts.config.ts",
        ]:
            with self.subTest(path=path):
                self.assertFalse(ci_changes.classify([path])["markdown"])

    def test_deleted_or_renamed_markdown_selects_lint(self):
        # changed_paths includes deleted paths and both sides of a rename.
        for paths in [["docs/removed.md"], ["docs/old.md", "notes.txt"]]:
            with self.subTest(paths=paths):
                self.assertTrue(ci_changes.classify(paths)["markdown"])

    def test_backend_also_checks_contract(self):
        for path in [
            "backend/src/api.py",
            "backend/scripts/export_openapi.py",
            "backend/pyproject.toml",
            "backend/uv.lock",
        ]:
            with self.subTest(path=path):
                result = ci_changes.classify([path])
                self.assertTrue(result["backend"])
                self.assertTrue(result["contract"])
                self.assertFalse(result["frontend"])

    def test_frontend_and_contract_changes(self):
        for path in [
            "frontend/tests/App.test.tsx",
            "frontend/openapi-ts.config.ts",
            "frontend/scripts/api-contract.mjs",
            "frontend/package.json",
            "frontend/pnpm-lock.yaml",
        ]:
            with self.subTest(path=path):
                result = ci_changes.classify([path])
                self.assertTrue(result["frontend"])
                self.assertTrue(result["contract"])
                self.assertFalse(result["backend"])

    def test_ci_changes_run_everything(self):
        for path in [".github/workflows/ci.yml", ".github/scripts/ci_changes.py"]:
            self.assertTrue(all(ci_changes.classify([path]).values()))

    def test_license_pipeline_changes_rebuild_both_artifact_types(self):
        for path in [
            "scripts/check_licenses.py",
            "scripts/build_license_notices.py",
            "scripts/license_sbom.py",
            ".github/license-policy.json",
            ".github/syft.yml",
        ]:
            with self.subTest(path=path):
                selected = ci_changes.classify([path])
                self.assertTrue(selected["backend"])
                self.assertTrue(selected["frontend"])
                self.assertTrue(selected["contract"])

    def test_security_workflow_does_not_build_applications(self):
        result = ci_changes.classify([".github/workflows/security.yml"])
        self.assertTrue(result["actions"])
        self.assertTrue(result["zizmor"])
        self.assertFalse(result["backend"])
        self.assertFalse(result["frontend"])

    def test_action_lock_changes_only_select_workflow_checks(self):
        result = ci_changes.classify([".github/workflows/actions.lock"])
        self.assertTrue(result["actions"])
        self.assertTrue(result["zizmor"])
        self.assertFalse(result["backend"])
        self.assertFalse(result["frontend"])

    def test_local_action_changes_run_everything(self):
        self.assertTrue(
            all(ci_changes.classify([".github/actions/setup/action.yml"]).values())
        )

    def test_e2e_infrastructure_selects_browser_suite(self):
        for path in [
            "frontend/e2e/echo.spec.ts",
            "frontend/e2e/fixtures/example.ts",
            "frontend/playwright.config.ts",
            "frontend/scripts/e2e.mjs",
            "frontend/scripts/e2e-lifecycle.mjs",
            "frontend/package.json",
            "frontend/pnpm-lock.yaml",
            "frontend/pnpm-workspace.yaml",
            "backend/pyproject.toml",
            "backend/uv.lock",
            "lefthook.yml",
            ".github/scripts/ci_required.py",
            ".github/scripts/tests/test_ci_required.py",
            ".github/scripts/tests/test_ci_changes.py",
        ]:
            with self.subTest(path=path):
                self.assertTrue(ci_changes.classify([path])["e2e"])

    def test_ordinary_application_and_docs_changes_do_not_select_e2e(self):
        for path in [
            "frontend/src/App.tsx",
            "backend/src/api.py",
            "api/openapi.json",
            "frontend/tests/App.test.tsx",
            "docs/development.md",
            "scripts/tests/test_check_licenses.py",
        ]:
            with self.subTest(path=path):
                self.assertFalse(ci_changes.classify([path])["e2e"])

    def test_manual_and_initial_push_run_everything(self):
        self.assertIsNone(ci_changes.changed_paths({}, "workflow_dispatch"))
        self.assertIsNone(ci_changes.changed_paths({"before": "0" * 40}, "push"))

    def test_forced_push_does_not_require_the_replaced_commit(self):
        with patch.object(ci_changes.subprocess, "run") as run:
            paths = ci_changes.changed_paths(
                {"before": "a" * 40, "after": "b" * 40, "forced": True}, "push"
            )
        self.assertIsNone(paths)
        run.assert_not_called()

    def test_forced_push_outputs_every_check(self):
        with tempfile.TemporaryDirectory() as directory:
            event = Path(directory) / "event.json"
            output = Path(directory) / "output"
            event.write_text(
                json.dumps(
                    {
                        "before": "a" * 40,
                        "after": "b" * 40,
                        "forced": True,
                    }
                )
            )
            with (
                patch.dict(
                    "os.environ",
                    {
                        "GITHUB_EVENT_PATH": str(event),
                        "GITHUB_EVENT_NAME": "push",
                        "GITHUB_OUTPUT": str(output),
                    },
                ),
                patch.object(ci_changes.subprocess, "run") as run,
            ):
                ci_changes.main()
            selected = dict(line.split("=") for line in output.read_text().splitlines())
        self.assertEqual(
            selected,
            dict.fromkeys(
                [
                    "backend",
                    "frontend",
                    "contract",
                    "markdown",
                    "actions",
                    "zizmor",
                    "e2e",
                ],
                "true",
            ),
        )
        run.assert_not_called()

    def test_git_diff_includes_deleted_and_added_paths(self):
        with tempfile.TemporaryDirectory() as directory:

            def git(*args):
                return (
                    subprocess.run(
                        ["git", "-C", directory, *args], check=True, capture_output=True
                    )
                    .stdout.decode()
                    .strip()
                )

            git("init")
            git("config", "user.email", "ci@example.invalid")
            git("config", "user.name", "CI test")
            root = Path(directory)
            (root / "backend").mkdir()
            (root / "backend/old.py").write_text("example\n")
            git("add", ".")
            git("commit", "-m", "base")
            base = git("rev-parse", "HEAD")
            (root / "frontend").mkdir()
            (root / "backend/old.py").rename(root / "frontend/new.ts")
            git("add", ".")
            git("commit", "-m", "move")
            head = git("rev-parse", "HEAD")
            original_run = subprocess.run

            def run_in_repo(command, **kwargs):
                return original_run(command, cwd=directory, **kwargs)

            with patch.object(ci_changes.subprocess, "run", side_effect=run_in_repo):
                event = {"pull_request": {"base": {"sha": base}, "head": {"sha": head}}}
                paths = ci_changes.changed_paths(event, "pull_request")
                pushed_paths = ci_changes.changed_paths(
                    {"before": base, "after": head}, "push"
                )
            self.assertCountEqual(paths, ["backend/old.py", "frontend/new.ts"])
            self.assertCountEqual(pushed_paths, paths)

    def test_diff_failure_is_not_treated_as_no_changes(self):
        with patch.object(
            ci_changes.subprocess,
            "run",
            side_effect=subprocess.CalledProcessError(1, "git"),
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                ci_changes.changed_paths(
                    {"before": "a" * 40, "after": "b" * 40}, "push"
                )


if __name__ == "__main__":
    unittest.main()
