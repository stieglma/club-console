"""Exercise the trusted workflow's inline resolver without API/network calls."""

import json
import os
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
        repository="contributor/fork",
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
                            "repo": {"full_name": repository},
                        },
                    }
                ),
            )
            with (
                patch.dict(os.environ, environment),
                patch("subprocess.run", return_value=result) as api,
            ):
                exec(compile(RESOLVER, str(WORKFLOW), "exec"), {})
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

    def test_fork_head_is_resolved_once_to_immutable_sha_and_reported(self):
        output, summary, calls = self.resolve()
        self.assertIn("sha=" + "a" * 40, output)
        self.assertIn("repository=contributor/fork", output)
        self.assertIn("number=12", output)
        self.assertIn("PR #12", summary)
        self.assertIn("a" * 40, summary)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].args[0], ["gh", "api", "repos/owner/repo/pulls/12"])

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
