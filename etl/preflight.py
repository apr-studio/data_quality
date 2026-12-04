# 執行 ETL 前確認資料庫環境及必要物件。

import logging

from psycopg import Connection
from psycopg.rows import TupleRow

from config.settings import DB_NAME, DB_USER


REQUIRED_COLUMNS: dict[str, frozenset[str]] = {
    "orders": frozenset(
        {"order_item_id", "order_id", "unit_price", "quantity", "status"}
    ),
    "data_quality_issue_log": frozenset(
        {"order_item_id", "order_id", "issue_type", "issue_description", "run_id"}
    ),
}


class DatabasePreflightError(RuntimeError):
    """資料庫環境或 ETL 必要條件檢查失敗。"""


def check_database_preflight(conn: Connection[TupleRow]) -> None:
    """確認 ETL 連線環境、資料表結構、權限及異常索引均符合需求。"""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                current_database(),
                session_user,
                current_user,
                current_schema(),
                current_setting('server_version');
            """
        )
        context = cur.fetchone()
        if context is None:
            raise DatabasePreflightError("無法讀取資料庫連線資訊。")

        database_name, session_user, current_user, current_schema, server_version = (
            context
        )
        logging.info(
            "資料庫環境：database=%s, session_user=%s, current_user=%s, "
            "schema=%s, PostgreSQL=%s",
            database_name,
            session_user,
            current_user,
            current_schema,
            server_version,
        )

        mismatches = []
        if database_name != DB_NAME:
            mismatches.append(f"資料庫應為 {DB_NAME!r}，實際為 {database_name!r}")
        if session_user != DB_USER:
            mismatches.append(f"連線使用者應為 {DB_USER!r}，實際為 {session_user!r}")
        if mismatches:
            raise DatabasePreflightError("；".join(mismatches))

        required_table_names = list(REQUIRED_COLUMNS)
        cur.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
                AND table_type = 'BASE TABLE'
                AND table_name::text = ANY(%s);
            """,
            (required_table_names,),
        )
        existing_tables = {row[0] for row in cur.fetchall()}
        missing_tables = set(required_table_names) - existing_tables
        if missing_tables:
            raise DatabasePreflightError(
                "必要資料表不存在："
                + "、".join(f"public.{table}" for table in sorted(missing_tables))
            )

        cur.execute(
            """
            SELECT table_name, column_name
            FROM information_schema.columns
            WHERE table_schema = 'public'
                AND table_name::text = ANY(%s);
            """,
            (required_table_names,),
        )
        columns_by_table: dict[str, set[str]] = {
            table_name: set() for table_name in required_table_names
        }
        for table_name, column_name in cur.fetchall():
            columns_by_table[table_name].add(column_name)

        missing_columns = [
            f"public.{table_name}.{column_name}"
            for table_name, required_columns in REQUIRED_COLUMNS.items()
            for column_name in sorted(
                required_columns - columns_by_table[table_name]
            )
        ]
        if missing_columns:
            raise DatabasePreflightError(
                "必要資料欄位不存在：" + "、".join(missing_columns)
            )

        cur.execute(
            """
            SELECT
                has_table_privilege(current_user, 'public.orders', 'SELECT'),
                has_table_privilege(
                    current_user,
                    'public.data_quality_issue_log',
                    'INSERT'
                );
            """
        )
        privileges = cur.fetchone()
        if privileges is None or not all(privileges):
            raise DatabasePreflightError(
                "資料庫使用者缺少 ETL 必要權限："
                "public.orders 需 SELECT，"
                "public.data_quality_issue_log 需 INSERT。"
            )

        cur.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM pg_index AS idx
                JOIN pg_class AS tbl ON tbl.oid = idx.indrelid
                JOIN pg_namespace AS ns ON ns.oid = tbl.relnamespace
                WHERE ns.nspname = 'public'
                    AND tbl.relname = 'data_quality_issue_log'
                    AND idx.indisunique
                    AND idx.indisvalid
                    AND idx.indpred IS NULL
                    AND idx.indnkeyatts = 2
                    AND (
                        SELECT array_agg(att.attname::text ORDER BY att.attname::text)
                        FROM unnest(idx.indkey) WITH ORDINALITY AS key(attnum, ord)
                        JOIN pg_attribute AS att
                            ON att.attrelid = idx.indrelid
                            AND att.attnum = key.attnum
                        WHERE key.ord <= idx.indnkeyatts
                    ) = ARRAY['issue_type', 'order_item_id']::text[]
            );
            """
        )
        unique_index_exists = cur.fetchone()
        if unique_index_exists is None or not unique_index_exists[0]:
            raise DatabasePreflightError(
                "public.data_quality_issue_log 缺少 "
                "order_item_id、issue_type 的有效唯一索引。"
            )

    logging.info("資料庫前置檢查通過：必要資料表、欄位、權限及唯一索引均符合需求。")
