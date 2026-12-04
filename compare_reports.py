"""跨次品質報表比較的獨立命令列入口。"""

import logging
from uuid import uuid4

from rich.text import Text

from config.settings import CONSOLE_RUN_ID_MODE, OMIT_REPEATED_TIMES
from logging_setup.setup import LOGGING_END, setup_logging
from reporting.report_comparison import create_quality_report_comparison


def main() -> None:
    """初始化日誌並獨立產生跨次比較報表。"""
    run_id = uuid4().hex
    setup_logging(
        run_id,
        omit_repeated_times=OMIT_REPEATED_TIMES,
        run_id_mode=CONSOLE_RUN_ID_MODE,
    )

    if CONSOLE_RUN_ID_MODE == "once":
        logging.info(
            f"Run ID： {run_id}",
            extra={
                "console_renderable": Text.assemble(
                    ("Run ID: ", "green"),
                    (run_id, "bold yellow"),
                )
            },
        )

    try:
        create_quality_report_comparison(run_id)
    finally:
        logging.info("跨次報表比較流程結束。")
        logging.info(LOGGING_END, extra={"raw_message": True})


if __name__ == "__main__":
    main()
