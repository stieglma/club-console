"""The stable aggregate must distinguish intentional and unexpected E2E skips."""

import importlib.util
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "ci_required",
    Path(__file__).resolve().parents[2] / ".github/scripts/ci_required.py",
)
assert SPEC and SPEC.loader
ci_required = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ci_required)


class RequiredTests(unittest.TestCase):
    def results(self, selected="true", result="success"):
        return {
            "changes": {"result": "success", "outputs": {"e2e": selected}},
            "e2e": {"result": result},
            "licenses": {"result": "success"},
            "backend": {"result": "skipped"},
        }

    def test_selected_success_and_unselected_skip_pass(self):
        ci_required.require_success(self.results())
        ci_required.require_success(self.results("false", "skipped"))

    def test_selected_skip_failure_or_cancellation_fail(self):
        for result in ["skipped", "failure", "cancelled"]:
            with self.subTest(result=result), self.assertRaises(ValueError):
                ci_required.require_success(self.results(result=result))

    def test_failed_or_skipped_selector_fails(self):
        for result in ["failure", "skipped"]:
            results = self.results()
            results["changes"]["result"] = result
            with self.assertRaises(ValueError):
                ci_required.require_success(results)

    def test_other_job_failure_still_fails(self):
        results = self.results("false", "skipped")
        results["licenses"]["result"] = "failure"
        with self.assertRaises(ValueError):
            ci_required.require_success(results)


if __name__ == "__main__":
    unittest.main()
