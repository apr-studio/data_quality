import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from infrastructure.paths import (
    create_dir_path,
    create_file_path,
    validate_report_output_path,
)


class OutputPathTests(unittest.TestCase):
    def test_create_dir_path_rejects_invalid_name_instead_of_using_default(self):
        with TemporaryDirectory() as directory:
            project_path = Path(directory) / "project"
            project_path.mkdir()

            with patch(
                "infrastructure.paths.get_current_dir_path",
                return_value=project_path,
            ):
                with self.assertRaisesRegex(ValueError, "資料夾名稱"):
                    create_dir_path("../outside")

            self.assertFalse((project_path / "default").exists())

    def test_create_dir_path_rejects_names_with_surrounding_whitespace(self):
        with TemporaryDirectory() as directory:
            project_path = Path(directory) / "project"
            project_path.mkdir()

            with patch(
                "infrastructure.paths.get_current_dir_path",
                return_value=project_path,
            ):
                for dirname in (" reports", "reports ", "   "):
                    with self.subTest(dirname=dirname):
                        with self.assertRaisesRegex(ValueError, "資料夾名稱"):
                            create_dir_path(dirname)

            self.assertFalse((project_path / "reports").exists())

    def test_create_file_path_rejects_names_with_surrounding_whitespace(self):
        with TemporaryDirectory() as directory:
            project_path = Path(directory) / "project"
            project_path.mkdir()

            with patch(
                "infrastructure.paths.get_current_dir_path",
                return_value=project_path,
            ):
                with self.assertRaisesRegex(ValueError, "檔案名稱"):
                    create_file_path("reports", " report.json")

            self.assertFalse((project_path / "reports").exists())

    def test_create_file_path_rejects_invalid_name_before_creating_directory(self):
        with TemporaryDirectory() as directory:
            project_path = Path(directory) / "project"
            project_path.mkdir()

            with patch(
                "infrastructure.paths.get_current_dir_path",
                return_value=project_path,
            ):
                with self.assertRaisesRegex(ValueError, "檔案名稱"):
                    create_file_path("reports", "../report.json")

            self.assertFalse((project_path / "reports").exists())

    def test_create_dir_path_rejects_symlink_to_outside_project(self):
        with TemporaryDirectory() as directory:
            project_path = Path(directory) / "project"
            outside_path = Path(directory) / "outside"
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
                with self.assertRaises(ValueError):
                    create_dir_path("reports")

    def test_create_file_path_rejects_symlink_target(self):
        with TemporaryDirectory() as directory:
            project_path = Path(directory) / "project"
            reports_path = project_path / "reports"
            outside_path = Path(directory) / "outside.json"
            reports_path.mkdir(parents=True)
            outside_path.touch()
            (reports_path / "report.json").symlink_to(outside_path)

            with patch(
                "infrastructure.paths.get_current_dir_path",
                return_value=project_path,
            ):
                with self.assertRaises(ValueError):
                    create_file_path("reports", "report.json")

    def test_create_file_path_returns_path_within_project(self):
        with TemporaryDirectory() as directory:
            project_path = Path(directory) / "project"
            project_path.mkdir()

            with patch(
                "infrastructure.paths.get_current_dir_path",
                return_value=project_path,
            ):
                result = create_file_path("reports", "report.json")

            self.assertEqual(result, project_path / "reports" / "report.json")

    def test_create_dir_path_supports_nested_relative_directories(self):
        with TemporaryDirectory() as directory:
            project_path = Path(directory) / "project"
            project_path.mkdir()

            with patch(
                "infrastructure.paths.get_current_dir_path",
                return_value=project_path,
            ):
                result = create_dir_path("reports/program/2026/11")

            self.assertEqual(
                result,
                project_path / "reports" / "program" / "2026" / "11",
            )
            self.assertTrue(result.is_dir())

    def test_create_dir_path_can_reject_an_existing_directory(self):
        with TemporaryDirectory() as directory:
            project_path = Path(directory) / "project"
            (project_path / "reports").mkdir(parents=True)

            with patch(
                "infrastructure.paths.get_current_dir_path",
                return_value=project_path,
            ):
                with self.assertRaises(FileExistsError):
                    create_dir_path("reports", exist_ok=False)

    def test_create_dir_path_rejects_symlink_in_nested_path(self):
        with TemporaryDirectory() as directory:
            project_path = Path(directory) / "project"
            outside_path = Path(directory) / "outside"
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
                with self.assertRaises(ValueError):
                    create_dir_path("reports/program/2026/11")

    def test_report_output_path_must_be_inside_reports_root(self):
        with TemporaryDirectory() as directory:
            project_path = (Path(directory) / "project").resolve()
            project_path.mkdir()

            with patch(
                "infrastructure.paths.get_current_dir_path",
                return_value=project_path,
            ):
                validated = validate_report_output_path(
                    Path("reports/program/report.json"),
                    "reports",
                )
                with self.assertRaisesRegex(ValueError, "ROOT_REPORT_DIR"):
                    validate_report_output_path(
                        Path("reporting/program/report.json"),
                        "reporting",
                    )
                with self.assertRaisesRegex(ValueError, "輸出路徑"):
                    validate_report_output_path(
                        Path("reporting/report.json"),
                        "reports",
                    )

            self.assertEqual(
                validated,
                project_path / "reports/program/report.json",
            )

    def test_report_output_path_rejects_existing_file(self):
        with TemporaryDirectory() as directory:
            project_path = (Path(directory) / "project").resolve()
            report_path = project_path / "reports" / "report.json"
            report_path.parent.mkdir(parents=True)
            report_path.touch()

            with patch(
                "infrastructure.paths.get_current_dir_path",
                return_value=project_path,
            ):
                with self.assertRaises(FileExistsError):
                    validate_report_output_path(
                        report_path,
                        "reports",
                        must_not_exist=True,
                    )

    def test_report_output_path_rejects_symlinked_reports_root(self):
        with TemporaryDirectory() as directory:
            project_path = (Path(directory) / "project").resolve()
            outside_path = Path(directory) / "outside"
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
                with self.assertRaises(ValueError):
                    validate_report_output_path(
                        Path("reports/report.json"),
                        "reports",
                    )


if __name__ == "__main__":
    unittest.main()
