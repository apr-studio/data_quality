from pathlib import Path
from unittest.mock import patch

import pytest

from infrastructure.paths import create_dir_path, create_file_path


def test_create_dir_path_rejects_symlink_to_outside_project(tmp_path):
    project_path = tmp_path / "project"
    outside_path = tmp_path / "outside"
    project_path.mkdir()
    outside_path.mkdir()
    (project_path / "reports").symlink_to(outside_path, target_is_directory=True)

    with patch(
        "infrastructure.paths.get_current_dir_path",
        return_value=project_path,
    ):
        with pytest.raises(ValueError):
            create_dir_path("reports")


def test_create_file_path_rejects_symlink_target(tmp_path):
    project_path = tmp_path / "project"
    reports_path = project_path / "reports"
    outside_path = tmp_path / "outside.json"
    reports_path.mkdir(parents=True)
    outside_path.touch()
    (reports_path / "report.json").symlink_to(outside_path)

    with patch(
        "infrastructure.paths.get_current_dir_path",
        return_value=project_path,
    ):
        with pytest.raises(ValueError):
            create_file_path("reports", "report.json")


def test_create_file_path_returns_path_within_project(tmp_path):
    project_path = tmp_path / "project"
    project_path.mkdir()

    with patch(
        "infrastructure.paths.get_current_dir_path",
        return_value=project_path,
    ):
        result = create_file_path("reports", "report.json")

    assert result == project_path / "reports" / "report.json"


def test_create_dir_path_supports_nested_relative_directories(tmp_path):
    project_path = tmp_path / "project"
    project_path.mkdir()

    with patch(
        "infrastructure.paths.get_current_dir_path",
        return_value=project_path,
    ):
        result = create_dir_path("reports/program/2026/11")

    assert result == project_path / "reports" / "program" / "2026" / "11"
    assert result.is_dir()


def test_create_dir_path_rejects_symlink_in_nested_path(tmp_path):
    project_path = tmp_path / "project"
    outside_path = tmp_path / "outside"
    project_path.mkdir()
    outside_path.mkdir()
    (project_path / "reports").symlink_to(outside_path, target_is_directory=True)

    with patch(
        "infrastructure.paths.get_current_dir_path",
        return_value=project_path,
    ):
        with pytest.raises(ValueError):
            create_dir_path("reports/program/2026/11")
