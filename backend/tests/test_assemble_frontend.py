"""Assembly preserves the last usable output until a complete build is staged."""

import importlib.util
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest


@pytest.fixture
def assembly(tmp_path: Path, monkeypatch):
    script = Path(__file__).resolve().parents[1] / "scripts/assemble_frontend.py"
    spec = importlib.util.spec_from_file_location("assemble_frontend", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    backend = tmp_path / "backend"
    backend.mkdir()
    monkeypatch.setattr(module, "BACKEND", backend)
    build = Mock()
    monkeypatch.setattr(module.subprocess, "run", build)
    output = backend / "build/frontend"
    output.mkdir(parents=True)
    (output / "old.js").write_text("old release")
    dist = tmp_path / "frontend/dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("new release")
    (dist / "assets/index-Ab12_cd3.js").write_text("new asset")
    (dist / "third-party").mkdir()
    (dist / "third-party/THIRD_PARTY_NOTICES.txt").write_text("notices")
    return module, build, dist, output


def test_assembly_builds_once_replaces_stale_files_and_preserves_notices(assembly):
    module, build, dist, output = assembly
    module.main()
    build.assert_called_once_with(["pnpm", "build"], cwd=dist.parent, check=True)
    assert not (output / "old.js").exists()
    assert (output / "index.html").read_text() == "new release"
    assert (output / "third-party/THIRD_PARTY_NOTICES.txt").read_text() == "notices"
    assert list(output.parent.iterdir()) == [output]


def test_failed_frontend_build_preserves_previous_assembly(assembly):
    module, build, _, output = assembly
    build.side_effect = subprocess.CalledProcessError(1, "pnpm build")
    with pytest.raises(subprocess.CalledProcessError):
        module.main()
    assert (output / "old.js").read_text() == "old release"


def test_incomplete_build_preserves_previous_assembly(assembly):
    module, _, dist, output = assembly
    (dist / "third-party/THIRD_PARTY_NOTICES.txt").unlink()
    with pytest.raises(RuntimeError, match="Incomplete frontend build"):
        module.main()
    assert (output / "old.js").read_text() == "old release"
    assert list(output.parent.iterdir()) == [output]


def test_failed_replacement_restores_previous_assembly(assembly, monkeypatch):
    module, _, _, output = assembly
    rename = Path.rename

    def fail_staging(source, target):
        if source.name == "frontend" and source.parent.name.startswith("tmp"):
            raise OSError("synthetic replacement failure")
        return rename(source, target)

    monkeypatch.setattr(Path, "rename", fail_staging)
    with pytest.raises(OSError, match="synthetic replacement failure"):
        module.main()
    assert (output / "old.js").read_text() == "old release"
    assert list(output.parent.iterdir()) == [output]
