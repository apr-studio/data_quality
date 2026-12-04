import unittest
from unittest.mock import patch

from compare_reports import main


class CompareReportsTests(unittest.TestCase):
    def test_main_runs_comparison_without_database_pipeline(self):
        with (
            patch("compare_reports.setup_logging") as setup_logging,
            patch(
                "compare_reports.create_quality_report_comparison"
            ) as create_comparison,
        ):
            main()

        setup_logging.assert_called_once()
        create_comparison.assert_called_once_with(
            setup_logging.call_args.args[0]
        )


if __name__ == "__main__":
    unittest.main()
