"""Explicit local assembly. Stop the serving process before running this command."""

import shutil
import subprocess
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def main() -> None:
    subprocess.run(["pnpm", "build"], cwd=BACKEND.parent / "frontend", check=True)
    destination = BACKEND / "build" / "frontend"
    destination.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        staging = Path(temporary) / "frontend"
        shutil.copytree(BACKEND.parent / "frontend" / "dist", staging)
        for required in ("index.html", "assets", "third-party/THIRD_PARTY_NOTICES.txt"):
            if not (staging / required).exists():
                raise RuntimeError(f"Incomplete frontend build: missing {required}")
        previous = Path(temporary) / "previous"
        if destination.exists():
            destination.rename(previous)
        try:
            staging.rename(destination)
        except OSError:
            if previous.exists():
                previous.rename(destination)
            raise
    print("Assembled backend/build/frontend. Restart the matching backend revision.")


if __name__ == "__main__":
    main()
