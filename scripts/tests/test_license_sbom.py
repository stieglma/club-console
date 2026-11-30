"""CycloneDX contract, missing-license, text-integrity and coverage regressions."""

import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
with patch("sys.path", [str(SCRIPTS), *sys.path]):
    import check_licenses as policy_checker
    import license_sbom as sbom


def rules():
    return {
        "allowed": {"production": ["MIT"], "tooling": ["MIT"]},
        "declarations": {},
        "conditional": {},
        "standalone": [],
    }


def item():
    return {
        "id": "npm:example@1.0.0",
        "name": "example",
        "version": "1.0.0",
        "ecosystem": "npm",
        "scope": "production",
        "declared": "MIT",
        "evidence": "https://registry.npmjs.org/example/1.0.0",
        "evidence_sha256": policy_checker.digest(b"MIT"),
    }


def scan():
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "metadata": {
            "tools": {"components": [{"name": "syft", "version": sbom.SYFT_VERSION}]}
        },
        "components": [
            {
                "bom-ref": "scanner-example",
                "name": "example",
                "purl": "pkg:npm/example@1.0.0",
            }
        ],
        "dependencies": [],
    }


class SbomTests(unittest.TestCase):
    def setUp(self):
        self.document = sbom.create(
            [item()],
            {"lock": "fingerprint"},
            rules(),
            scan(),
            {item()["id"]: {"LICENSE": b"Original license text"}},
        )

    def test_standard_inventory_roundtrip_contains_texts_and_input_evidence(self):
        document = json.loads(json.dumps(self.document))
        self.assertEqual(document["bomFormat"], "CycloneDX")
        self.assertEqual(document["specVersion"], "1.6")
        decoded = sbom.read(document)
        self.assertEqual(decoded["inputs"], {"lock": "fingerprint"})
        self.assertEqual(decoded["packages"][0]["sbom_expression"], "MIT")
        self.assertEqual(
            sbom.evidence_files(document["components"][0]),
            {"LICENSE": b"Original license text"},
        )
        self.assertFalse(policy_checker.evaluate(decoded["packages"], rules())[0])

    def test_missing_licenses_do_not_silently_pass(self):
        self.document["components"][0]["licenses"] = []
        self.assertTrue(
            policy_checker.evaluate(sbom.read(self.document)["packages"], rules())[0]
        )
        source = item()
        source["declared"] = ""
        source["evidence_sha256"] = policy_checker.digest(b"")
        document = sbom.create([source], {}, rules(), scan(), {})
        self.assertTrue(
            policy_checker.evaluate(sbom.read(document)["packages"], rules())[0]
        )

    def test_ambiguous_license_list_is_rejected(self):
        self.document["components"][0]["licenses"] = [
            {"license": {"id": "MIT"}},
            {"license": {"id": "GPL-3.0-only"}},
        ]
        with self.assertRaises(ValueError):
            sbom.read(self.document)

    def test_text_tampering_and_duplicate_components_are_rejected(self):
        modified = copy.deepcopy(self.document)
        modified["components"][0]["evidence"]["licenses"][0]["license"]["text"][
            "content"
        ] = "bW9kaWZpZWQ="
        with self.assertRaises(ValueError):
            sbom.read(modified)
        self.document["components"] *= 2
        with self.assertRaises(ValueError):
            sbom.read(self.document)

    def test_policy_correction_cannot_hide_a_tampered_sbom_expression(self):
        source = item()
        source["declared"] = "Legacy MIT"
        source["evidence_sha256"] = policy_checker.digest(b"Legacy MIT")
        policy = rules()
        policy["declarations"][source["id"]] = {
            "sha256": source["evidence_sha256"],
            "expression": "MIT",
            "reason": "Reviewed",
        }
        document = sbom.create([source], {}, policy, scan(), {})
        self.assertFalse(
            policy_checker.evaluate(sbom.read(document)["packages"], policy)[0]
        )
        document["components"][0]["licenses"] = [{"expression": "GPL-3.0-only"}]
        self.assertTrue(
            policy_checker.evaluate(sbom.read(document)["packages"], policy)[0]
        )

    def test_generator_must_cover_the_lock_and_use_pinned_version(self):
        document = scan()
        document["components"] = []
        with self.assertRaises(ValueError):
            sbom.scanner_mapping(document, [item()])
        document = scan()
        document["metadata"]["tools"]["components"][0]["version"] = "latest"
        with self.assertRaises(ValueError):
            sbom.scanner_mapping(document, [item()])
        document = scan()
        document["components"][0]["purl"] = "pkg:npm/unreviewed@1.0.0"
        with self.assertRaises(ValueError):
            sbom.scanner_mapping(document, [item()])

    def test_scoped_npm_urls_and_duplicate_scan_locations_are_normalized(self):
        source = item()
        source.update(id="npm:@scope/example@1.0.0", name="@scope/example")
        document = scan()
        document["components"] = [
            {"bom-ref": "first", "purl": "pkg:npm/%40scope/example@1.0.0"},
            {"bom-ref": "second", "purl": "pkg:npm/%40scope/example@1.0.0"},
        ]
        self.assertEqual(
            sbom.scanner_mapping(document, [source]),
            {"first": source["id"], "second": source["id"]},
        )

    def test_per_artifact_view_has_no_dangling_edges_or_tooling_components(self):
        tooling = {"bom-ref": "tool:example@1", "type": "application", "name": "tool"}
        self.document["components"].append(tooling)
        self.document["dependencies"] = [
            {"ref": "club-console", "dependsOn": [item()["id"], "tool:example@1"]}
        ]
        view = sbom.subset(self.document, [self.document["components"][0]])
        self.assertEqual(len(view["components"]), 1)
        self.assertEqual(view["dependencies"][0]["dependsOn"], [item()["id"]])
        self.assertEqual(len(self.document["components"]), 2)

    def test_action_license_text_is_bound_to_reviewed_digest(self):
        component = {
            "bom-ref": "action:owner/tool@v1",
            "name": "owner/tool",
            "version": "a" * 40,
            "licenses": [{"expression": "MIT"}],
            "externalReferences": [{"url": "https://example.com"}],
            "properties": sbom.property_list(
                {
                    sbom.PREFIX + "ecosystem": "action",
                    sbom.PREFIX + "usage": "tooling",
                    sbom.PREFIX + "declaration": "LicenseRef-ReviewRequired",
                    sbom.PREFIX + "declaration-sha256": policy_checker.digest(
                        b"original"
                    ),
                }
            ),
        }
        sbom.attach_files(component, {"LICENSE": b"modified"}, "https://example.com")
        self.document["components"] = [component]
        with self.assertRaises(ValueError):
            sbom.read(self.document)


if __name__ == "__main__":
    unittest.main()
