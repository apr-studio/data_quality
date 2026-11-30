import unittest
from unittest.mock import patch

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


if __name__ == "__main__":
    unittest.main()
