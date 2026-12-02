from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from etl.extract import extract_orders


@pytest.fixture
def extract_mocks():
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.description = [
        SimpleNamespace(name="order_item_id"),
        SimpleNamespace(name="order_id"),
        SimpleNamespace(name="unit_price"),
        SimpleNamespace(name="quantity"),
        SimpleNamespace(name="status"),
    ]
    return connection, cursor


def test_extracts_rows_with_database_column_names(extract_mocks):
    connection, cursor = extract_mocks
    cursor.fetchmany.side_effect = [
            [(2, 102, 3.5, 1, "Completed")],
            [(1, 101, 2.0, 4, "Completed")],
            [],
        ]

    result = extract_orders(connection)

    assert cursor.fetchmany.call_count == 3
    assert all(call.args == (10_000,) for call in cursor.fetchmany.call_args_list)
    assert result.columns.tolist() == [
        "order_item_id",
        "order_id",
        "unit_price",
        "quantity",
        "status",
    ]
    assert result.to_dict("records") == [
        {
            "order_item_id": 2,
            "order_id": 102,
            "unit_price": 3.5,
            "quantity": 1,
            "status": "Completed",
        },
        {
            "order_item_id": 1,
            "order_id": 101,
            "unit_price": 2.0,
            "quantity": 4,
            "status": "Completed",
        },
    ]


def test_extracts_empty_result_with_database_columns(extract_mocks):
    connection, cursor = extract_mocks
    cursor.fetchmany.return_value = []

    result = extract_orders(connection)

    assert result.empty
    assert result.columns.tolist() == [
        "order_item_id",
        "order_id",
        "unit_price",
        "quantity",
        "status",
    ]


def test_queries_orders_in_item_id_order(extract_mocks):
    connection, cursor = extract_mocks
    cursor.fetchmany.return_value = []

    extract_orders(connection)

    connection.cursor.assert_called_once_with(name="extract_orders")
    cursor.execute.assert_called_once()
    query = cursor.execute.call_args.args[0]
    assert "FROM public.orders" in query
    for column in (
        "order_item_id",
        "order_id",
        "unit_price",
        "quantity",
        "status",
    ):
        assert column in query
    assert "ORDER BY order_item_id" in query
