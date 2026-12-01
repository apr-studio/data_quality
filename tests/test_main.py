import unittest
from unittest.mock import MagicMock, patch

from infrastructure.database import DatabaseConnectionError
from main import main


class MainTests(unittest.TestCase):
    def test_database_connection_error_is_logged(self):
        error = DatabaseConnectionError("無法連線 PostgreSQL")

        with (
            patch("main.setup_logging"),
            patch("main.get_connection", side_effect=error),
            patch("main.logging.exception") as log_exception,
            patch("main.logging.info") as log_info,
        ):
            with self.assertRaises(DatabaseConnectionError):
                main()

        log_exception.assert_called_once_with(
            "Pipeline 啟動失敗：%s",
            error,
        )
        self.assertTrue(
            any(
                call.args == ("Pipeline 結束。",)
                for call in log_info.call_args_list
            )
        )

    def test_connection_is_closed_when_pipeline_fails(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection

        with (
            patch("main.setup_logging"),
            patch("main.get_connection", return_value=connection),
            patch("main.run_pipeline", side_effect=RuntimeError("pipeline failed")),
            patch("main.logging.info"),
        ):
            with self.assertRaisesRegex(RuntimeError, "pipeline failed"):
                main()

        connection.__exit__.assert_called_once()

    def test_pipeline_connection_error_is_not_logged_as_startup_failure(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        error = DatabaseConnectionError("pipeline connection failure")

        with (
            patch("main.setup_logging"),
            patch("main.get_connection", return_value=connection),
            patch("main.run_pipeline", side_effect=error),
            patch("main.logging.exception") as log_exception,
            patch("main.logging.info"),
        ):
            with self.assertRaises(DatabaseConnectionError):
                main()

        log_exception.assert_not_called()
        connection.__exit__.assert_called_once()


if __name__ == "__main__":
    unittest.main()
