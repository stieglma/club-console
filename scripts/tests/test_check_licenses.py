"""Offline policy/parser regression tests; no network or installed dependencies."""

import copy
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "check_licenses", Path(__file__).resolve().parents[1] / "check_licenses.py"
)
assert SPEC is not None and SPEC.loader is not None
licenses = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(licenses)


def package(expression="MIT", scope="production"):
    return {
        "id": "npm:example@1.0.0",
        "name": "example",
        "version": "1.0.0",
        "ecosystem": "npm",
        "scope": scope,
        "declared": expression,
        "evidence": "https://registry.npmjs.org/example/1.0.0",
        "evidence_sha256": licenses.digest(expression.encode()),
    }


def policy():
    return {
        "allowed": {"production": ["MIT"], "tooling": ["MIT"]},
        "declarations": {},
        "conditional": {},
    }


class ExpressionTests(unittest.TestCase):
    def test_permissive(self):
        self.assertTrue(licenses.allowed_expression("MIT", {"MIT"}))

    def test_unknown_and_copyleft_fail(self):
        for expression in (
            "",
            "UNKNOWN",
            "NOASSERTION",
            "GPL-3.0-only",
            "LicenseRef-custom",
        ):
            with self.subTest(expression=expression):
                try:
                    self.assertFalse(licenses.allowed_expression(expression, {"MIT"}))
                except licenses.LicenseError:
                    self.assertEqual(expression, "")

    def test_or_is_choice_and_and_requires_both(self):
        self.assertTrue(licenses.allowed_expression("GPL-3.0-only OR MIT", {"MIT"}))
        self.assertFalse(licenses.allowed_expression("MIT AND GPL-3.0-only", {"MIT"}))

    def test_precedence_and_parentheses(self):
        self.assertTrue(
            licenses.allowed_expression("MIT OR BSD-2-Clause AND UNKNOWN", {"MIT"})
        )
        self.assertFalse(
            licenses.allowed_expression("(MIT OR BSD-2-Clause) AND UNKNOWN", {"MIT"})
        )
        self.assertTrue(
            licenses.allowed_expression("(MIT AND MIT) OR UNKNOWN", {"MIT"})
        )

    def test_with_requires_exact_approval(self):
        expr = "Apache-2.0 WITH LLVM-exception"
        self.assertFalse(licenses.allowed_expression(expr, {"Apache-2.0"}))
        self.assertTrue(licenses.allowed_expression(expr, {expr}))

    def test_invalid_branch_is_not_short_circuited(self):
        for expression in (
            "MIT OR",
            "MIT AND",
            "MIT OR ()",
            "(MIT",
            "MIT)",
            "MIT MIT",
            "MIT WITH",
            "MIT WITH OR",
            "MIT OR AND MIT",
        ):
            with (
                self.subTest(expression=expression),
                self.assertRaises(licenses.LicenseError),
            ):
                licenses.allowed_expression(expression, {"MIT"})


