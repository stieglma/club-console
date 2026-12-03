"""Keep the PR browser setup simple and dependency review explicit."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/ci.yml"


class E2ECISetupTests(unittest.TestCase):
    def test_browser_job_uses_normal_pr_revision_and_standard_setup(self):
        job = WORKFLOW.read_text().split("  e2e:\n", 1)[1].split("  required:\n", 1)[0]
        self.assertIn("if: needs.changes.outputs.e2e == 'true'", job)
        self.assertNotIn("          ref:", job)
        self.assertNotIn("          repository:", job)
        self.assertNotIn("TESTED_SHA", job)
        self.assertIn("persist-credentials: false", job)
        self.assertIn("uses: pnpm/setup@v3.2.0", job)
        self.assertIn('version: "12.23.0"', job)
        self.assertIn("runtime: node@26.13.1", job)
        self.assertIn("require-lockfile: true", job)
        self.assertIn("install: true", job)
        self.assertIn("run: pnpm e2e", job)
        self.assertNotIn("nodejs.org/dist/", job)
        self.assertNotIn("needs.resolve", job)
        self.assertFalse((WORKFLOW.parent / "e2e-manual.yml").exists())

    def test_varlock_uses_package_manager_and_existing_action(self):
        workflow = WORKFLOW.read_text()
        self.assertEqual(workflow.count("name: Expose locked Varlock CLI"), 2)
        manifest = (ROOT / "frontend/package.json").read_text()
        self.assertIn('"varlock": "1.25.0"', manifest)
        self.assertNotIn("npm install --global", workflow)
        self.assertEqual(workflow.count("uses: dmno-dev/varlock-action@v1.0.5"), 2)
        self.assertNotIn("varlock-linux-x64.tar.gz", workflow)
        self.assertNotIn("sha256sum", workflow)
        self.assertIn(
            "  varlock:\n    skills: false\n",
            (ROOT / "frontend/pnpm-workspace.yaml").read_text(),
        )

    def test_fresh_frontend_installs_explicitly_deny_unneeded_scripts(self):
        policy = (ROOT / "frontend/pnpm-workspace.yaml").read_text()
        for package in ["cpu-features", "protobufjs", "ssh2"]:
            self.assertIn(f"  {package}:\n    build: false\n", policy)
        self.assertIn("minimumReleaseAge: 20160\n", policy)
        self.assertIn("minimumReleaseAgeStrict: true\n", policy)
        self.assertIn("strictDepBuilds: true\n", policy)
        self.assertNotIn("ignoreScripts:", policy)
        self.assertNotIn("strictDepBuilds: false", policy)

    def test_uv_cache_keys_are_relative_to_backend_working_directory(self):
        setups = re.findall(
            r"uses: astral-sh/setup-uv@[^\n]+\n(.*?)(?=      -|\Z)",
            WORKFLOW.read_text(),
            re.DOTALL,
        )
        self.assertTrue(setups)
        for setup in setups:
            self.assertIn("working-directory: backend", setup)
            self.assertIn("cache-dependency-glob: uv.lock", setup)
            self.assertNotIn("cache-dependency-glob: backend/", setup)


if __name__ == "__main__":
    unittest.main()
