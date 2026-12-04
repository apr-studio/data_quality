import unittest
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast
from unittest.mock import MagicMock, Mock, patch

import pandas as pd
from psycopg import Connection
from psycopg.rows import TupleRow

from pipeline import run_pipeline


class PipelineTests(unittest.TestCase):
    def setUp(self):
        preflight_patcher = patch("pipeline.check_database_preflight")
        self.check_database_preflight = preflight_patcher.start()
        self.addCleanup(preflight_patcher.stop)

    def test_report_contains_overall_and_stage_processing_times(self):
        source = pd.DataFrame({"order_item_id": [1]})
        valid = source.copy()
        issues = pd.DataFrame()
        expected_report = {"summary": {}}
        conn = cast(Connection[TupleRow], Mock(spec=Connection))
        conn.transaction.return_value = MagicMock()

        with ExitStack() as stack:
            stack.enter_context(patch("pipeline.extract_orders", return_value=source))
            stack.enter_context(
                patch("pipeline.transform_orders", return_value=(valid, issues))
            )
            load_issues = stack.enter_context(
                patch("pipeline.load_issues", return_value=0)
            )
            stack.enter_context(
                patch(
                    "pipeline.setup_report_paths",
                    return_value=(
                        Path("/tmp/report.json"),
                        Path("/tmp/report.xlsx"),
                        Path("/tmp/report.png"),
                    ),
                )
            )
            create_report = stack.enter_context(
                patch(
                    "pipeline.create_quality_report",
                    return_value=expected_report,
                )
            )
            result = run_pipeline(conn=conn, run_id="run-1")

        processing_time = create_report.call_args.kwargs["processing_time"]
        self.check_database_preflight.assert_called_once_with(conn)
        load_issues.assert_called_once_with(conn, issues, "run-1")
        self.assertEqual(result, expected_report)
        self.assertEqual(
            create_report.call_args.kwargs["output_path"],
            Path("/tmp/report.json"),
        )
        self.assertEqual(
            create_report.call_args.kwargs["excel_output_path"],
            Path("/tmp/report.xlsx"),
        )
        self.assertEqual(
            create_report.call_args.kwargs["chart_output_path"],
            Path("/tmp/report.png"),
        )
        started_at = datetime.fromisoformat(processing_time["started_at"])
        finished_at = datetime.fromisoformat(processing_time["finished_at"])
        self.assertIsNotNone(started_at.tzinfo)
        self.assertIsNotNone(finished_at.tzinfo)
        self.assertGreaterEqual(processing_time["duration_seconds"], 0)
        self.assertEqual(
            set(processing_time["stages"]),
            {"extract_seconds", "transform_seconds", "load_seconds"},
        )
        self.assertTrue(
            all(duration >= 0 for duration in processing_time["stages"].values())
        )

    def test_preflight_failure_stops_pipeline_before_extract(self):
        from etl.preflight import DatabasePreflightError

        conn = cast(Connection[TupleRow], Mock(spec=Connection))
        conn.transaction.return_value = MagicMock()
        self.check_database_preflight.side_effect = DatabasePreflightError(
            "資料庫名稱不符"
        )

        with patch("pipeline.extract_orders") as extract_orders:
            with self.assertRaisesRegex(DatabasePreflightError, "資料庫名稱不符"):
                run_pipeline(conn=conn, run_id="run-1")

        extract_orders.assert_not_called()

    def test_removes_partial_reports_when_report_creation_fails(self):
        source = pd.DataFrame({"order_item_id": [1]})
        valid = source.copy()
        issues = pd.DataFrame()
        conn = cast(Connection[TupleRow], Mock(spec=Connection))
        transaction = MagicMock()
        conn.transaction.return_value = transaction

        with TemporaryDirectory() as temp_dir:
            json_directory = Path(temp_dir) / "program" / "run-1"
            excel_directory = Path(temp_dir) / "excel" / "run-1"
            json_directory.mkdir(parents=True)
            excel_directory.mkdir(parents=True)
            nested_file = json_directory / "extra" / "nested.txt"
            nested_file.parent.mkdir()
            nested_file.write_text("partial", encoding="utf-8")
            (excel_directory / "partial.xlsx").write_text(
                "partial",
                encoding="utf-8",
            )
            sibling_file = Path(temp_dir) / "unrelated.txt"
            sibling_file.write_text("keep", encoding="utf-8")
            json_path = json_directory / "report.json"
            excel_path = excel_directory / "report.xlsx"
            chart_path = json_directory / "report.png"

            def fail_report_creation(**kwargs):
                kwargs["output_path"].write_text("partial", encoding="utf-8")
                raise OSError("report write failed")

            with ExitStack() as stack:
                stack.enter_context(
                    patch("pipeline.extract_orders", return_value=source)
                )
                stack.enter_context(
                    patch(
                        "pipeline.transform_orders",
                        return_value=(valid, issues),
                    )
                )
                stack.enter_context(patch("pipeline.load_issues", return_value=0))
                stack.enter_context(
                    patch(
                        "pipeline.setup_report_paths",
                        return_value=(json_path, excel_path, chart_path),
                    )
                )
                stack.enter_context(
                    patch(
                        "pipeline.create_quality_report",
                        side_effect=fail_report_creation,
                    )
                )

                with self.assertRaisesRegex(OSError, "report write failed"):
                    run_pipeline(conn=conn, run_id="run-1")

            self.assertFalse(json_directory.exists())
            self.assertFalse(excel_directory.exists())
            self.assertEqual(sibling_file.read_text(encoding="utf-8"), "keep")
            transaction.__exit__.assert_called_once()
            self.assertIs(transaction.__exit__.call_args.args[0], OSError)

    def test_removes_reports_when_database_commit_fails(self):
        source = pd.DataFrame({"order_item_id": [1]})
        valid = source.copy()
        issues = pd.DataFrame()
        conn = cast(Connection[TupleRow], Mock(spec=Connection))
        transaction = MagicMock()
        transaction.__exit__.side_effect = RuntimeError("commit failed")
        conn.transaction.return_value = transaction

        with TemporaryDirectory() as temp_dir:
            json_directory = Path(temp_dir) / "program" / "run-1"
            excel_directory = Path(temp_dir) / "excel" / "run-1"
            json_path = json_directory / "report.json"
            excel_path = excel_directory / "report.xlsx"
            chart_path = json_directory / "report.png"

            def create_reports(**kwargs):
                kwargs["output_path"].parent.mkdir(parents=True, exist_ok=True)
                kwargs["excel_output_path"].parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )
                kwargs["output_path"].write_text("json", encoding="utf-8")
                kwargs["excel_output_path"].write_text("excel", encoding="utf-8")
                (excel_directory / "extra.txt").write_text(
                    "partial",
                    encoding="utf-8",
                )
                return {"summary": {}}

            with ExitStack() as stack:
                stack.enter_context(
                    patch("pipeline.extract_orders", return_value=source)
                )
                stack.enter_context(
                    patch(
                        "pipeline.transform_orders",
                        return_value=(valid, issues),
                    )
                )
                stack.enter_context(patch("pipeline.load_issues", return_value=0))
                stack.enter_context(
                    patch(
                        "pipeline.setup_report_paths",
                        return_value=(json_path, excel_path, chart_path),
                    )
                )
                stack.enter_context(
                    patch("pipeline.create_quality_report", side_effect=create_reports)
                )

                with self.assertRaisesRegex(RuntimeError, "commit failed"):
                    run_pipeline(conn=conn, run_id="run-1")

            self.assertFalse(json_directory.exists())
            self.assertFalse(excel_directory.exists())


if __name__ == "__main__":
    unittest.main()
