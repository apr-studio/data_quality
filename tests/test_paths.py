from pathlib import Path
from unittest.mock import patch

import pytest

from infrastructure.paths import (
    create_dir_path,
    create_file_path,
    validate_report_output_path,
)


def test_create_dir_path_rejects_invalid_name_instead_of_using_default(tmp_path):
    project_path = tmp_path / "project"
    project_path.mkdir()

    with patch(
        "infrastructure.paths.get_current_dir_path",
        return_value=project_path,
    ):
        with pytest.raises(ValueError, match="資料夾名稱"):
            create_dir_path("../outside")

    assert not (project_path / "default").exists()


@pytest.mark.parametrize("dirname", [" reports", "reports ", "   "])
def test_create_dir_path_rejects_names_with_surrounding_whitespace(
    tmp_path,
    dirname,
):
    project_path = tmp_path / "project"
    project_path.mkdir()

    with patch(
        "infrastructure.paths.get_current_dir_path",
        return_value=project_path,
    ):
        with pytest.raises(ValueError, match="資料夾名稱"):
            create_dir_path(dirname)

    assert not (project_path / "reports").exists()


def test_create_file_path_rejects_names_with_surrounding_whitespace(tmp_path):
    project_path = tmp_path / "project"
    project_path.mkdir()

    with patch(
        "infrastructure.paths.get_current_dir_path",
        return_value=project_path,
    ):
        with pytest.raises(ValueError, match="檔案名稱"):
            create_file_path("reports", " report.json")

    assert not (project_path / "reports").exists()


def test_create_file_path_rejects_invalid_name_before_creating_directory(
    tmp_path,
):
    project_path = tmp_path / "project"
    project_path.mkdir()

    with patch(
        "infrastructure.paths.get_current_dir_path",
        return_value=project_path,
    ):
        with pytest.raises(ValueError, match="檔案名稱"):
            create_file_path("reports", "../report.json")

    assert not (project_path / "reports").exists()


@pytest.mark.parametrize(
    "nested",
    [False, True],
    ids=["root", "nested"],
)
def test_create_dir_path_rejects_symlink_to_outside_project(tmp_path, nested):
    project_path = tmp_path / "project"
    outside_path = tmp_path / "outside"
    project_path.mkdir()
    outside_path.mkdir()
    (project_path / "reports").symlink_to(
        outside_path,
        target_is_directory=True,
    )
    dirname = "reports/program/2026/11" if nested else "reports"

    with patch(
        "infrastructure.paths.get_current_dir_path",
        return_value=project_path,
    ):
        with pytest.raises(ValueError):
            create_dir_path(dirname)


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


def test_create_dir_path_can_reject_an_existing_directory(tmp_path):
    project_path = tmp_path / "project"
    (project_path / "reports").mkdir(parents=True)

    with patch(
        "infrastructure.paths.get_current_dir_path",
        return_value=project_path,
    ):
        with pytest.raises(FileExistsError):
            create_dir_path("reports", exist_ok=False)


def test_report_output_path_must_be_inside_reports_root(tmp_path):
    project_path = (tmp_path / "project").resolve()
    project_path.mkdir()

    with patch(
        "infrastructure.paths.get_current_dir_path",
        return_value=project_path,
    ):
        validated = validate_report_output_path(
            Path("reports/program/report.json"),
            "reports",
        )
        with pytest.raises(ValueError, match="ROOT_REPORT_DIR"):
            validate_report_output_path(
                Path("reporting/program/report.json"),
                "reporting",
            )
        with pytest.raises(ValueError, match="輸出路徑"):
            validate_report_output_path(
                Path("reporting/report.json"),
                "reports",
            )

    assert validated == project_path / "reports/program/report.json"


def test_report_output_path_rejects_existing_file(tmp_path):
    project_path = (tmp_path / "project").resolve()
    report_path = project_path / "reports" / "report.json"
    report_path.parent.mkdir(parents=True)
    report_path.touch()

    with patch(
        "infrastructure.paths.get_current_dir_path",
        return_value=project_path,
    ):
        with pytest.raises(FileExistsError):
            validate_report_output_path(
                report_path,
                "reports",
                must_not_exist=True,
            )


def test_report_output_path_rejects_symlinked_reports_root(tmp_path):
    project_path = (tmp_path / "project").resolve()
    outside_path = tmp_path / "outside"
    project_path.mkdir()
    outside_path.mkdir()
    (project_path / "reports").symlink_to(
        outside_path,
        target_is_directory=True,
    )

    with patch(
        "infrastructure.paths.get_current_dir_path",
        return_value=project_path,
    ):
        with pytest.raises(ValueError):
            validate_report_output_path(
                Path("reports/report.json"),
                "reports",
            )