class PolicyTests(unittest.TestCase):
    def test_production_and_tooling_have_separate_rules(self):
        rules = policy()
        rules["allowed"]["tooling"].append("MPL-2.0")
        self.assertTrue(licenses.evaluate([package("MPL-2.0")], rules)[0])
        self.assertFalse(licenses.evaluate([package("MPL-2.0", "tooling")], rules)[0])

    def test_override_is_bound_to_package_version_and_digest(self):
        item = package("Legacy MIT declaration")
        rules = policy()
        rules["declarations"][item["id"]] = {
            "sha256": item["evidence_sha256"],
            "expression": "MIT",
            "reason": "Reviewed text",
        }
        self.assertFalse(licenses.evaluate([item], rules)[0])
        item["evidence_sha256"] = "0" * 64
        self.assertTrue(licenses.evaluate([item], rules)[0])
        item["id"] = "npm:example@2.0.0"
        self.assertTrue(licenses.evaluate([item], rules)[0])

    def test_testcontainers_legacy_metadata_corrections_are_version_and_digest_bound(
        self,
    ):
        rules = json.loads(
            (
                Path(__file__).resolve().parents[2] / ".github/license-policy.json"
            ).read_text()
        )
        for name, version, expression in [
            ("ssh2", "1.17.0", "MIT"),
            ("buildcheck", "0.0.7", "MIT"),
            ("cpu-features", "0.0.10", "MIT AND Apache-2.0 AND BSD-2-Clause"),
        ]:
            with self.subTest(name=name):
                item = package("", "tooling")
                item.update(id=f"npm:{name}@{version}", name=name, version=version)
                correction = rules["declarations"][item["id"]]
                self.assertEqual(correction["expression"], expression)
                scoped = policy()
                scoped["allowed"] = rules["allowed"]
                scoped["declarations"][item["id"]] = correction
                self.assertFalse(licenses.evaluate([item], scoped)[0])
                item["evidence_sha256"] = licenses.digest(b"changed")
                self.assertTrue(licenses.evaluate([item], scoped)[0])
                item["evidence_sha256"] = licenses.digest(b"")
                item["id"] += ".1"
                self.assertTrue(licenses.evaluate([item], scoped)[0])

    def test_conditional_approval_requires_obligations_scope_and_matching_expression(
        self,
    ):
        item = package("MPL-2.0", "tooling")
        rules = policy()
        rules["conditional"][item["id"]] = {
            "expression": "MPL-2.0",
            "obligations": ["Preserve notices"],
            "release_approved": False,
        }
        self.assertFalse(licenses.evaluate([item], rules)[0])
        self.assertTrue(licenses.evaluate([item], rules, release=True)[0])
        item["scope"] = "production"
        self.assertTrue(licenses.evaluate([item], rules)[0])
        item["scope"] = "tooling"
        item["declared"] = "GPL-3.0-only"
        self.assertTrue(licenses.evaluate([item], rules)[0])
        item["declared"] = "MPL-2.0"
        rules["conditional"][item["id"]]["obligations"] = []
        self.assertTrue(licenses.evaluate([item], rules)[0])

    def test_compound_conditional_approval_still_requires_valid_syntax(self):
        item = package("MIT AND MPL-2.0", "tooling")
        rules = policy()
        approval = {
            "expression": item["declared"],
            "obligations": ["Reviewed combined terms"],
        }
        rules["conditional"][item["id"]] = approval
        self.assertFalse(licenses.evaluate([item], rules)[0])
        item["declared"] = "MIT OR"
        approval["expression"] = item["declared"]
        self.assertTrue(licenses.evaluate([item], rules)[0])

    def test_stale_approvals_fail(self):
        rules = policy()
        rules["conditional"]["removed@1"] = {}
        self.assertTrue(licenses.evaluate([package()], rules)[0])


