"""Validate the stable aggregate, including selected-but-unexpectedly-skipped E2E."""

import json
import os


def require_success(results: dict) -> None:
    failed = [
        name
        for name, job in results.items()
        if job["result"] not in {"success", "skipped"}
    ]
    if results["changes"]["result"] != "success" or failed:
        raise ValueError(f"Required CI jobs failed or were cancelled: {failed}")
    if (
        results["changes"]["outputs"]["e2e"] == "true"
        and results["e2e"]["result"] != "success"
    ):
        raise ValueError("Selected E2E job did not succeed (unexpected skip)")


if __name__ == "__main__":
    require_success(json.loads(os.environ["JOB_RESULTS"]))
    print("All applicable CI jobs passed; unrelated jobs were skipped.")
