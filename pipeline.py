# ETL Pipeline 的主要編排流程。

import logging
import shutil
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd
from psycopg import Connection
from psycopg.rows import TupleRow

from etl.extract import extract_orders
from etl.load import load_issues
from etl.preflight import check_database_preflight
from quality.rules import transform_orders
from reporting.quality_report import (
    ProcessingTime,
    create_quality_report,
    setup_report_paths,
)


@dataclass(frozen=True)
class _ETLResults:
    df: pd.DataFrame
    valid_df: pd.DataFrame
    issue_df: pd.DataFrame
    inserted_count: int
    processing_time: ProcessingTime


def _run_etl_stages(
    conn: Connection[TupleRow],
    run_id: str,
    start_time: float,
    started_at: str,
) -> _ETLResults:
    """執行擷取、轉換及載入，並整理階段耗時。"""
    stage_start = time.perf_counter()
    df = extract_orders(conn)
    extract_seconds = time.perf_counter() - stage_start
    logging.info("原始資料筆數：%s", len(df))

    stage_start = time.perf_counter()
    valid_df, issue_df = transform_orders(df)
    transform_seconds = time.perf_counter() - stage_start
    logging.info("有效資料筆數：%s", len(valid_df))
    logging.info("異常資料筆數：%s", len(issue_df))

    stage_start = time.perf_counter()
    inserted_count = load_issues(conn, issue_df, run_id)
    load_seconds = time.perf_counter() - stage_start
    logging.info("資料載入完成！")
    logging.info("本次新增異常紀錄：%s", inserted_count)

    processing_time: ProcessingTime = {
        "started_at": started_at,
        "finished_at": datetime.now().astimezone().isoformat(
            timespec="milliseconds"
        ),
        "duration_seconds": round(time.perf_counter() - start_time, 3),
        "stages": {
            "extract_seconds": round(extract_seconds, 3),
            "transform_seconds": round(transform_seconds, 3),
            "load_seconds": round(load_seconds, 3),
        },
    }
    return _ETLResults(
        df=df,
        valid_df=valid_df,
        issue_df=issue_df,
        inserted_count=inserted_count,
        processing_time=processing_time,
    )


def _remove_partial_reports(report_directories: tuple[Path, ...]) -> None:
    for report_directory in report_directories:
        try:
            shutil.rmtree(report_directory)
        except FileNotFoundError:
            pass
        except OSError:
            logging.exception(
                "無法移除失敗執行產生的報表資料夾：%s",
                report_directory,
            )


def run_pipeline(conn: Connection[TupleRow], run_id: str) -> dict:
    """依序執行 ETL 並產生本次執行的品質報表。"""
    start_time = time.perf_counter()
    started_at = datetime.now().astimezone().isoformat(timespec="milliseconds")
    report_directories: tuple[Path, ...] = ()
    logging.info("Pipeline 開始執行。")

    try:
        with conn.transaction():
            logging.info("資料庫連線成功。")
            check_database_preflight(conn)
            etl_results = _run_etl_stages(
                conn=conn,
                run_id=run_id,
                start_time=start_time,
                started_at=started_at,
            )
            (
                json_report_path,
                excel_report_path,
                chart_report_path,
            ) = setup_report_paths(run_id)
            report_directories = tuple(
                dict.fromkeys(
                    (json_report_path.parent, excel_report_path.parent)
                )
            )
            output_paths = (
                json_report_path,
                excel_report_path,
                chart_report_path,
            )
            if any(path.exists() for path in output_paths):
                raise FileExistsError(
                    "Report output already exists; refusing to overwrite it."
                )
            report = create_quality_report(
                df=etl_results.df,
                valid_df=etl_results.valid_df,
                issue_df=etl_results.issue_df,
                inserted_count=etl_results.inserted_count,
                output_path=json_report_path,
                processing_time=etl_results.processing_time,
                excel_output_path=excel_report_path,
                chart_output_path=chart_report_path,
            )

        logging.info("Pipeline 執行完成。")
        return report

    except Exception as exc:
        logging.exception("Pipeline 執行失敗：%s", exc)
        if report_directories:
            _remove_partial_reports(report_directories)
        raise
    finally:
        elapsed_time = time.perf_counter() - start_time
        logging.info("Pipeline 執行時間：%.2f 秒", elapsed_time)
