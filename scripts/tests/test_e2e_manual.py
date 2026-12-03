"""Exercise the trusted workflow's inline resolver without API/network calls."""

import json
import os
import re
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/e2e-manual.yml"
RESOLVER = textwrap.dedent(
    WORKFLOW.read_text().split("python3 - <<'PY'\n", 1)[1].split("          PY\n", 1)[0]
)


class ManualE2EResolverTests(unittest.TestCase):
    def resolve(
        self,
        number="12",
        workflow_ref="refs/heads/main",
        sha=None,
        repository="owner/repo",
        head_present=True,
    ):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "output"
            summary = Path(directory) / "summary"
            environment = {
                "PR_NUMBER": number,
                "TARGET_REPOSITORY": "owner/repo",
                "WORKFLOW_REF": workflow_ref,
                "DEFAULT_BRANCH": "main",
                "GITHUB_OUTPUT": str(output),
                "GITHUB_STEP_SUMMARY": str(summary),
            }
            result = subprocess.CompletedProcess(
                [],
                0,
                stdout=json.dumps(
                    {
                        "head": {
                            "sha": sha if sha is not None else "a" * 40,
                            "repo": {"full_name": repository}
                            if repository is not None
                            else None,
                        }
                        if head_present
                        else None,
                    }
                ),
            )
            with (
                patch.dict(os.environ, environment),
                patch("subprocess.run", return_value=result) as api,
            ):
                try:
                    exec(compile(RESOLVER, str(WORKFLOW), "exec"), {})
                except SystemExit:
                    self.assertFalse(output.exists())
                    self.assertFalse(summary.exists())
                    # No checkout or other subprocess may run during resolution.
                    for call in api.call_args_list:
                        self.assertEqual(call.args[0][:2], ["gh", "api"])
                    raise
            return output.read_text(), summary.read_text(), api.call_args_list

    def test_explicit_automatic_and_manual_provisioning_stays_aligned(self):
        automatic = (WORKFLOW.parent / "ci.yml").read_text().split("  e2e:\n", 1)[1]
        automatic = automatic.split("  required:\n", 1)[0]
        manual = WORKFLOW.read_text().split("  e2e:\n", 1)[1]
        marker = "      - uses: astral-sh/setup-uv@"
        self.assertEqual(
            automatic[automatic.index(marker) :].strip(),
            manual[manual.index(marker) :].strip(),
        )
        self.assertIn("needs.resolve.outputs.sha", manual)
        self.assertIn('test "$(git rev-parse HEAD)" = "$TESTED_SHA"', manual)
        self.assertIn("persist-credentials: false", manual)
        self.assertNotIn("id-token:", manual)
        self.assertNotIn("secrets:", manual)

    def test_trusted_execution_uses_standard_pinned_setup(self):
        manual = WORKFLOW.read_text().split("  e2e:\n", 1)[1]
        self.assertIn("uses: pnpm/setup@v3.2.0", manual)
        self.assertIn('version: "12.23.0"', manual)
        self.assertIn("runtime: node@26.13.1", manual)
        self.assertIn("require-lockfile: true", manual)
        self.assertIn("install: true", manual)
        self.assertIn("cache: true", manual)
        self.assertIn("enable-cache: true", manual)
        self.assertNotIn("nodejs.org/dist/", manual)
        self.assertNotIn("registry.npmjs.org/", manual)

    def test_automatic_gate_and_aggregate_use_the_same_trust_boundary(self):
        automatic = (WORKFLOW.parent / "ci.yml").read_text()
        guard = (
            "github.event_name == 'push' || "
            "github.event.pull_request.head.repo.full_name == github.repository"
        )
        job = automatic.split("  e2e:\n", 1)[1].split("    name:", 1)[0]
        normalized = " ".join(job.split()).replace("( ", "(")
        self.assertIn(guard, normalized)
        self.assertIn("needs.changes.outputs.e2e == 'true' &&", normalized)
        self.assertIn("E2E_TRUSTED: ${{ " + guard + " }}", automatic)
        resolver = WORKFLOW.read_text().split("  e2e:\n", 1)[0]
        self.assertNotIn("uses: actions/checkout@", resolver)
        manual = WORKFLOW.read_text().split("  e2e:\n", 1)[1]
        self.assertIn("needs: resolve", manual)
        self.assertIn("repository: ${{ github.repository }}", manual)

    def test_fresh_frontend_installs_explicitly_deny_unneeded_scripts(self):
        policy = (WORKFLOW.parents[2] / "frontend/pnpm-workspace.yaml").read_text()
        for package in ["cpu-features", "protobufjs", "ssh2"]:
            self.assertIn(f"  {package}:\n    build: false\n", policy)
        self.assertIn("minimumReleaseAge: 20160\n", policy)
        self.assertIn("minimumReleaseAgeStrict: true\n", policy)
        self.assertNotIn("ignoreScripts:", policy)
        self.assertIn("strictDepBuilds: true\n", policy)
        self.assertNotIn("strictDepBuilds: false", policy)

    def test_uv_cache_keys_are_relative_to_the_backend_working_directory(self):
        for workflow in [WORKFLOW, WORKFLOW.parent / "ci.yml"]:
            with self.subTest(workflow=workflow.name):
                setups = re.findall(
                    r"uses: astral-sh/setup-uv@[^\n]+\n(.*?)(?=      -|\Z)",
                    workflow.read_text(),
                    re.DOTALL,
                )
                self.assertTrue(setups)
                for setup in setups:
                    self.assertIn("working-directory: backend", setup)
                    self.assertIn("cache-dependency-glob: uv.lock", setup)
                    self.assertNotIn("cache-dependency-glob: backend/", setup)

    def test_same_repository_head_is_resolved_once_to_immutable_sha_and_reported(self):
        output, summary, calls = self.resolve()
        self.assertIn("sha=" + "a" * 40, output)
        self.assertIn("repository=owner/repo", output)
        self.assertIn("number=12", output)
        self.assertIn("PR #12", summary)
        self.assertIn("a" * 40, summary)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].args[0], ["gh", "api", "repos/owner/repo/pulls/12"])

    def test_fork_missing_and_lookalike_repositories_are_rejected_before_outputs(self):
        for args in [
            {"repository": "contributor/fork"},
            {"repository": "owner/repo-fork"},
            {"repository": "OWNER/repo"},
            {"repository": None},
            {"head_present": False},
        ]:
            with (
                self.subTest(args=args),
                self.assertRaisesRegex(
                    SystemExit, "Only same-repository PR heads are trusted"
                ),
            ):
                self.resolve(**args)

    def test_untrusted_dispatch_ref_and_invalid_numbers_are_rejected(self):
        for args in [
            {"workflow_ref": "refs/heads/untrusted"},
            {"number": "12; echo unsafe"},
            {"number": "0"},
            {"number": "12\nrepository=evil/repo"},
        ]:
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.resolve(**args)

    def test_invalid_sha_or_repository_cannot_inject_outputs(self):
        for args in [
            {"sha": "main"},
            {"sha": "a" * 40 + "\nnumber=99"},
            {"repository": "owner/repo\nsha=main"},
            {"repository": ""},
        ]:
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.resolve(**args)


if __name__ == "__main__":
    unittest.main()
