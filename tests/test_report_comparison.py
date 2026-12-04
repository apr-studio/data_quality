import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd
from openpyxl import load_workbook

from config.settings import COMPARISON_REPORT_DIR, ROOT_REPORT_DIR
from reporting.report_comparison import (
    InsufficientReportsError,
    compare_quality_reports,
    create_quality_report_comparison,
    save_quality_report_comparison,
    setup_comparison_report,
)


class ReportComparisonTests(unittest.TestCase):
    def write_report(self, directory, filename, started_at, **overrides):
        report = {
            "processing_time": {"started_at": started_at},
            "summary": {
                "total_records": 10,
                "valid_records": 8,
                "invalid_records": 2,
                "issue_count": 3,
            },
            "quality_rates": {"valid_rate": 80.0, "invalid_rate": 20.0},
            "load_statistics": {"inserted_count": 2},
        }
        report.update(overrides)
        path = Path(directory) / filename
        path.write_text(json.dumps(report), encoding="utf-8")
        return path

    def test_sorts_reports_and_calculates_metric_changes(self):
        with TemporaryDirectory() as directory:
            later = self.write_report(
                directory,
                "later.json",
                "2026-11-25T12:00:00+08:00",
                summary={
                    "total_records": 12,
                    "valid_records": 9,
                    "invalid_records": 3,
                    "issue_count": 4,
                },
                quality_rates={"valid_rate": 75.0, "invalid_rate": 25.0},
                load_statistics={"inserted_count": 1},
            )
            earlier = self.write_report(
                directory,
                "earlier.json",
                "2026-11-25T11:00:00+08:00",
            )

            result = compare_quality_reports([later, earlier])

        self.assertEqual(
            result["report_file"].tolist(),
            ["earlier.json", "later.json"],
        )
        self.assertTrue(pd.isna(result["invalid_records_change"].iloc[0]))
        self.assertEqual(result["invalid_records_change"].iloc[1], 1)
        self.assertEqual(result["valid_rate_change"].iloc[1], -5.0)
        self.assertEqual(result["inserted_count_change"].iloc[1], -1)

    def test_requires_at_least_two_reports(self):
        with self.assertRaisesRegex(ValueError, "At least two"):
            compare_quality_reports([])

    def test_rejects_report_without_timezone(self):
        with TemporaryDirectory() as directory:
            first = self.write_report(
                directory, "first.json", "2026-11-25T11:00:00"
            )
            second = self.write_report(
                directory, "second.json", "2026-11-25T12:00:00+08:00"
            )

            with self.assertRaisesRegex(ValueError, "timezone"):
                compare_quality_reports([first, second])

    def test_skips_report_without_run_timestamp(self):
        with TemporaryDirectory() as directory:
            first = self.write_report(
                directory, "first.json", "2026-11-25T11:00:00+08:00"
            )
            second = self.write_report(
                directory, "second.json", "2026-11-25T12:00:00+08:00"
            )
            report = json.loads(second.read_text(encoding="utf-8"))
            del report["processing_time"]
            second.write_text(json.dumps(report), encoding="utf-8")

            with self.assertLogs(level="WARNING"):
                with self.assertRaisesRegex(ValueError, "At least two reports"):
                    compare_quality_reports([first, second])

    def test_falls_back_to_report_time(self):
        with TemporaryDirectory() as directory:
            first = self.write_report(
                directory, "first.json", "2026-11-25T11:00:00+08:00"
            )
            second = self.write_report(
                directory, "second.json", "2026-11-25T12:00:00+08:00"
            )
            report = json.loads(second.read_text(encoding="utf-8"))
            del report["processing_time"]
            report["report_time"] = {
                "started_at": "2026-11-25T12:00:00+08:00"
            }
            second.write_text(json.dumps(report), encoding="utf-8")

            result = compare_quality_reports([first, second])

        self.assertEqual(
            result["report_file"].tolist(),
            ["first.json", "second.json"],
        )

    def test_default_input_recursively_reads_configured_report_directory(self):
        with TemporaryDirectory() as directory:
            report_directory = (
                Path(directory) / "reports" / "program" / "2026" / "11"
            )
            report_directory.mkdir(parents=True)
            self.write_report(
                report_directory,
                "data_quality_first.json",
                "2026-11-25T10:00:00+08:00",
            )
            self.write_report(
                report_directory,
                "data_quality_second.json",
                "2026-11-25T11:00:00+08:00",
            )

            with patch(
                "reporting.report_comparison.get_current_dir_path",
                return_value=Path(directory),
            ):
                result = compare_quality_reports()

        self.assertEqual(len(result), 2)
        self.assertEqual(
            result["report_file"].tolist(),
            ["data_quality_first.json", "data_quality_second.json"],
        )

    def test_default_input_includes_flat_legacy_reports(self):
        with TemporaryDirectory() as directory:
            report_directory = Path(directory) / "reports"
            report_directory.mkdir()
            self.write_report(
                report_directory,
                "data_quality_first.json",
                "2026-11-25T10:00:00+08:00",
            )
            self.write_report(
                report_directory,
                "data_quality_second.json",
                "2026-11-25T11:00:00+08:00",
            )

            with patch(
                "reporting.report_comparison.get_current_dir_path",
                return_value=Path(directory),
            ):
                result = compare_quality_reports()

        self.assertEqual(len(result), 2)

    def test_comparison_report_directory_is_under_report_root(self):
        with patch(
            "reporting.report_comparison.create_dir_path",
            side_effect=lambda dirname, exist_ok: Path("project") / dirname,
        ) as create_dir:
            result = setup_comparison_report("run-123")

        dirname = create_dir.call_args.args[0]
        parts = Path(dirname).parts
        self.assertEqual(
            parts[:2],
            (ROOT_REPORT_DIR, COMPARISON_REPORT_DIR),
        )
        self.assertEqual(len(parts), 5)
        self.assertEqual(parts[-1], "run-123")
        self.assertEqual(result.parent, Path("project") / dirname)
        self.assertEqual(result.suffix, ".xlsx")
        self.assertTrue(result.name.startswith("quality_comparison_"))
        self.assertFalse(create_dir.call_args.kwargs["exist_ok"])

    def test_exports_comparison_workbook_and_png_charts(self):
        with TemporaryDirectory() as directory:
            earlier = self.write_report(
                directory,
                "first.json",
                "2026-11-25T10:00:00+08:00",
            )
            later = self.write_report(
                directory,
                "second.json",
                "2026-11-25T11:00:00+08:00",
            )
            comparison = compare_quality_reports([earlier, later])
            with patch(
                "infrastructure.paths.get_current_dir_path",
                return_value=Path(directory),
            ):
                excel_path, image_path = save_quality_report_comparison(
                    comparison,
                    Path(directory) / "reports" / "comparison.xlsx",
                )

            workbook = load_workbook(excel_path)
            self.assertEqual(
                workbook.sheetnames,
                ["比較資料", "趨勢圖"],
            )
            self.assertEqual(len(workbook["趨勢圖"]._charts), 2)
            workbook.close()
            self.assertTrue(image_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    def test_integration_function_exports_comparison_results(self):
        comparison = pd.DataFrame({"run_at": []})
        expected_paths = (Path("comparison.xlsx"), Path("comparison.png"))

        with (
            patch(
                "reporting.report_comparison.compare_quality_reports",
                return_value=comparison,
            ) as compare_reports,
            patch(
                "reporting.report_comparison.setup_comparison_report",
                return_value=Path("comparison.xlsx"),
            ) as setup_report,
            patch(
                "reporting.report_comparison.save_quality_report_comparison",
                return_value=expected_paths,
            ) as save_report,
        ):
            result = create_quality_report_comparison("run-123")

        self.assertEqual(result, expected_paths)
        compare_reports.assert_called_once_with()
        setup_report.assert_called_once_with("run-123")
        save_report.assert_called_once_with(
            comparison=comparison,
            output_path=Path("comparison.xlsx"),
        )

    def test_integration_function_skips_when_reports_are_insufficient(self):
        with (
            patch(
                "reporting.report_comparison.compare_quality_reports",
                side_effect=InsufficientReportsError(
                    "At least two report paths are required."
                ),
            ),
            patch(
                "reporting.report_comparison.setup_comparison_report"
            ) as setup_report,
            self.assertLogs(level="INFO"),
        ):
            result = create_quality_report_comparison("run-123")

        self.assertIsNone(result)
        setup_report.assert_not_called()


if __name__ == "__main__":
    unittest.main()
