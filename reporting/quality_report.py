# 資料品質報表的統計、產生與儲存功能。

import json
import logging
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, TypedDict

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet
import pandas as pd

from config.settings import (
    EXCEL_REPORT_DIR,
    JSON_REPORT_DIR,
    ROOT_REPORT_DIR,
)
from infrastructure.paths import (
    create_dir_path,
    get_correct_name,
    get_filename,
    validate_report_output_path,
)


REPORT_FILENAME = "data_quality.json"
REPORT_DIR = f"{ROOT_REPORT_DIR}/{JSON_REPORT_DIR}"
_RUN_ID_PATTERN = r"[\w-]+"


class ProcessingStages(TypedDict):
    extract_seconds: float
    transform_seconds: float
    load_seconds: float


class ProcessingTime(TypedDict):
    started_at: str
    finished_at: str
    duration_seconds: float
    stages: ProcessingStages


class ReportTime(TypedDict):
    started_at: str
    finished_at: str
    duration_seconds: float


def _validate_report_output(report: dict, output_path: Path) -> Path:
    if not isinstance(report, dict):
        raise ValueError("Report must be a dictionary.")
    if not isinstance(output_path, Path):
        raise ValueError("Output path must be a Path object.")
    return validate_report_output_path(
        output_path,
        ROOT_REPORT_DIR,
        must_not_exist=True,
    )


def _get_report_filename(run_id: str, now: datetime, suffix: str) -> str:
    report_stem = Path(REPORT_FILENAME).stem
    filename = f"{report_stem}_{now:%Y%m%d}_{run_id}{suffix}"
    return get_filename(filename)


def _create_run_report_directory(
    run_id: str,
    now: datetime,
    report_dir: str = JSON_REPORT_DIR,
) -> Path:
    run_id = get_correct_name(
        name=run_id,
        pattern=_RUN_ID_PATTERN,
        err_message="run_id 不合法。",
    )
    dirname = f"{ROOT_REPORT_DIR}/{report_dir}/{now:%Y/%m}/{run_id}"
    validate_report_output_path(Path(dirname), ROOT_REPORT_DIR)
    return create_dir_path(dirname, exist_ok=False)


def setup_report(run_id: str) -> Path:
    """建立 JSON 報表的年月及 run_id 專屬輸出路徑。"""
    now = datetime.now().astimezone()
    run_directory = _create_run_report_directory(run_id, now)
    return run_directory / _get_report_filename(
        run_id,
        now,
        Path(REPORT_FILENAME).suffix,
    )


def setup_report_paths(run_id: str) -> tuple[Path, Path, Path]:
    """建立 JSON、Excel 與 PNG 報表的年月及 run_id 專屬路徑。"""
    now = datetime.now().astimezone()
    run_directory = _create_run_report_directory(run_id, now)
    excel_directory = run_directory
    if EXCEL_REPORT_DIR != JSON_REPORT_DIR:
        try:
            excel_directory = _create_run_report_directory(
                run_id,
                now,
                EXCEL_REPORT_DIR,
            )
        except (OSError, ValueError):
            try:
                shutil.rmtree(run_directory)
            except FileNotFoundError:
                pass
            except OSError:
                logging.exception(
                    "無法移除未完成建立的報表資料夾：%s",
                    run_directory,
                )
            raise
    json_path = run_directory / _get_report_filename(
        run_id,
        now,
        Path(REPORT_FILENAME).suffix,
    )
    excel_path = excel_directory / _get_report_filename(run_id, now, ".xlsx")
    chart_path = json_path.with_suffix(".png")
    return json_path, excel_path, chart_path


def generate_quality_report(
    df: pd.DataFrame,
    valid_df: pd.DataFrame,
    issue_df: pd.DataFrame,
    inserted_count: int,
    processing_time: Optional[ProcessingTime] = None,
) -> dict:
    """依輸入資料計算摘要、品質率及載入統計。"""
    if not all(
        isinstance(frame, pd.DataFrame)
        for frame in (df, valid_df, issue_df)
    ):
        raise ValueError("Report inputs must be pandas DataFrames.")

    if (
        not isinstance(inserted_count, int)
        or isinstance(inserted_count, bool)
        or inserted_count < 0
    ):
        raise ValueError("Inserted count must be a non-negative integer.")

    total_records = len(df)
    valid_records = len(valid_df)
    issue_count = len(issue_df)
    # 沒有異常資料時，異常筆數為零。
    if issue_df.empty:
        invalid_records = 0
    else:
        if "order_item_id" not in issue_df.columns:
            raise ValueError("Issue data must include an order_item_id column.")
        if issue_df["order_item_id"].isna().any():
            raise ValueError("Issue order_item_id values cannot be missing.")
        invalid_records = issue_df["order_item_id"].nunique()

    if total_records == 0:
        valid_rate = 0.0
        invalid_rate = 0.0
    else:
        valid_rate = valid_records / total_records * 100
        invalid_rate = invalid_records / total_records * 100

    report: dict = {
        "summary": {
            "total_records": total_records,
            "valid_records": valid_records,
            "invalid_records": invalid_records,
            "issue_count": issue_count,
        },
        "quality_rates": {
            "valid_rate": round(valid_rate, 2),
            "invalid_rate": round(invalid_rate, 2),
        },
        "load_statistics": {
            "inserted_count": inserted_count,
        },
    }
    if processing_time is not None:
        report["processing_time"] = processing_time
    return report