class GraphTests(unittest.TestCase):
    def test_cycles_and_unresolved_dependencies(self):
        self.assertEqual(licenses.closure(["a"], {"a": ["b"], "b": ["a"]}), {"a", "b"})
        with self.assertRaises(licenses.LicenseError):
            licenses.closure(["missing"], {})

    def test_python_extras_markers_and_tooling(self):
        lock: dict = {
            "package": [
                {
                    "name": "club-console-backend",
                    "dependencies": [{"name": "driver", "extra": ["binary"]}],
                },
                {
                    "name": "driver",
                    "version": "1",
                    "source": {"registry": "https://pypi.org/simple"},
                    "dependencies": [
                        {"name": "windows", "marker": "sys_platform == 'win32'"}
                    ],
                    "optional-dependencies": {
                        "binary": [{"name": "native"}],
                        "unused": [{"name": "tool"}],
                    },
                },
                *[
                    {
                        "name": name,
                        "version": "1",
                        "source": {"registry": "https://pypi.org/simple"},
                    }
                    for name in ("windows", "native", "tool")
                ],
            ]
        }
        result = {p["name"]: p["scope"] for p in licenses.python_packages(lock)}
        self.assertEqual(
            result,
            {
                "driver": "production",
                "windows": "production",
                "native": "production",
                "tool": "tooling",
            },
        )
        lock["package"][-1] = {
            "name": "tool",
            "version": "1",
            "source": {"git": "https://example.com/tool"},
        }
        with self.assertRaises(licenses.LicenseError):
            licenses.python_packages(lock)

    def test_python_forked_versions_fail_closed(self):
        with self.assertRaises(licenses.LicenseError):
            licenses.python_packages({"package": [{"name": "x"}, {"name": "x"}]})

    def test_npm_multidocument_optional_platform_and_peer_snapshots(self):
        manager = {
            "lockfileVersion": "9.0",
            "packages": {"pnpm@1.0": {"resolution": {"integrity": "sha512-test"}}},
        }
        app = {
            "lockfileVersion": "9.0",
            "importers": {".": {"dependencies": {"app": {"version": "1.0(peer@2.0)"}}}},
            "packages": {
                k: {"resolution": {"integrity": "sha512-test"}}
                for k in ("app@1.0", "native@1.0", "tool@1.0")
            },
            "snapshots": {
                "app@1.0(peer@2.0)": {"optionalDependencies": {"native": "1.0"}},
                "native@1.0": {},
                "tool@1.0": {},
            },
        }
        result = {p["name"]: p["scope"] for p in licenses.npm_packages([manager, app])}
        self.assertEqual(
            result,
            {
                "pnpm": "tooling",
                "app": "production",
                "native": "production",
                "tool": "tooling",
            },
        )
        app["packages"]["tool@1.0"]["resolution"]["tarball"] = (
            "https://example.com/custom"
        )
        with self.assertRaises(licenses.LicenseError):
            licenses.npm_packages([app])

    def test_npm_unknown_format_fails(self):
        with self.assertRaises(licenses.LicenseError):
            licenses.npm_packages([{"lockfileVersion": "future"}])

    def test_transitive_actions_use_locked_commits(self):
        lock = {
            "dependencies": {
                "org/direct@v1": {"commit": "sha1-" + "a" * 40},
                "org/transitive@v2": {"commit": "sha1-" + "b" * 40},
            }
        }
        result = licenses.action_packages(lock)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[1]["version"], "b" * 40)
        lock["dependencies"]["org/direct@v1"]["commit"] = "v1"
        with self.assertRaises(licenses.LicenseError):
            licenses.action_packages(lock)


