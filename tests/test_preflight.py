from unittest.mock import MagicMock

import pytest

from etl.preflight import DatabasePreflightError, check_database_preflight


@pytest.fixture
def database_cursor(monkeypatch):
    monkeypatch.setattr("etl.preflight.DB_NAME", "python_db")
    monkeypatch.setattr("etl.preflight.DB_USER", "python_user")

    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [
        ("python_db", "python_user", "python_user", "public", "18.0"),
        (True, True),
        (True,),
    ]
    cursor.fetchall.side_effect = [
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
    return connection, cursor


def test_accepts_expected_database_objects_and_permissions(database_cursor):
    connection, cursor = database_cursor

    check_database_preflight(connection)

    assert cursor.execute.call_count == 5


def test_rejects_unexpected_database_before_inspecting_tables(database_cursor):
    connection, cursor = database_cursor
    cursor.fetchone.side_effect = [
        ("wrong_db", "python_user", "python_user", "public", "18.0")
    ]

    with pytest.raises(DatabasePreflightError, match="資料庫應為"):
        check_database_preflight(connection)

    cursor.execute.assert_called_once()


def test_rejects_missing_required_table(database_cursor):
    connection, cursor = database_cursor
    cursor.fetchall.side_effect = [[("orders",)]]

    with pytest.raises(DatabasePreflightError, match="public.data_quality_issue_log"):
        check_database_preflight(connection)


def test_rejects_missing_required_column(database_cursor):
    connection, cursor = database_cursor
    cursor.fetchall.side_effect = [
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

    with pytest.raises(DatabasePreflightError, match="public.orders.unit_price"):
        check_database_preflight(connection)


def test_rejects_missing_insert_permission(database_cursor):
    connection, cursor = database_cursor
    cursor.fetchone.side_effect = [
        ("python_db", "python_user", "python_user", "public", "18.0"),
        (True, False),
    ]

    with pytest.raises(DatabasePreflightError, match="缺少 ETL 必要權限"):
        check_database_preflight(connection)


def test_rejects_missing_unique_index(database_cursor):
    connection, cursor = database_cursor
    cursor.fetchone.side_effect = [
        ("python_db", "python_user", "python_user", "public", "18.0"),
        (True, True),
        (False,),
    ]

    with pytest.raises(DatabasePreflightError, match="缺少"):
        check_database_preflight(connection)
