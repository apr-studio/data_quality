import os
import sys
from pathlib import Path
from unittest.mock import patch

from config.settings import get_project_dir
from config.settings import _configure_matplotlib_cache
from infrastructure.paths import get_current_dir_path


def test_onedir_bundle_uses_persistent_matplotlib_cache(monkeypatch, tmp_path):
    executable_dir = tmp_path / "dist" / "data_quantity"
    internal_dir = executable_dir / "_internal"
    internal_dir.mkdir(parents=True)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "executable", str(executable_dir / "data_quantity"))
    monkeypatch.setattr(sys, "_MEIPASS", str(internal_dir), raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setenv("MPLCONFIGDIR", "/temporary/pyinstaller-cache")

    _configure_matplotlib_cache()

    assert Path(os.environ["MPLCONFIGDIR"]) == tmp_path / "home" / ".matplotlib"


def test_onefile_bundle_uses_persistent_matplotlib_cache(
    monkeypatch,
    tmp_path,
):
    executable_dir = tmp_path / "dist"
    internal_dir = tmp_path / "_MEI12345"
    internal_dir.mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "executable", str(executable_dir / "compare_reports"))
    monkeypatch.setattr(sys, "_MEIPASS", str(internal_dir), raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setenv("MPLCONFIGDIR", "/temporary/pyinstaller-cache")

    _configure_matplotlib_cache()

    assert Path(os.environ["MPLCONFIGDIR"]) == tmp_path / "home" / ".matplotlib"


def test_project_dir_uses_executable_parent_when_frozen(tmp_path):
    executable_dir = tmp_path / "dist" / "data_quantity"
    executable_dir.mkdir(parents=True)
    executable = executable_dir / "data_quantity"

    with (
        patch.object(sys, "frozen", True, create=True),
        patch.object(sys, "executable", str(executable)),
    ):
        assert get_project_dir() == executable_dir
        assert get_current_dir_path() == executable_dir


def test_project_dir_uses_source_root_when_not_frozen():
    with patch.object(sys, "frozen", False, create=True):
        assert get_project_dir() == Path(__file__).resolve().parents[1]
