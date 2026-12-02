import json
import re
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from openpyxl import load_workbook

from config.settings import EXCEL_REPORT_DIR, ROOT_REPORT_DIR
from reporting.quality_report import (
    REPORT_DIR,
    REPORT_FILENAME,
    create_quality_report,
    generate_quality_report,
    save_quality_report,
    setup_report,
    setup_report_paths,
)


def test_setup_report_includes_date_and_run_id_in_filename():
    with patch(
        "reporting.quality_report.create_file_path",
        side_effect=lambda dirname, filename: Path("/tmp") / dirname / filename,
    ) as create:
        result, _ = setup_report_paths("run-123")

    create.assert_called()
    year, month = result.parent.parent.name, result.parent.name
    assert result.parent.parent.parent == Path("/tmp") / REPORT_DIR
    assert create.call_count == 2
    json_call, excel_call = create.call_args_list
    assert json_call.kwargs["dirname"] == f"{REPORT_DIR}/{year}/{month}"
    assert excel_call.kwargs["dirname"] == (
        f"{ROOT_REPORT_DIR}/{EXCEL_REPORT_DIR}/{year}/{month}"
    )
    filename = json_call.kwargs["filename"]
    assert re.search(
        rf"^{re.escape(Path(REPORT_FILENAME).stem)}_\d{{8}}_run-123"
        rf"{re.escape(Path(REPORT_FILENAME).suffix)}$",
        filename,
    )
    assert excel_call.kwargs["filename"] == Path(filename).with_suffix(".xlsx").name
    assert re.search(rf"^{re.escape(Path(REPORT_FILENAME).stem)}_{year}{month}\d{{2}}_.*$", filename)


def test_report_counts_invalid_records_and_individual_issues():
    source = pd.DataFrame({"order_item_id": [1, 2, 3]})
    valid = pd.DataFrame({"order_item_id": [1]})
    issues = pd.DataFrame({
        "order_item_id": [2, 2, 3],
        "issue_type": ["Invalid Quantity", "Invalid Unit Price", "Cancelled Order"],
    })

    result = generate_quality_report(source, valid, issues, inserted_count=2)

    assert result == {
        "summary": {
            "total_records": 3,
            "valid_records": 1,
            "invalid_records": 2,
            "issue_count": 3,
        },
        "quality_rates": {"valid_rate": 33.33, "invalid_rate": 66.67},
        "load_statistics": {"inserted_count": 2},
    }


def test_empty_issue_dataframe_without_columns_is_supported():
    result = generate_quality_report(
        pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), inserted_count=0
    )
    assert result["summary"]["invalid_records"] == 0
    assert result["summary"]["issue_count"] == 0
    assert result["quality_rates"]["valid_rate"] == 0.0
    assert result["quality_rates"]["invalid_rate"] == 0.0


@pytest.mark.parametrize("inserted_count", [-1, 1.5, True])
def test_rejects_invalid_inserted_counts(inserted_count):
    with pytest.raises(ValueError):
        generate_quality_report(
            pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), inserted_count
        )


def test_rejects_nonempty_issues_without_order_item_ids():
    with pytest.raises(ValueError, match="order_item_id"):
        generate_quality_report(
            pd.DataFrame({"order_item_id": [1]}),
            pd.DataFrame(),
            pd.DataFrame({"issue_type": ["Invalid Quantity"]}),
            inserted_count=1,
        )


def test_saves_report_and_create_helper_returns_saved_report(tmp_path):
    source = pd.DataFrame({"order_item_id": [1]})
    processing_time = {
        "started_at": "2026-11-19T10:00:00+08:00",
        "finished_at": "2026-11-19T10:00:01+08:00",
        "duration_seconds": 1.0,
        "stages": {
            "extract_seconds": 0.4,
            "transform_seconds": 0.3,
            "load_seconds": 0.2,
        },
    }
    expected_path = tmp_path / "json" / "report.json"
    expected_excel_path = tmp_path / "excel" / "report.xlsx"

    result = create_quality_report(
        source,
        source,
        pd.DataFrame(),
        inserted_count=0,
        output_path=expected_path,
        processing_time=processing_time,
        excel_output_path=expected_excel_path,
    )

    assert expected_path.exists()
    assert expected_excel_path.exists()
    assert json.loads(expected_path.read_text(encoding="utf-8")) == result
    workbook = load_workbook(expected_excel_path, read_only=False)
    assert workbook.sheetnames == ["摘要", "處理時間"]
    summary_sheet = workbook["摘要"]
    assert summary_sheet["A1"].value == "類別"
    assert summary_sheet.freeze_panes == "A2"
    assert summary_sheet.auto_filter.ref == "A1:C8"
    assert summary_sheet["C2"].value == 1
    assert summary_sheet["C6"].value == 100.0
    assert summary_sheet["C6"].number_format == '0.00"%"'
    assert workbook["處理時間"].auto_filter.ref == "A1:C10"
    workbook.close()
    assert result["summary"]["total_records"] == 1
    report_time = result["report_time"]
    datetime.fromisoformat(report_time["started_at"])
    datetime.fromisoformat(report_time["finished_at"])
    assert report_time["duration_seconds"] >= 0


def test_each_run_id_writes_a_separate_report_file(tmp_path):
    source = pd.DataFrame({"order_item_id": [1]})
    with patch(
        "reporting.quality_report.create_file_path",
        side_effect=lambda dirname, filename: tmp_path / dirname / filename,
    ):
        first_path = setup_report("run-one")
        create_quality_report(
            source, source, pd.DataFrame(), inserted_count=0, output_path=first_path
        )
        first_contents = first_path.read_text(encoding="utf-8")

        second_path = setup_report("run-two")
        create_quality_report(
            source, source, pd.DataFrame(), inserted_count=0, output_path=second_path
        )

    assert first_path != second_path
    assert first_path.exists()
    assert second_path.exists()
    assert re.search(r"^data_quality_\d{8}_run-one\.json$", first_path.name)
    assert re.search(r"^data_quality_\d{8}_run-two\.json$", second_path.name)
    assert second_path.read_text(encoding="utf-8") != first_contents


@pytest.mark.parametrize(
    ("report", "use_string_path"),
    [([], False), ({}, True)],
)
def test_save_rejects_invalid_report_and_path(tmp_path, report, use_string_path):
    output_path = tmp_path / "report.json"
    path = str(output_path) if use_string_path else output_path
    with pytest.raises(ValueError):
        save_quality_report(report, path)
