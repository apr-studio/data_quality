from unittest.mock import patch
import pytest

from compare_reports import main


def test_main_runs_comparison_without_database_pipeline():
    with (
        patch("compare_reports.setup_logging") as setup_logging,
        patch(
            "compare_reports.create_quality_report_comparison"
        ) as create_comparison,
    ):
        main()

    setup_logging.assert_called_once()
    create_comparison.assert_called_once_with()
