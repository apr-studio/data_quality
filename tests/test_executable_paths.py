import sys
from pathlib import Path
from unittest.mock import patch

from config.settings import get_project_dir
from infrastructure.paths import get_current_dir_path


def test_project_dir_uses_executable_parent_when_frozen(tmp_path):
    executable_dir = tmp_path / "dist" / "data_quality"
    executable_dir.mkdir(parents=True)
    executable = executable_dir / "data_quality.exe"

    with (
        patch.object(sys, "frozen", True, create=True),
        patch.object(sys, "executable", str(executable)),
    ):
        assert get_project_dir() == executable_dir
        assert get_current_dir_path() == executable_dir


def test_project_dir_uses_source_root_when_not_frozen():
    with patch.object(sys, "frozen", False, create=True):
        assert get_project_dir() == Path(__file__).resolve().parents[1]
