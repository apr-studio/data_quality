import json
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from openpyxl import load_workbook

from config.settings import COMPARISON_REPORT_DIR, ROOT_REPORT_DIR
from reporting.report_comparison import (
    InsufficientReportsError,
    compare_quality_reports,
    create_quality_report_comparison,
    save_quality_report_comparison,
    setup_comparison_report,
)


def write_report(directory, filename, started_at, **overrides):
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


def test_sorts_reports_and_calculates_metric_changes(tmp_path):
    later = write_report(
        tmp_path, "later.json", "2026-11-25T12:00:00+08:00",
        summary={
            "total_records": 12,
            "valid_records": 9,
            "invalid_records": 3,
            "issue_count": 4,
        },
        quality_rates={"valid_rate": 75.0, "invalid_rate": 25.0},
        load_statistics={"inserted_count": 1},
    )
    earlier = write_report(
        tmp_path, "earlier.json", "2026-11-25T11:00:00+08:00"
    )

    result = compare_quality_reports([later, earlier])

    assert result["report_file"].tolist() == ["earlier.json", "later.json"]
    assert pd.isna(result["invalid_records_change"].iloc[0])
    assert result["invalid_records_change"].iloc[1] == 1
    assert result["valid_rate_change"].iloc[1] == -5.0
    assert result["inserted_count_change"].iloc[1] == -1


def test_requires_at_least_two_reports():
    with pytest.raises(ValueError, match="At least two"):
        compare_quality_reports([])


def test_rejects_report_without_timezone(tmp_path):
    first = write_report(tmp_path, "first.json", "2026-11-25T11:00:00")
    second = write_report(tmp_path, "second.json", "2026-11-25T12:00:00+08:00")
    with pytest.raises(ValueError, match="timezone"):
        compare_quality_reports([first, second])


def test_skips_report_without_run_timestamp(tmp_path, caplog):
    first = write_report(tmp_path, "first.json", "2026-11-25T11:00:00+08:00")
    second = write_report(tmp_path, "second.json", "2026-11-25T12:00:00+08:00")
    report = json.loads(second.read_text(encoding="utf-8"))
    del report["processing_time"]
    second.write_text(json.dumps(report), encoding="utf-8")

    with caplog.at_level("WARNING"):
        with pytest.raises(ValueError, match="At least two reports"):
            compare_quality_reports([first, second])


def test_falls_back_to_report_time(tmp_path):
    first = write_report(tmp_path, "first.json", "2026-11-25T11:00:00+08:00")
    second = write_report(tmp_path, "second.json", "2026-11-25T12:00:00+08:00")
    report = json.loads(second.read_text(encoding="utf-8"))
    del report["processing_time"]
    report["report_time"] = {"started_at": "2026-11-25T12:00:00+08:00"}
    second.write_text(json.dumps(report), encoding="utf-8")

    result = compare_quality_reports([first, second])

    assert result["report_file"].tolist() == ["first.json", "second.json"]


def test_default_input_recursively_reads_configured_report_directory(tmp_path):
    report_directory = tmp_path / "reports" / "program" / "2026" / "11"
    report_directory.mkdir(parents=True)
    write_report(report_directory, "data_quality_first.json", "2026-11-25T10:00:00+08:00")
    write_report(report_directory, "data_quality_second.json", "2026-11-25T11:00:00+08:00")
    with patch(
        "reporting.report_comparison.get_current_dir_path",
        return_value=tmp_path,
    ):
        result = compare_quality_reports()

    assert len(result) == 2
    assert result["report_file"].tolist() == [
        "data_quality_first.json",
        "data_quality_second.json",
    ]


def test_default_input_includes_flat_legacy_reports(tmp_path):
    report_directory = tmp_path / "reports"
    report_directory.mkdir()
    write_report(report_directory, "data_quality_first.json", "2026-11-25T10:00:00+08:00")
    write_report(report_directory, "data_quality_second.json", "2026-11-25T11:00:00+08:00")
    with patch(
        "reporting.report_comparison.get_current_dir_path",
        return_value=tmp_path,
    ):
        result = compare_quality_reports()

    assert len(result) == 2


def test_comparison_report_directory_is_under_report_root():
    with patch(
        "reporting.report_comparison.create_dir_path",
        side_effect=lambda dirname, exist_ok: Path("project") / dirname,
    ) as create_dir:
        result = setup_comparison_report("run-123")

    dirname = create_dir.call_args.args[0]
    parts = Path(dirname).parts
    assert parts[:2] == (ROOT_REPORT_DIR, COMPARISON_REPORT_DIR)
    assert len(parts) == 5
    assert parts[-1] == "run-123"
    assert result.parent == Path("project") / dirname
    assert result.suffix == ".xlsx"
    assert result.name.startswith("quality_comparison_")
    assert not create_dir.call_args.kwargs["exist_ok"]


def test_exports_comparison_workbook_and_png_charts(tmp_path):
    earlier = write_report(tmp_path, "first.json", "2026-11-25T10:00:00+08:00")
    later = write_report(tmp_path, "second.json", "2026-11-25T11:00:00+08:00")
    comparison = compare_quality_reports([earlier, later])
    with patch(
        "infrastructure.paths.get_current_dir_path",
        return_value=tmp_path,
    ):
        excel_path, image_path = save_quality_report_comparison(
            comparison,
            tmp_path / "reports" / "comparison.xlsx",
        )

    workbook = load_workbook(excel_path)
    assert workbook.sheetnames == ["比較資料", "趨勢圖"]
    assert len(workbook["趨勢圖"]._charts) == 2
    workbook.close()
    assert image_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_integration_function_exports_comparison_results():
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

    assert result == expected_paths
    compare_reports.assert_called_once_with()
    setup_report.assert_called_once_with("run-123")
    save_report.assert_called_once_with(
        comparison=comparison,
        output_path=Path("comparison.xlsx"),
    )


def test_integration_function_skips_when_reports_are_insufficient(caplog):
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
        caplog.at_level("INFO"),
    ):
        result = create_quality_report_comparison()

    assert result is None
    setup_report.assert_not_called()
