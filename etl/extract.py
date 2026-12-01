# 從 PostgreSQL 擷取訂單資料。

import pandas as pd
from psycopg import Connection
from psycopg.rows import TupleRow


FETCH_BATCH_SIZE = 10_000


def extract_orders(conn: Connection[TupleRow]) -> pd.DataFrame:
    """分批執行訂單查詢，並將資料庫欄位名稱轉為 DataFrame 欄位。"""
    query = """
        SELECT
            order_item_id,
            order_id,
            unit_price,
            quantity,
            status
        FROM public.orders
        ORDER BY order_item_id;
    """

    with conn.cursor(name="extract_orders") as cur:
        cur.execute(query)
        columns = [description.name for description in cur.description]

        def iter_rows():
            while batch := cur.fetchmany(FETCH_BATCH_SIZE):
                yield from batch

        return pd.DataFrame.from_records(iter_rows(), columns=columns)
