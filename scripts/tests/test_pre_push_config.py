"""Exercise native Lefthook push filtering without running application builds."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@unittest.skipUnless(shutil.which("lefthook"), "Lefthook is required")
class PrePushConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "repo"
        self.root.mkdir()
        self.log = Path(self.temp.name) / "checks"
        config = json.loads(
            subprocess.check_output(
                ["lefthook", "dump", "--format", "json"], cwd=ROOT, text=True
            )
        )
        hook = config["pre-push"]
        self.assertTrue(hook["piped"])
        self.assertFalse(hook.get("scripts"))
        commands = hook["commands"]
        self.order = sorted(commands, key=lambda name: commands[name]["priority"])
        self.assertEqual(self.order[-1], "e2e")
        self.assertIn("git status --porcelain", commands["e2e"]["run"])
        for name, command in commands.items():
            command["run"] = f"echo {name} >> '{self.log}'"
        (self.root / "lefthook.yml").write_text(
            json.dumps({"glob_matcher": config["glob_matcher"], "pre-push": hook})
        )
        self.git("init", "-b", "feature")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("remote", "add", "origin", str(Path(self.temp.name) / "remote"))
        self.git("config", "branch.feature.remote", "origin")
        self.git("config", "branch.feature.merge", "refs/heads/feature")
        self.commit("app.py")
        self.git("update-ref", "refs/remotes/origin/feature", "HEAD")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True)

    def commit(self, path):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("test\n")
        self.git("add", ".")
        self.git("-c", "core.hooksPath=/dev/null", "commit", "-m", "test")

    def run_hook(self):
        subprocess.run(
            ["lefthook", "run", "pre-push"],
            cwd=self.root,
            check=True,
            capture_output=True,
            text=True,
        )
        return self.log.read_text().splitlines()

    def test_docs_only_skip_e2e_but_keep_existing_gates(self):
        self.commit("docs/guide.txt")
        self.commit("README.mD")
        self.assertEqual(self.run_hook(), self.order[:-1])

    def test_mixed_push_runs_e2e_after_existing_gates(self):
        self.commit("docs/guide.md")
        self.commit("backend/api.py")
        self.assertEqual(self.run_hook(), self.order)


if __name__ == "__main__":
    unittest.main()
