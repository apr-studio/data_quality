import json
import re
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd
from openpyxl import load_workbook

from config.settings import EXCEL_REPORT_DIR, ROOT_REPORT_DIR
from reporting.quality_report import (
    ProcessingTime,
    REPORT_DIR,
    REPORT_FILENAME,
    create_quality_report,
    generate_quality_report,
    save_quality_report,
    setup_report,
    setup_report_paths,
)


class Report2Tests(unittest.TestCase):
    def test_setup_report_includes_date_and_run_id_in_filename(self):
        with patch(
            "reporting.quality_report.create_file_path",
            side_effect=lambda dirname, filename: (
                Path("/tmp") / dirname / filename
            ),
        ) as create:
            result, excel_result, chart_result = setup_report_paths("run-123")

        create.assert_called()
        year, month = result.parent.parent.name, result.parent.name
        self.assertEqual(
            result.parent.parent.parent,
            Path("/tmp") / REPORT_DIR,
        )
        self.assertEqual(create.call_count, 2)
        json_call, excel_call = create.call_args_list
        self.assertEqual(
            json_call.kwargs["dirname"],
            f"{REPORT_DIR}/{year}/{month}",
        )
        self.assertEqual(
            excel_call.kwargs["dirname"],
            f"{ROOT_REPORT_DIR}/{EXCEL_REPORT_DIR}/{year}/{month}",
        )
        filename = json_call.kwargs["filename"]
        self.assertRegex(
            filename,
            rf"^{re.escape(Path(REPORT_FILENAME).stem)}_\d{{8}}_run-123"
            rf"{re.escape(Path(REPORT_FILENAME).suffix)}$",
        )
        self.assertEqual(
            excel_call.kwargs["filename"],
            Path(filename).with_suffix(".xlsx").name,
        )
        self.assertEqual(excel_result.name, Path(filename).with_suffix(".xlsx").name)
        self.assertEqual(chart_result, result.with_suffix(".png"))
        self.assertRegex(
            filename,
            rf"^{re.escape(Path(REPORT_FILENAME).stem)}_"
            rf"{year}{month}\d{{2}}_.*$",
        )

    def test_report_counts_invalid_records_and_individual_issues(self):
        source = pd.DataFrame({"order_item_id": [1, 2, 3]})
        valid = pd.DataFrame({"order_item_id": [1]})
        issues = pd.DataFrame(
            {
                "order_item_id": [2, 2, 3],
                "issue_type": [
                    "Invalid Quantity",
                    "Invalid Unit Price",
                    "Cancelled Order",
                ],
            }
        )

        result = generate_quality_report(source, valid, issues, inserted_count=2)

        self.assertEqual(
            result,
            {
                "summary": {
                    "total_records": 3,
                    "valid_records": 1,
                    "invalid_records": 2,
                    "issue_count": 3,
                },
                "quality_rates": {
                    "valid_rate": 33.33,
                    "invalid_rate": 66.67,
                },
                "load_statistics": {"inserted_count": 2},
            },
        )

    def test_empty_issue_dataframe_without_columns_is_supported(self):
        result = generate_quality_report(
            pd.DataFrame(),
            pd.DataFrame(),
            pd.DataFrame(),
            inserted_count=0,
        )

        self.assertEqual(result["summary"]["invalid_records"], 0)
        self.assertEqual(result["summary"]["issue_count"], 0)
        self.assertEqual(result["quality_rates"]["valid_rate"], 0.0)
        self.assertEqual(result["quality_rates"]["invalid_rate"], 0.0)

    def test_rejects_invalid_inserted_counts(self):
        for inserted_count in (-1, 1.5, True):
            with self.subTest(inserted_count=inserted_count):
                with self.assertRaises(ValueError):
                    generate_quality_report(
                        pd.DataFrame(),
                        pd.DataFrame(),
                        pd.DataFrame(),
                        inserted_count,
                    )

    def test_rejects_nonempty_issues_without_order_item_ids(self):
        with self.assertRaisesRegex(ValueError, "order_item_id"):
            generate_quality_report(
                pd.DataFrame({"order_item_id": [1]}),
                pd.DataFrame(),
                pd.DataFrame({"issue_type": ["Invalid Quantity"]}),
                inserted_count=1,
            )

    def test_saves_report_and_create_helper_returns_saved_report(self):
        source = pd.DataFrame({"order_item_id": [1]})
        valid = source.copy()
        issues = pd.DataFrame()
        processing_time: ProcessingTime = {
            "started_at": "2026-11-19T10:00:00+08:00",
            "finished_at": "2026-11-19T10:00:01+08:00",
            "duration_seconds": 1.0,
            "stages": {
                "extract_seconds": 0.4,
                "transform_seconds": 0.3,
                "load_seconds": 0.2,
            },
        }

        with TemporaryDirectory() as directory:
            expected_path = Path(directory) / "json" / "report.json"
            expected_excel_path = (
                Path(directory) / "excel" / "report.xlsx"
            )
            expected_chart_path = Path(directory) / "images" / "report.png"
            result = create_quality_report(
                source,
                valid,
                issues,
                inserted_count=0,
                output_path=expected_path,
                processing_time=processing_time,
                excel_output_path=expected_excel_path,
                chart_output_path=expected_chart_path,
            )

            self.assertTrue(expected_path.exists())
            self.assertTrue(expected_chart_path.exists())
            self.assertTrue(
                expected_chart_path.read_bytes().startswith(
                    b"\x89PNG\r\n\x1a\n"
                )
            )
            excel_path = expected_excel_path
            self.assertTrue(excel_path.exists())
            self.assertEqual(
                json.loads(expected_path.read_text(encoding="utf-8")),
                result,
            )
            workbook = load_workbook(excel_path, read_only=False)
            self.assertEqual(workbook.sheetnames, ["摘要", "處理時間"])
            summary_sheet = workbook["摘要"]
            self.assertEqual(summary_sheet["A1"].value, "類別")
            self.assertEqual(summary_sheet.freeze_panes, "A2")
            self.assertEqual(summary_sheet.auto_filter.ref, "A1:C8")
            self.assertEqual(summary_sheet["C2"].value, 1)
            self.assertEqual(summary_sheet["C6"].value, 100.0)
            self.assertEqual(
                summary_sheet["C6"].number_format,
                '0.00"%"',
            )
            self.assertEqual(
                workbook["處理時間"].auto_filter.ref,
                "A1:C10",
            )
            workbook.close()
            self.assertEqual(result["summary"]["total_records"], 1)
            report_time = result["report_time"]
            datetime.fromisoformat(report_time["started_at"])
            datetime.fromisoformat(report_time["finished_at"])
            self.assertGreaterEqual(report_time["duration_seconds"], 0)

    def test_each_run_id_writes_a_separate_report_file(self):
        source = pd.DataFrame({"order_item_id": [1]})

        with TemporaryDirectory() as directory:
            with patch(
                "reporting.quality_report.create_file_path",
                side_effect=lambda dirname, filename: (
                    Path(directory) / dirname / filename
                ),
            ):
                first_path = setup_report("run-one")
                create_quality_report(
                    source,
                    source,
                    pd.DataFrame(),
                    inserted_count=0,
                    output_path=first_path,
                )
                first_contents = first_path.read_text(encoding="utf-8")

                second_path = setup_report("run-two")
                create_quality_report(
                    source,
                    source,
                    pd.DataFrame(),
                    inserted_count=0,
                    output_path=second_path,
                )

            self.assertNotEqual(first_path, second_path)
            self.assertTrue(first_path.exists())
            self.assertTrue(second_path.exists())
            self.assertRegex(first_path.name, r"^data_quality_\d{8}_run-one\.json$")
            self.assertRegex(second_path.name, r"^data_quality_\d{8}_run-two\.json$")
            self.assertEqual(
                first_path.read_text(encoding="utf-8"),
                first_contents,
            )

    def test_save_rejects_invalid_report_and_path(self):
        with TemporaryDirectory() as directory:
            output_path = Path(directory) / "report.json"

            with self.assertRaises(ValueError):
                save_quality_report([], output_path)
            with self.assertRaises(ValueError):
                save_quality_report({}, str(output_path))


if __name__ == "__main__":
    unittest.main()
