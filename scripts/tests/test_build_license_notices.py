"""Original notice delivery and byte-for-byte artifact verification tests."""

import base64
import importlib.util
import io
import json
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "build_license_notices", SCRIPTS / "build_license_notices.py"
)
assert SPEC is not None and SPEC.loader is not None
notices = importlib.util.module_from_spec(SPEC)
with patch("sys.path", [str(SCRIPTS), *sys.path]):
    SPEC.loader.exec_module(notices)


class NoticeTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.package = self.root / "package"
        self.package.mkdir()
        self.originals = {
            "LICENSE": b"Copyright Example\r\nPermission granted.\r\n",
            "NOTICE.md": b"Required third-party attribution\n",
        }
        for name, raw in self.originals.items():
            (self.package / name).write_bytes(raw)
        self.component = {
            "bom-ref": "npm:example@1.0.0",
            "type": "library",
            "name": "example",
            "version": "1.0.0",
            "licenses": [{"expression": "MIT"}],
            "externalReferences": [
                {"type": "license", "url": "https://example.com/source"}
            ],
        }
        notices.license_sbom.attach_files(
            self.component, self.originals, "https://example.com/source"
        )
        self.components = [self.component]
        self.document = {
            "bomFormat": "CycloneDX",
            "specVersion": "1.6",
            "version": 1,
            "metadata": {
                "component": {
                    "bom-ref": "club-console",
                    "licenses": [
                        {
                            "license": {
                                "id": "PolyForm-Noncommercial-1.0.0",
                                "text": {
                                    "encoding": "base64",
                                    "content": base64.b64encode(
                                        (notices.ROOT / "LICENSE").read_bytes()
                                    ).decode(),
                                },
                            }
                        }
                    ],
                }
            },
            "components": self.components,
            "dependencies": [],
        }

    def test_original_files_attribution_and_sbom_are_preserved(self):
        result = notices.bundle(self.components, self.document)
        manifest = json.loads(result["manifest.json"])
        self.assertEqual(manifest["packages"][0]["id"], self.component["bom-ref"])
        self.assertEqual(
            result["CLUB_CONSOLE_LICENSE.txt"], (notices.ROOT / "LICENSE").read_bytes()
        )
        for file in manifest["packages"][0]["files"]:
            self.assertEqual(
                result[file["path"]], self.originals[file["original_path"]]
            )
            self.assertEqual(
                file["sha256"], notices.licenses.digest(result[file["path"]])
            )
            self.assertTrue(file["path"].endswith(".txt"))
        self.assertIn(
            b"Required third-party attribution", result["THIRD_PARTY_NOTICES.txt"]
        )
        self.assertIn(b"https://example.com/source", result["THIRD_PARTY_NOTICES.txt"])
        self.assertEqual(
            json.loads(result["sbom.cdx.json"])["components"], self.components
        )
        self.assertEqual(result, notices.bundle(self.components, self.document))
        self.assertNotIn(str(self.root).encode(), result["manifest.json"])

    def test_lgpl_supplemental_texts_are_derived_from_sbom(self):
        files = dict(self.originals)
        for name in ("GPL-3.0-only.txt", "LGPL-3.0-only.txt"):
            files["supplemental/" + name] = (
                notices.ROOT / "docs/third-party" / name
            ).read_bytes()
        notices.license_sbom.attach_files(
            self.component, files, "https://example.com/source"
        )
        result = notices.bundle(self.components, self.document)
        self.assertTrue(any("supplemental/GPL-3.0-only.txt" in name for name in result))
        self.assertTrue(
            any("supplemental/LGPL-3.0-only.txt" in name for name in result)
        )

    def test_empty_and_unsafe_evidence_fail_closed(self):
        with self.assertRaises(notices.licenses.LicenseError):
            notices.bundle([], self.document)
        self.component.pop("evidence")
        with self.assertRaises(notices.licenses.LicenseError):
            notices.bundle(self.components, self.document)
        notices.license_sbom.attach_files(
            self.component, {"../LICENSE": b"unsafe"}, "https://example.com"
        )
        with self.assertRaises(ValueError):
            notices.bundle(self.components, self.document)

    def test_symlink_and_missing_original_license_are_rejected(self):
        with self.assertRaises(notices.licenses.LicenseError):
            notices.file_contents(self.package, [self.package / "NOTICE.md"])
        external = self.root / "external-license"
        external.write_text("external")
        license_file = self.package / "LICENSE"
        license_file.unlink()
        license_file.symlink_to(external)
        with self.assertRaises(notices.licenses.LicenseError):
            notices.file_contents(self.package, [license_file])

    def test_regeneration_removes_stale_files_not_unowned_directories(self):
        output = self.root / "output"
        contents = notices.bundle(self.components, self.document)
        notices.write_bundle(output, contents)
        (output / "stale").write_text("old notice")
        notices.write_bundle(output, contents)
        self.assertFalse((output / "stale").exists())
        unowned = self.root / "unowned"
        unowned.mkdir()
        keep = unowned / "keep"
        keep.write_text("do not delete")
        with self.assertRaises(notices.licenses.LicenseError):
            notices.write_bundle(unowned, contents)
        self.assertTrue(keep.exists())

    def test_wheel_and_source_archive_contents_are_verified(self):
        contents = notices.bundle(self.components, self.document)
        wheel, source = self.root / "package.whl", self.root / "package.tar.gz"
        prefix = "club_console_backend/_third_party_notices/"
        with zipfile.ZipFile(wheel, "w") as archive:
            for name, raw in contents.items():
                archive.writestr(prefix + name, raw)
        with tarfile.open(source, "w:gz") as archive:
            for name, raw in contents.items():
                entry = tarfile.TarInfo("package-1/src/" + prefix + name)
                entry.size = len(raw)
                archive.addfile(entry, io.BytesIO(raw))
        notices.verify_archives(contents, wheel, source)
        changed = dict(contents)
        changed["THIRD_PARTY_NOTICES.txt"] = b"modified"
        with self.assertRaises(notices.licenses.LicenseError):
            notices.verify_archives(changed, wheel, source)

    def test_frontend_build_notice_contents_are_verified(self):
        contents = notices.bundle(self.components, self.document)
        output = self.root / "built-notices"
        notices.write_bundle(output, contents)
        notices.verify_directory(contents, output)
        (output / "THIRD_PARTY_NOTICES.txt").write_text("changed")
        with self.assertRaises(notices.licenses.LicenseError):
            notices.verify_directory(contents, output)

    def test_frontend_installed_version_must_match_inventory(self):
        (self.package / "package.json").write_text(
            json.dumps({"name": "example", "version": "2.0.0"})
        )
        inventory = {
            "MIT": [
                {"name": "example", "versions": ["1.0.0"], "paths": [str(self.package)]}
            ]
        }
        with (
            patch.object(notices, "run_json", return_value=inventory),
            self.assertRaises(notices.licenses.LicenseError),
        ):
            notices.frontend_packages("production")


if __name__ == "__main__":
    unittest.main()