def save_quality_report(report: dict, output_path: Path) -> None:
    """驗證內容後將品質報表寫成 UTF-8 JSON 檔案。"""
    output_path = _validate_report_output(report, output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with output_path.open("w", encoding="utf-8") as file:
            json.dump(report, file, indent=4, ensure_ascii=False)
        logging.info("Data Quality Report 已儲存：%s", output_path)
    except OSError:
        logging.exception("Data Quality Report 儲存失敗。")
        raise


def _append_excel_metrics(
    sheet: Worksheet,
    category: str,
    values: dict,
) -> None:
    for metric, value in values.items():
        if isinstance(value, dict):
            _append_excel_metrics(sheet, category, value)
        else:
            sheet.append((category, metric.replace("_", " "), value))
            if metric in {"valid_rate", "invalid_rate"}:
                sheet.cell(sheet.max_row, 3).number_format = '0.00"%"'


def save_quality_report_excel(report: dict, output_path: Path) -> None:
    """將品質報表寫成含摘要與處理時間工作表的 Excel 檔案。"""
    output_path = _validate_report_output(report, output_path)
    workbook = Workbook()
    summary_sheet = workbook.active
    summary_sheet.title = "摘要"
    timing_sheet = workbook.create_sheet("處理時間")
    headers = ("類別", "指標", "數值")

    for sheet in (summary_sheet, timing_sheet):
        sheet.append(headers)
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = "A1:C1"
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(
                fill_type="solid",
                fgColor="4472C4",
            )
        sheet.column_dimensions["A"].width = 22
        sheet.column_dimensions["B"].width = 28
        sheet.column_dimensions["C"].width = 24

    for section, values in report.items():
        if not isinstance(values, dict):
            continue
        sheet = (
            timing_sheet
            if section in {"processing_time", "report_time"}
            else summary_sheet
        )
        _append_excel_metrics(sheet, section.replace("_", " "), values)

    for sheet in (summary_sheet, timing_sheet):
        if sheet.max_row > 1:
            sheet.auto_filter.ref = f"A1:C{sheet.max_row}"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        workbook.save(output_path)
        logging.info("Excel Data Quality Report 已儲存：%s", output_path)
    except OSError:
        logging.exception("Excel Data Quality Report 儲存失敗。")
        raise


def save_quality_report_chart(report: dict, output_path: Path) -> None:
    """將單次品質摘要與處理時間繪製為 PNG 圖表。"""
    output_path = _validate_report_output(report, output_path)
    summary = report["summary"]
    quality_rates = report["quality_rates"]
    processing_time = report.get("processing_time", {})
    stages = processing_time.get("stages", {})

    figure = Figure(figsize=(12, 6), layout="constrained")
    FigureCanvasAgg(figure)
    count_axis, timing_axis = figure.subplots(1, 2)

    count_labels = ("Valid records", "Invalid records", "Issue count")
    count_values = (
        summary["valid_records"],
        summary["invalid_records"],
        summary["issue_count"],
    )
    count_axis.barh(count_labels, count_values, color="#4472C4")
    count_axis.invert_yaxis()
    count_axis.set_xlabel("Count")
    count_axis.set_title(
        "Quality overview "
        f"(valid {quality_rates['valid_rate']:.2f}%, "
        f"invalid {quality_rates['invalid_rate']:.2f}%)"
    )
    count_axis.grid(axis="x", alpha=0.3)
    for index, value in enumerate(count_values):
        count_axis.text(value, index, f" {value}", va="center")

    stage_labels = tuple(
        label.replace("_seconds", "").replace("_", " ").title()
        for label in stages
    )
    stage_values = tuple(stages.values())
    if stage_values:
        timing_axis.barh(stage_labels, stage_values, color="#70AD47")
        timing_axis.invert_yaxis()
        timing_axis.set_xlabel("Seconds")
        timing_axis.grid(axis="x", alpha=0.3)
        for index, value in enumerate(stage_values):
            timing_axis.text(value, index, f" {value:.3f}s", va="center")
    else:
        timing_axis.text(
            0.5,
            0.5,
            "No processing-time data",
            ha="center",
            va="center",
        )
        timing_axis.set_xticks([])
        timing_axis.set_yticks([])
    timing_axis.set_title("ETL stage durations")

    figure.suptitle(
        "Data Quality Report "
        f"(total {summary['total_records']}, "
        f"inserted {report['load_statistics']['inserted_count']})"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        figure.savefig(output_path, dpi=150)
        logging.info("Data Quality Report 圖表已儲存：%s", output_path)
    except OSError:
        logging.exception("Data Quality Report 圖表儲存失敗。")
        raise


def create_quality_report(
    df: pd.DataFrame,
    valid_df: pd.DataFrame,
    issue_df: pd.DataFrame,
    inserted_count: int,
    output_path: Path,
    processing_time: Optional[ProcessingTime] = None,
    excel_output_path: Optional[Path] = None,
    chart_output_path: Optional[Path] = None,
) -> dict:
    """產生品質統計，並儲存 JSON、Excel 與 PNG 報表。"""
    report_started_at = datetime.now().astimezone()
    report_start = time.perf_counter()
    report = generate_quality_report(
        df=df,
        valid_df=valid_df,
        issue_df=issue_df,
        inserted_count=inserted_count,
        processing_time=processing_time,
    )
    report_finished_at = datetime.now().astimezone()
    report_time: ReportTime = {
        "started_at": report_started_at.isoformat(timespec="milliseconds"),
        "finished_at": report_finished_at.isoformat(timespec="milliseconds"),
        "duration_seconds": round(time.perf_counter() - report_start, 3),
    }
    report["report_time"] = report_time
    save_quality_report_chart(
        report=report,
        output_path=(
            chart_output_path
            if chart_output_path is not None
            else output_path.with_suffix(".png")
        ),
    )
    save_quality_report(report=report, output_path=output_path)
    save_quality_report_excel(
        report=report,
        output_path=(
            excel_output_path
            if excel_output_path is not None
            else output_path.with_suffix(".xlsx")
        ),
    )
    return report
