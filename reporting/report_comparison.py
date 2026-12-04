"""Compare summary metrics across generated quality reports."""

import json
import logging
from collections.abc import Iterable
from datetime import datetime
from numbers import Real
from pathlib import Path
from typing import Optional
from uuid import uuid4

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from openpyxl.chart import LineChart, Reference
from openpyxl.worksheet.worksheet import Worksheet
import pandas as pd

from config.settings import (
    COMPARISON_REPORT_DIR,
    JSON_REPORT_DIR,
    ROOT_REPORT_DIR,
)
from infrastructure.paths import (
    create_dir_path,
    get_correct_name,
    get_current_dir_path,
    get_dirname,
    get_filename,
    validate_report_output_path,
)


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
_DEFAULT_JSON_REPORT_DIR = "program"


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
        report_directory = project_path / get_dirname(
            f"{ROOT_REPORT_DIR}/{JSON_REPORT_DIR}"
        )
        paths = sorted(report_directory.rglob(_REPORT_GLOB))
        if JSON_REPORT_DIR == _DEFAULT_JSON_REPORT_DIR:
            legacy_paths = sorted(
                (project_path / get_dirname(ROOT_REPORT_DIR)).glob(
                    _REPORT_GLOB
                )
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


def setup_comparison_report(run_id: Optional[str] = None) -> Path:
    """建立本次交叉比對報表的年月及 run_id 專屬輸出路徑。"""
    now = datetime.now().astimezone()
    filename = f"quality_comparison_{now:%Y%m%d_%H%M%S}.xlsx"
    if run_id is None:
        run_id = uuid4().hex
    run_id = get_correct_name(
        name=run_id,
        pattern=r"[\w-]+",
        err_message="run_id 不合法。",
    )
    dirname = (
        f"{ROOT_REPORT_DIR}/{COMPARISON_REPORT_DIR}/{now:%Y/%m}/{run_id}"
    )
    validate_report_output_path(Path(dirname), ROOT_REPORT_DIR)
    run_directory = create_dir_path(dirname, exist_ok=False)
    return run_directory / get_filename(filename)


def _add_excel_comparison_charts(
    excel_data: pd.DataFrame,
    data_sheet: Worksheet,
    chart_sheet: Worksheet,
) -> None:
    # 從 data_sheet 取得 run_at 資料欄資料 (不含欄位標題)
    # (取得 excel_data run_id index + 1 才是 sheet 欄位索引)  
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
        # 建立折線圖物件
        chart = LineChart()
        chart.title = title
        # 指定 excel 圖表內建樣式編號
        chart.style = 13
        chart.y_axis.title = y_axis_title
        chart.x_axis.title = "執行時間"
        chart.height = 9
        chart.width = 18
        # 從 data_sheet 取得欄位資料 (含欄位標題)
        first_metric = excel_data.columns.get_loc(metrics[0]) + 1
        last_metric = excel_data.columns.get_loc(metrics[-1]) + 1
        data = Reference(
            data_sheet,
            min_col=first_metric,
            max_col=last_metric,
            min_row=1,
            max_row=data_sheet.max_row,
        )
        # 為折線圖添加資料 (使用第一列為折線名稱)
        chart.add_data(data, titles_from_data=True)
        # 指定 x 軸分類
        chart.set_categories(categories)
        # sheet 加入圖表
        chart_sheet.add_chart(chart, anchor)


def _save_matplotlib_comparison_chart(
    comparison: pd.DataFrame,
    image_path: Path,
) -> None:
    # 設置整張圖表畫布: 寬 12 吋、高 8 吋，
    # 並使用 constrained layout 自動調整子圖間距。
    figure = Figure(figsize=(12, 8), layout="constrained")
    # 負責將圖表渲染到畫布上，並提供繪圖上下文。
    FigureCanvasAgg(figure)
    # 建立兩個子圖，分別用於顯示資料筆數與品質率的趨勢。
    count_axis, rate_axis = figure.subplots(2, 1)
    # 設定 x 軸的刻度位置與標籤，使用執行時間作為標籤。
    # 取得 comparison DataFrame 的索引位置，並將 run_at 欄位轉換為字串列表作為標籤。
    positions = range(len(comparison))
    labels = comparison["run_at"].map(str).tolist()
    # 第一個子圖繪製資料筆數的趨勢線，使用圓形標記點。
    for metric in _COUNT_METRICS:
        count_axis.plot(
            positions,
            comparison[metric],
            marker="o",
            label=metric.replace("_", " "),
        )
    count_axis.set_title("Record Counts per Run")
    count_axis.set_ylabel("Records")
    # 顯示圖例，並啟用網格線以提高可讀性。
    count_axis.legend()
    count_axis.grid(True, alpha=0.3)

    # 第二個子圖繪製品質率的趨勢線，使用圓形標記點。
    for metric in _RATE_METRICS:
        rate_axis.plot(
            positions,
            comparison[metric],
            marker="o",
            label=metric.replace("_", " "),
        )
    rate_axis.set_title("Quality Rates per Run")
    rate_axis.set_ylabel("Percent")
    # 設定 y 軸的範圍為 0 到 100，以百分比表示品質率。
    rate_axis.set_ylim(0, 100)
    rate_axis.legend()
    rate_axis.grid(True, alpha=0.3)

    # 設定 x 軸的刻度位置與標籤，並將標籤旋轉 45 度以避免重疊。
    # ha = horizontal alignment，將標籤靠右對齊。
    for axis in (count_axis, rate_axis):
        axis.set_xticks(list(positions), labels, rotation=45, ha="right")
        axis.set_xlabel("Run time")

    # 儲存圖表為 PNG 圖像，設定解析度為 150 dpi，以確保圖像清晰。
    # dpi = dots per inch，表示每英吋的像素點數，數值越高圖像越清晰。
    # 12*150 = 1800，8*150 = 1200，圖像尺寸為 1800x1200 像素。
    figure.savefig(image_path, dpi=150)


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
    # 集合差集運算，找出缺少的欄位
    missing_columns = required_columns - set(comparison.columns)
    if missing_columns:
        raise ValueError(
            "Comparison is missing required columns: "
            + ", ".join(sorted(missing_columns))
        )

    # Path object 的 with_suffix() 方法會回傳一個新的 Path 物件，並將檔案副檔名改為指定的值。
    excel_path = output_path.with_suffix(".xlsx")
    image_path = excel_path.with_suffix(".png")
    excel_path = validate_report_output_path(
        excel_path,
        ROOT_REPORT_DIR,
        must_not_exist=True,
    )
    image_path = validate_report_output_path(
        image_path,
        ROOT_REPORT_DIR,
        must_not_exist=True,
    )
    excel_path.parent.mkdir(parents=True, exist_ok=True)

    # 將 comparison DataFrame 複製一份，避免修改原始資料。
    # 預設 deep=True ， 對於 python 物件欄位中的巢狀可變物件，不代表所有內部物件都會遞迴複製。
    excel_data = comparison.copy()
    # 將 run_at 欄位的 datetime 物件轉換為字串，以便在 Excel 中正確顯示。
    excel_data["run_at"] = excel_data["run_at"].map(str)
    try:
        # pandas 的 ExcelWriter 物件可以將 DataFrame 寫入 Excel 檔案，並支援多個工作表。
        with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
            # 將 DataFrame 寫入 Excel 工作表
            excel_data.to_excel(writer, sheet_name="比較資料", index=False)
            # 取得資料表
            data_sheet = writer.sheets["比較資料"]
            # 凍結欄位
            data_sheet.freeze_panes = "A2"
            # 設置欄位篩選
            data_sheet.auto_filter.ref = data_sheet.dimensions

            chart_sheet = writer.book.create_sheet("趨勢圖")
            _add_excel_comparison_charts(excel_data, data_sheet, chart_sheet)

        _save_matplotlib_comparison_chart(comparison, image_path)
    except OSError:
        logging.exception("品質報表交叉比對檔案儲存失敗。")
        raise

    logging.info(
        "品質報表交叉比對已儲存：%s、%s",
        excel_path,
        image_path,
    )
    return excel_path, image_path


def create_quality_report_comparison(
    run_id: Optional[str] = None,
) -> Optional[tuple[Path, Path]]:
    """讀取歷史報表並輸出交叉比對 Excel 與圖表。"""
    if run_id is None:
        run_id = uuid4().hex
    try:
        comparison = compare_quality_reports()
    except InsufficientReportsError as exc:
        logging.info("略過交叉比對：%s", exc)
        return None

    return save_quality_report_comparison(
        comparison=comparison,
        output_path=setup_comparison_report(run_id),
    )