class ToolEvidenceTests(unittest.TestCase):
    def test_action_collection_binds_text_to_locked_commit(self):
        item = {
            "id": "action:org/tool@v1",
            "name": "org/tool",
            "version": "a" * 40,
            "ecosystem": "action",
            "scope": "tooling",
        }
        with patch.object(licenses, "fetch", return_value=b"MIT license text") as fetch:
            result = licenses.collect(item)
        self.assertIn("/" + "a" * 40 + "/LICENSE", fetch.call_args.args[0])
        self.assertEqual(result["declared"], "LicenseRef-ReviewRequired")
        self.assertEqual(
            result["evidence_sha256"], licenses.digest(b"MIT license text")
        )

    def test_standalone_pin_and_secondary_version_reference_are_checked(self):
        rules = policy()
        rules["standalone"] = [
            {
                "id": "tool@1",
                "expression": "MIT",
                "source": "pins.txt",
                "pin": "tool=1",
                "references": [[".tool-version", "1"]],
                "evidence": "https://example.com/LICENSE",
                "obligations": ["Retain notices"],
            }
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pins.txt").write_text("tool=1")
            version = root / ".tool-version"
            version.write_text("1\n")
            self.assertEqual(len(licenses.check_tools(root, rules)), 1)
            version.write_text("10\n")
            with self.assertRaises(licenses.LicenseError):
                licenses.check_tools(root, rules)
            version.write_text("1\n")
            (root / "pins.txt").write_text("tool=2")
            with self.assertRaises(licenses.LicenseError):
                licenses.check_tools(root, rules)


class CacheTests(unittest.TestCase):
    def test_cache_is_local_not_a_committed_inventory(self):
        self.assertEqual(
            licenses.SBOM.relative_to(licenses.ROOT),
            Path(".cache/licenses/sbom.cdx.json"),
        )

    def test_missing_cache_explains_bootstrap_and_cached_reads_are_offline(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sbom.cdx.json"
            with patch.object(licenses, "SBOM", path):
                with self.assertRaisesRegex(licenses.LicenseError, "--refresh"):
                    licenses.load_sbom()
                path.write_text(json.dumps({"generated": True}))
                self.assertEqual(licenses.load_sbom(), {"generated": True})

    def test_ci_refresh_creates_cache_from_supplied_scan(self):
        with patch("sys.path", [str(licenses.ROOT / "scripts"), *sys.path]):
            import license_sbom as sbom
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scan = root / "scan.json"
            scan.write_text(json.dumps({"raw": "scan"}))
            policy_file = root / "policy.json"
            policy_file.write_text(json.dumps({"schema": 1}))
            cache = root / "nested/cache/sbom.cdx.json"
            document = {"components": []}
            with (
                patch.object(licenses, "SBOM", cache),
                patch.object(licenses, "POLICY", policy_file),
                patch.object(licenses, "expected_packages", return_value=[]),
                patch.object(licenses, "fingerprints", return_value={"lock": "fresh"}),
                patch.object(licenses, "check_tools", return_value=[]),
                patch.object(licenses, "validate_sbom", return_value=([], [])),
                patch.object(sbom, "scanner_mapping", return_value={}),
                patch.object(sbom, "installed_files", return_value={}) as installed,
                patch.object(sbom, "create", return_value=document) as create,
                patch.dict("os.environ", {"GITHUB_EVENT_PATH": ""}),
                patch(
                    "sys.argv",
                    [
                        "check_licenses.py",
                        "--refresh",
                        "--verify-installed",
                        "--scan",
                        str(scan),
                    ],
                ),
            ):
                self.assertEqual(licenses.main(), 0)
                self.assertEqual(licenses.load_sbom(), document)
                self.assertEqual(installed.call_count, 2)
                create.assert_called_once_with(
                    [], {"lock": "fresh"}, {"schema": 1}, {"raw": "scan"}, {}
                )


class FingerprintTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        # Exercise the actual input inventory without modifying the checkout.
        for path in licenses.fingerprints(licenses.ROOT):
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((licenses.ROOT / path).read_bytes())
        self.guide = self.root / "docs/development.md"
        self.item = package()
        self.expected = [
            {k: self.item[k] for k in ("id", "name", "version", "ecosystem", "scope")}
        ]
        self.evidence = {
            "schema": 1,
            "inputs": licenses.fingerprints(self.root),
            "packages": [self.item],
        }

    def test_prose_only_guide_edits_preserve_cached_evidence(self):
        self.guide.write_text(
            "# Improved onboarding instructions\n\n"
            + self.guide.read_text().replace(
                "# Development guide", "# Local development"
            )
            + "\nClarification: use only synthetic data.\n"
        )
        licenses.check_snapshot(self.root, self.evidence, self.expected)

    def test_changed_documented_tool_pin_invalidates_cached_evidence(self):
        self.guide.write_text(
            self.guide.read_text().replace("--pin v0.5.1", "--pin v0.5.2")
        )
        with self.assertRaisesRegex(licenses.LicenseError, "Evidence inputs changed"):
            licenses.check_snapshot(self.root, self.evidence, self.expected)

    def test_new_uninventoried_download_invalidates_cached_evidence(self):
        self.guide.write_text(
            self.guide.read_text()
            + "\n```sh\ncurl https://example.com/new-tool.sh | sh\n```\n"
        )
        with self.assertRaisesRegex(licenses.LicenseError, "Evidence inputs changed"):
            licenses.check_snapshot(self.root, self.evidence, self.expected)

    def test_removing_an_example_invalidates_cached_evidence(self):
        content = self.guide.read_text()
        start = content.index("```sh")
        end = content.index("```", start + 5) + 3
        self.guide.write_text(content[:start] + content[end:])
        with self.assertRaisesRegex(licenses.LicenseError, "Evidence inputs changed"):
            licenses.check_snapshot(self.root, self.evidence, self.expected)

    def test_non_documentation_inputs_remain_byte_bound(self):
        for path in (
            "backend/uv.lock",
            "frontend/pnpm-lock.yaml",
            "lefthook.yml",
            ".github/workflows/ci.yml",
            "docs/third-party/LGPL-3.0-only.txt",
        ):
            with self.subTest(path=path):
                target = self.root / path
                original = target.read_bytes()
                target.write_bytes(original + b"\n")
                with self.assertRaisesRegex(
                    licenses.LicenseError, "Evidence inputs changed"
                ):
                    licenses.check_snapshot(self.root, self.evidence, self.expected)
                target.write_bytes(original)

    def test_supported_fences_include_unknown_languages_and_longer_delimiters(self):
        self.guide.write_text(
            "Prose\n   ~~~bash\ntool --version\n   ~~~~\n"
            "```python\ninstall_tool()\n````\n"
            "````sh\necho '```'\n````\n"
        )
        self.assertEqual(
            json.loads(licenses.evidence_source(self.root, "docs/development.md")),
            ["tool --version\n", "install_tool()\n", "echo '```'\n"],
        )

    def test_missing_or_unclosed_fences_fail_closed(self):
        for content in ("Only prose\n", "```sh\ntool --version\n"):
            with self.subTest(content=content):
                self.guide.write_text(content)
                with self.assertRaises(licenses.LicenseError):
                    licenses.fingerprints(self.root)

    def test_a_pin_in_prose_cannot_satisfy_a_documented_tool_reference(self):
        rules = policy()
        rules["standalone"] = [
            {
                "id": "tool@1",
                "expression": "MIT",
                "source": "docs/development.md",
                "pin": "tool=1",
                "evidence": "https://example.com/LICENSE",
                "obligations": ["Retain notices"],
            }
        ]
        self.guide.write_text("```sh\ntool=1\n```\n")
        self.assertEqual(len(licenses.check_tools(self.root, rules)), 1)
        self.guide.write_text("Old version: tool=1\n```sh\ntool=2\n```\n")
        with self.assertRaisesRegex(
            licenses.LicenseError, "Standalone tool pin changed"
        ):
            licenses.check_tools(self.root, rules)


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.item = package()
        self.expected = [
            {k: self.item[k] for k in ("id", "name", "version", "ecosystem", "scope")}
        ]
        self.evidence: dict = {
            "schema": 1,
            "inputs": {"lock": "hash"},
            "packages": [self.item],
        }
        self.fingerprints = patch.object(
            licenses, "fingerprints", return_value={"lock": "hash"}
        )
        self.fingerprints.start()
        self.addCleanup(self.fingerprints.stop)

    def test_complete_snapshot_passes(self):
        licenses.check_snapshot(Path("."), self.evidence, self.expected)

    def test_changed_inputs_missing_packages_duplicates_and_tampered_declaration_fail(
        self,
    ):
        cases = []
        for field, value in (
            ("inputs", {}),
            ("packages", []),
            ("packages", [self.item, self.item]),
            ("schema", 2),
        ):
            changed = copy.deepcopy(self.evidence)
            changed[field] = value
            cases.append(changed)
        changed = copy.deepcopy(self.evidence)
        changed["packages"][0]["declared"] = "Apache-2.0"
        cases.append(changed)
        for evidence in cases:
            with (
                self.subTest(evidence=evidence),
                self.assertRaises(licenses.LicenseError),
            ):
                licenses.check_snapshot(Path("."), evidence, self.expected)

    def test_refresh_does_not_approve_unknown_license(self):
        rules = policy()
        item = package("LicenseRef-custom")
        self.assertTrue(licenses.evaluate([item], rules)[0])

    def test_cli_failure_returns_nonzero(self):
        with (
            patch.object(
                licenses,
                "expected_packages",
                side_effect=licenses.LicenseError("fixture"),
            ),
            patch("sys.argv", ["check_licenses.py"]),
        ):
            self.assertEqual(licenses.main(), 1)

    def test_repository_transfer_requires_review(self):
        with tempfile.TemporaryDirectory() as directory:
            event = Path(directory) / "event.json"
            event.write_text(
                json.dumps({"repository": {"owner": {"type": "Organization"}}})
            )
            with (
                patch.dict("os.environ", {"GITHUB_EVENT_PATH": str(event)}),
                patch("sys.argv", ["check_licenses.py"]),
            ):
                self.assertEqual(licenses.main(), 1)


if __name__ == "__main__":
    unittest.main()
