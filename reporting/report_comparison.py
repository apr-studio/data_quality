"""Compare summary metrics across generated quality reports."""

import json
import logging
from collections.abc import Iterable
from datetime import datetime
from numbers import Real
from pathlib import Path
from typing import Optional

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from openpyxl.chart import LineChart, Reference
import pandas as pd

from config.settings import COMPARISON_REPORT_DIR, JSON_REPORT_DIR
from infrastructure.paths import create_file_path, get_current_dir_path, get_dirname


_METRIC_FIELDS = {
    "total_records": ("summary", "total_records"),
    "valid_records": ("summary", "valid_records"),
    "invalid_records": ("summary", "invalid_records"),
    "issue_count": ("summary", "issue_count"),
    "valid_rate": ("quality_rates", "valid_rate"),
    "invalid_rate": ("quality_rates", "invalid_rate"),
    "inserted_count": ("load_statistics", "inserted_count"),
}
_COUNT_METRICS = (
    "total_records",
    "valid_records",
    "invalid_records",
    "issue_count",
)
_RATE_METRICS = ("valid_rate", "invalid_rate")
_REPORT_GLOB = "data_quality_*.json"
_DEFAULT_JSON_REPORT_DIR = "reports/program"


class InsufficientReportsError(ValueError):
    """Raised when there are not enough usable reports to compare."""


def _get_report_timestamp(report: dict, path: Path) -> Optional[datetime]:
    for field in ("processing_time", "report_time"):
        timing = report.get(field)
        if timing is None:
            continue
        if not isinstance(timing, dict):
            raise ValueError(f"Report {field} must be an object: {path}")

        started_at = timing.get("started_at")
        if started_at is None:
            continue
        if not isinstance(started_at, str):
            raise ValueError(
                f"Report {field}.started_at must be a string: {path}"
            )
        try:
            run_at = datetime.fromisoformat(started_at)
        except ValueError as exc:
            message = (
                f"Report {field}.started_at is not a valid "
                f"ISO timestamp: {path}"
            )
            raise ValueError(message) from exc
        if run_at.utcoffset() is None:
            raise ValueError(
                f"Report {field}.started_at must include a timezone: {path}"
            )
        return run_at

    logging.warning(
        "Skipping report without processing_time.started_at or "
        "report_time.started_at: %s",
        path,
    )
    return None


def compare_quality_reports(
    report_paths: Optional[Iterable[Path]] = None,
) -> pd.DataFrame:
    """依執行時間比較報表；未指定路徑時遞迴讀取設定的 JSON 報表目錄。"""
    if report_paths is None:
        project_path = get_current_dir_path()
        report_directory = project_path / get_dirname(JSON_REPORT_DIR)
        paths = sorted(report_directory.rglob(_REPORT_GLOB))
        if JSON_REPORT_DIR == _DEFAULT_JSON_REPORT_DIR:
            legacy_paths = sorted(
                (project_path / "reports").glob(_REPORT_GLOB)
            )
            paths_by_name = {path.name: path for path in legacy_paths}
            paths_by_name.update({path.name: path for path in paths})
            paths = sorted(paths_by_name.values())
    else:
        paths = list(report_paths)

    if len(paths) < 2:
        raise InsufficientReportsError("At least two report paths are required.")

    rows = []
    for path in paths:
        with path.open(encoding="utf-8") as file:
            report = json.load(file)
        if not isinstance(report, dict):
            raise ValueError(f"Report must contain a JSON object: {path}")

        try:
            metrics = {
                name: report[section][field]
                for name, (section, field) in _METRIC_FIELDS.items()
            }
        except (KeyError, TypeError) as exc:
            raise ValueError(f"Report is missing required fields: {path}") from exc

        run_at = _get_report_timestamp(report, path)
        if run_at is None:
            continue

        for name, value in metrics.items():
            if isinstance(value, bool) or not isinstance(value, Real):
                raise ValueError(f"Report metric {name} must be numeric: {path}")

        rows.append({
            "report_file": path.name,
            "run_at": run_at,
            **metrics,
        })

    if len(rows) < 2:
        raise InsufficientReportsError(
            "At least two reports with timestamps are required."
        )

    comparison = pd.DataFrame(rows).sort_values("run_at").reset_index(drop=True)
    for metric in _METRIC_FIELDS:
        comparison[f"{metric}_change"] = comparison[metric].diff()
    return comparison


