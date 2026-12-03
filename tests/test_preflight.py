import unittest
from unittest.mock import MagicMock, patch

from etl.preflight import DatabasePreflightError, check_database_preflight


class DatabasePreflightTests(unittest.TestCase):
    def setUp(self):
        database_patcher = patch("etl.preflight.DB_NAME", "python_db")
        user_patcher = patch("etl.preflight.DB_USER", "python_user")
        database_patcher.start()
        user_patcher.start()
        self.addCleanup(database_patcher.stop)
        self.addCleanup(user_patcher.stop)

        self.connection = MagicMock()
        self.cursor = self.connection.cursor.return_value.__enter__.return_value
        self.cursor.fetchone.side_effect = [
            ("python_db", "python_user", "python_user", "public", "18.0"),
            (True, True),
            (True,),
        ]
        self.cursor.fetchall.side_effect = [
            [("orders",), ("data_quality_issue_log",)],
            [
                ("orders", "order_item_id"),
                ("orders", "order_id"),
                ("orders", "unit_price"),
                ("orders", "quantity"),
                ("orders", "status"),
                ("data_quality_issue_log", "order_item_id"),
                ("data_quality_issue_log", "order_id"),
                ("data_quality_issue_log", "issue_type"),
                ("data_quality_issue_log", "issue_description"),
                ("data_quality_issue_log", "run_id"),
            ],
        ]

    def test_accepts_expected_database_objects_and_permissions(self):
        check_database_preflight(self.connection)

        self.assertEqual(self.cursor.execute.call_count, 5)

    def test_rejects_unexpected_database_before_inspecting_tables(self):
        self.cursor.fetchone.side_effect = [
            ("wrong_db", "python_user", "python_user", "public", "18.0")
        ]

        with self.assertRaisesRegex(DatabasePreflightError, "資料庫應為"):
            check_database_preflight(self.connection)

        self.cursor.execute.assert_called_once()

    def test_rejects_missing_required_table(self):
        self.cursor.fetchall.side_effect = [[("orders",)]]

        with self.assertRaisesRegex(
            DatabasePreflightError,
            "public.data_quality_issue_log",
        ):
            check_database_preflight(self.connection)

    def test_rejects_missing_required_column(self):
        self.cursor.fetchall.side_effect = [
            [("orders",), ("data_quality_issue_log",)],
            [
                ("orders", "order_item_id"),
                ("orders", "order_id"),
                ("orders", "quantity"),
                ("orders", "status"),
                ("data_quality_issue_log", "order_item_id"),
                ("data_quality_issue_log", "order_id"),
                ("data_quality_issue_log", "issue_type"),
                ("data_quality_issue_log", "issue_description"),
                ("data_quality_issue_log", "run_id"),
            ],
        ]

        with self.assertRaisesRegex(
            DatabasePreflightError,
            "public.orders.unit_price",
        ):
            check_database_preflight(self.connection)

    def test_rejects_missing_insert_permission(self):
        self.cursor.fetchone.side_effect = [
            ("python_db", "python_user", "python_user", "public", "18.0"),
            (True, False),
        ]

        with self.assertRaisesRegex(DatabasePreflightError, "缺少 ETL 必要權限"):
            check_database_preflight(self.connection)

    def test_rejects_missing_unique_index(self):
        self.cursor.fetchone.side_effect = [
            ("python_db", "python_user", "python_user", "public", "18.0"),
            (True, True),
            (False,),
        ]

        with self.assertRaisesRegex(DatabasePreflightError, "缺少"):
            check_database_preflight(self.connection)


if __name__ == "__main__":
    unittest.main()
