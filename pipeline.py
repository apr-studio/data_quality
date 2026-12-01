# ETL Pipeline 的主要編排流程。

import logging
import time
from datetime import datetime
from pathlib import Path

from psycopg import Connection
from psycopg.rows import TupleRow

from etl.extract import extract_orders
from etl.load import load_issues
from quality.rules import transform_orders
from reporting.quality_report import (
    ProcessingTime,
    create_quality_report,
    setup_report_paths,
)


def run_pipeline(conn: Connection[TupleRow], run_id: str) -> dict:
    """依序執行 ETL 並產生本次執行的品質報表。"""
    start_time = time.perf_counter()
    started_at = datetime.now().astimezone().isoformat(timespec="milliseconds")
    report_paths: tuple[Path, ...] = ()
    logging.info("Pipeline 開始執行。")

    try:
        with conn.transaction():
            logging.info("資料庫連線成功。")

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
            json_report_path, excel_report_path = setup_report_paths(run_id)
            output_paths = (json_report_path, excel_report_path)
            if any(path.exists() for path in output_paths):
                raise FileExistsError(
                    "Report output already exists; refusing to overwrite it."
                )
            report_paths = output_paths
            report = create_quality_report(
                df=df,
                valid_df=valid_df,
                issue_df=issue_df,
                inserted_count=inserted_count,
                output_path=json_report_path,
                processing_time=processing_time,
                excel_output_path=excel_report_path,
            )

        logging.info("Pipeline 執行完成。")
        return report

    except Exception as exc:
        logging.exception("Pipeline 執行失敗：%s", exc)
        for report_path in report_paths:
            try:
                report_path.unlink(missing_ok=True)
            except OSError:
                logging.exception(
                    "無法移除失敗執行產生的報表：%s",
                    report_path,
                )
        raise
    finally:
        elapsed_time = time.perf_counter() - start_time
        logging.info("Pipeline 執行時間：%.2f 秒", elapsed_time)
