from unittest.mock import MagicMock, patch

import pytest
import pandas as pd

from etl.load import load_issues


@pytest.fixture
def load_mocks():
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    return connection, cursor


def test_empty_issues_do_not_open_a_cursor(load_mocks):
    connection, _ = load_mocks
    issues = pd.DataFrame()

    with patch("etl.load.logging.info") as log_info:
        result = load_issues(connection, issues, "run-123")

    assert result == 0
    connection.cursor.assert_not_called()
    log_info.assert_called_once_with("沒有異常資料需要寫入。")


def test_inserts_issue_records_and_returns_inserted_count(load_mocks):
    connection, cursor = load_mocks
    issues = pd.DataFrame(
        [
            {
                "order_item_id": 1,
                "order_id": 101,
                "issue_type": "Invalid Quantity",
                "issue_description": "Quantity must be greater than zero",
            },
            {
                "order_item_id": 2,
                "order_id": 102,
                "issue_type": "Cancelled Order",
                "issue_description": "Order has been cancelled",
            },
        ]
    )
    cursor.rowcount = 2

    result = load_issues(connection, issues, "run-123")

    assert result == 2
    cursor.executemany.assert_called_once()
    query, records = cursor.executemany.call_args.args
    assert "INSERT INTO public.data_quality_issue_log" in query
    assert "ON CONFLICT (order_item_id, issue_type)" in query
    assert records == [
        (
            1,
            101,
            "Invalid Quantity",
            "Quantity must be greater than zero",
            "run-123",
        ),
        (
            2,
            102,
            "Cancelled Order",
            "Order has been cancelled",
            "run-123",
        ),
    ]
