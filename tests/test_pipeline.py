import unittest
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from pipeline import run_pipeline


class PipelineTests(unittest.TestCase):
    def test_report_contains_overall_and_stage_processing_times(self):
        source = pd.DataFrame({"order_item_id": [1]})
        valid = source.copy()
        issues = pd.DataFrame()
        expected_report = {"summary": {}}

        with ExitStack() as stack:
            stack.enter_context(patch("pipeline.extract_orders", return_value=source))
            stack.enter_context(
                patch("pipeline.transform_orders", return_value=(valid, issues))
            )
            load_issues = stack.enter_context(
                patch("pipeline.load_issues", return_value=0)
            )
            compare_reports = stack.enter_context(
                patch("pipeline.create_quality_report_comparison")
            )
            stack.enter_context(
                patch(
                    "pipeline.setup_report_paths",
                    return_value=(
                        Path("/tmp/report.json"),
                        Path("/tmp/report.xlsx"),
                    ),
                )
            )
            create_report = stack.enter_context(
                patch(
                    "pipeline.create_quality_report",
                    return_value=expected_report,
                )
            )
            result = run_pipeline(conn=None, run_id="run-1")

        processing_time = create_report.call_args.kwargs["processing_time"]
        load_issues.assert_called_once_with(None, issues, "run-1")
        self.assertEqual(result, expected_report)
        self.assertEqual(
            create_report.call_args.kwargs["output_path"],
            Path("/tmp/report.json"),
        )
        self.assertEqual(
            create_report.call_args.kwargs["excel_output_path"],
            Path("/tmp/report.xlsx"),
        )
        compare_reports.assert_called_once_with()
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


if __name__ == "__main__":
    unittest.main()
