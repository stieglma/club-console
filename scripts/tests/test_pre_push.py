"""Synthetic repositories exercise the complete outgoing-ref policy without pushes."""

import importlib.util
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "pre_push", Path(__file__).resolve().parents[1] / "pre_push.py"
)
assert SPEC and SPEC.loader
pre_push = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pre_push)
ZERO = "0" * 40


class PrePushTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.old = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, self.old)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Synthetic test")
        self.git("config", "user.email", "test@example.invalid")
        self.base = self.commit("app.py")
        self.git("update-ref", "refs/remotes/origin/main", self.base)
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")

    def git(self, *args):
        return subprocess.run(
            ["git", *args], check=True, capture_output=True, text=True
        ).stdout.strip()

    def commit(self, path):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(file.read_text() + "change\n" if file.exists() else "change\n")
        self.git("add", ".")
        self.git("commit", "-m", path)
        return self.git("rev-parse", "HEAD")

    def update(self, head=None, base=None, ref="main"):
        return (
            f"refs/heads/{ref} {head or self.git('rev-parse', 'HEAD')} "
            f"refs/heads/{ref} {base or self.base}\n"
        )

    def selected(self, updates=None, remote="origin"):
        return pre_push.select_e2e(updates or self.update(), remote)

    def test_docs_only_all_markdown_and_docs_directory(self):
        for path in ["docs/example.txt", "notes.MD", "backend/guide.md"]:
            self.commit(path)
        self.assertFalse(self.selected())

    def test_unknown_paths_and_markdown_configuration_are_code(self):
        for path in ["unknown", ".markdownlint-cli2.jsonc"]:
            self.commit(path)
            self.assertTrue(self.selected())

    def test_earlier_code_then_docs_and_reverted_code_still_select(self):
        self.commit("frontend/file.ts")
        self.git("rm", "frontend/file.ts")
        self.commit("docs/last.md")
        self.assertTrue(self.selected())

    def test_mixed_and_multiple_refs_select_once(self):
        head = self.commit("app.py")
        self.commit("docs/latest.md")
        # A docs-only outgoing range may have a different tip; code may not.
        docs = self.git("rev-parse", "HEAD")
        stream = (
            self.update()
            + self.update(ref="other")
            + self.update(head=docs, base=head, ref="docs")
        )
        self.assertTrue(self.selected(stream))
        with patch.object(pre_push.subprocess, "run") as run:
            pre_push.run_checks(True)
        self.assertEqual(
            [call.args[0] for call in run.call_args_list].count(["pnpm", "e2e"]), 1
        )
        self.assertEqual(len(run.call_args_list), 5)

    def test_docs_only_different_tip_is_allowed(self):
        docs = self.commit("notes.md")
        self.commit("app.py")
        self.assertFalse(self.selected(self.update(head=docs)))

    def test_new_branch_uses_destination_tracking_ancestry(self):
        self.commit("docs/readme.md")
        self.assertFalse(self.selected(self.update(base=ZERO)))
        self.commit("app.py")
        self.assertTrue(self.selected(self.update(base=ZERO)))

    def test_stale_topic_tracking_ref_cannot_hide_new_branch_code(self):
        code = self.commit("app.py")
        self.git("update-ref", "refs/remotes/origin/stale-topic", code)
        self.assertTrue(self.selected(self.update(base=ZERO)))

    def test_unknown_new_branch_base_or_missing_remote_object_is_conservative(self):
        self.commit("notes.md")
        self.assertTrue(self.selected(self.update(base=ZERO), remote="unknown"))
        self.assertTrue(self.selected(self.update(base="f" * 40)))

    def test_deletion_skips_and_force_rewind_selects_code(self):
        self.assertFalse(self.selected(self.update(head=ZERO)))
        later = self.commit("app.py")
        self.git("reset", "--hard", self.base)
        self.assertTrue(self.selected(self.update(base=later)))

    def test_another_code_tip_is_rejected_even_in_multiple_ref_push(self):
        other = self.commit("app.py")
        self.commit("app.py")
        with self.assertRaisesRegex(pre_push.PushRejected, "current HEAD"):
            self.selected(self.update() + self.update(head=other, ref="other"))

    def test_dirty_tracked_and_staged_files_are_rejected(self):
        self.commit("app.py")
        (self.root / "app.py").write_text("dirty")
        for staged in [False, True]:
            if staged:
                self.git("add", "app.py")
            with self.assertRaisesRegex(pre_push.PushRejected, "clean tracked"):
                self.selected()

    def test_untracked_application_files_rejected_but_ignored_and_docs_allowed(self):
        self.commit("app.py")
        (self.root / "scratch.ts").write_text("untracked")
        with self.assertRaisesRegex(pre_push.PushRejected, "untracked application"):
            self.selected()
        (self.root / "scratch.ts").unlink()
        (self.root / "notes.md").write_text("documentation")
        (self.root / ".git/info/exclude").write_text("ignored.ts\n")
        (self.root / "ignored.ts").write_text("ignored")
        self.assertTrue(self.selected())

    def test_revision_changed_during_gates_is_rejected(self):
        self.commit("app.py")
        updates = self.update()
        with (
            patch("sys.stdin", io.StringIO(updates)),
            patch("sys.argv", ["pre_push.py", "origin"]),
            patch.object(
                pre_push, "run_checks", side_effect=lambda _: self.commit("app.py")
            ),
            self.assertRaisesRegex(SystemExit, "current HEAD"),
        ):
            pre_push.main()

    def test_docs_skip_does_not_weaken_existing_gates(self):
        with patch.object(pre_push.subprocess, "run") as run:
            pre_push.run_checks(False)
        self.assertEqual(len(run.call_args_list), 4)
        self.assertIn(
            ["pnpm", "build:production"], [call.args[0] for call in run.call_args_list]
        )

    def test_empty_or_malformed_stream_is_rejected(self):
        for stream in ["", "refs/heads/main", "x invalid y invalid"]:
            with self.assertRaises(pre_push.PushRejected):
                pre_push.select_e2e(stream, "origin")

    @unittest.skipUnless(
        shutil.which("lefthook"), "Lefthook is required for stdin integration test"
    )
    def test_lefthook_use_stdin_delivers_all_updates_once_and_remote_argument(self):
        # Exercise the installed tool's stdin handling, not a network push and
        # not the repository's expensive gates. Both lines must survive capture.
        (self.root / "lefthook.yml").write_text(
            "min_version: 2.2.4\npre-push:\n  scripts:\n    verified-push:\n"
            "      use_stdin: true\n      runner: sh\n"
        )
        scripts = self.root / ".lefthook/pre-push"
        scripts.mkdir(parents=True)
        wrapper = (
            Path(__file__).resolve().parents[2] / ".lefthook/pre-push/verified-push"
        )
        (scripts / "verified-push").write_text(wrapper.read_text())
        (self.root / "scripts").mkdir()
        (self.root / "scripts/pre_push.py").write_text(
            "import sys\nfrom pathlib import Path\n"
            "Path('captured').write_text(sys.argv[1] + '\\n' + sys.stdin.read())\n"
        )
        updates = self.update() + self.update(ref="other")
        subprocess.run(
            ["lefthook", "run", "pre-push", "origin", "unused-url"],
            input=updates,
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertEqual((self.root / "captured").read_text(), "origin\n" + updates)


if __name__ == "__main__":
    unittest.main()