def setup_comparison_report() -> Path:
    """建立本次交叉比對 Excel 報表的年月目錄及輸出路徑。"""
    now = datetime.now().astimezone()
    filename = f"quality_comparison_{now:%Y%m%d_%H%M%S}.xlsx"
    dirname = f"{COMPARISON_REPORT_DIR}/{now:%Y/%m}"
    return create_file_path(dirname=dirname, filename=filename)


def save_quality_report_comparison(
    comparison: pd.DataFrame,
    output_path: Path,
) -> tuple[Path, Path]:
    """儲存交叉比對 Excel（含趨勢圖）及 PNG 圖表。"""
    if not isinstance(comparison, pd.DataFrame):
        raise ValueError("Comparison must be a pandas DataFrame.")
    if not isinstance(output_path, Path):
        raise ValueError("Output path must be a Path object.")
    if comparison.empty:
        raise ValueError("Comparison must contain at least one report.")

    required_columns = {"run_at", *_METRIC_FIELDS}
    missing_columns = required_columns - set(comparison.columns)
    if missing_columns:
        raise ValueError(
            "Comparison is missing required columns: "
            + ", ".join(sorted(missing_columns))
        )

    excel_path = output_path.with_suffix(".xlsx")
    image_path = excel_path.with_suffix(".png")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    excel_data = comparison.copy()
    excel_data["run_at"] = excel_data["run_at"].map(str)
    try:
        with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
            excel_data.to_excel(writer, sheet_name="比較資料", index=False)
            data_sheet = writer.sheets["比較資料"]
            data_sheet.freeze_panes = "A2"
            data_sheet.auto_filter.ref = data_sheet.dimensions

            chart_sheet = writer.book.create_sheet("趨勢圖")
            categories = Reference(
                data_sheet,
                min_col=excel_data.columns.get_loc("run_at") + 1,
                min_row=2,
                max_row=data_sheet.max_row,
            )
            for title, metrics, anchor, y_axis_title in (
                ("資料筆數趨勢", _COUNT_METRICS, "A1", "筆數"),
                ("品質率趨勢", _RATE_METRICS, "A20", "百分比"),
            ):
                chart = LineChart()
                chart.title = title
                chart.style = 13
                chart.y_axis.title = y_axis_title
                chart.x_axis.title = "執行時間"
                chart.height = 9
                chart.width = 18
                first_metric = excel_data.columns.get_loc(metrics[0]) + 1
                last_metric = excel_data.columns.get_loc(metrics[-1]) + 1
                data = Reference(
                    data_sheet,
                    min_col=first_metric,
                    max_col=last_metric,
                    min_row=1,
                    max_row=data_sheet.max_row,
                )
                chart.add_data(data, titles_from_data=True)
                chart.set_categories(categories)
                chart_sheet.add_chart(chart, anchor)

        figure = Figure(figsize=(12, 8), layout="constrained")
        FigureCanvasAgg(figure)
        count_axis, rate_axis = figure.subplots(2, 1)
        positions = range(len(comparison))
        labels = comparison["run_at"].map(str).tolist()
        for metric in _COUNT_METRICS:
            count_axis.plot(
                positions,
                comparison[metric],
                marker="o",
                label=metric.replace("_", " "),
            )
        count_axis.set_title("Record Counts per Run")
        count_axis.set_ylabel("Records")
        count_axis.legend()
        count_axis.grid(True, alpha=0.3)

        for metric in _RATE_METRICS:
            rate_axis.plot(
                positions,
                comparison[metric],
                marker="o",
                label=metric.replace("_", " "),
            )
        rate_axis.set_title("Quality Rates per Run")
        rate_axis.set_ylabel("Percent")
        rate_axis.set_ylim(0, 100)
        rate_axis.legend()
        rate_axis.grid(True, alpha=0.3)

        for axis in (count_axis, rate_axis):
            axis.set_xticks(list(positions), labels, rotation=45, ha="right")
            axis.set_xlabel("Run time")
        figure.savefig(image_path, dpi=150)
    except OSError:
        logging.exception("品質報表交叉比對檔案儲存失敗。")
        raise

    logging.info(
        "品質報表交叉比對已儲存：%s、%s",
        excel_path,
        image_path,
    )
    return excel_path, image_path


def create_quality_report_comparison() -> Optional[tuple[Path, Path]]:
    """讀取歷史報表並輸出交叉比對 Excel 與圖表。"""
    try:
        comparison = compare_quality_reports()
    except InsufficientReportsError as exc:
        logging.info("略過交叉比對：%s", exc)
        return None

    return save_quality_report_comparison(
        comparison=comparison,
        output_path=setup_comparison_report(),
    )
