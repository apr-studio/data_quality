-- ETL 執行前置檢查：確認連線環境、資料表及資料筆數。
-- 請先確認資料庫名稱及使用者符合 .env.local 的 DB_NAME、DB_USER。

-- 1. 資料庫連線上下文
SELECT
    current_database() AS database_name,
    current_user AS database_user,
    current_schema() AS current_schema,
    CASE
        WHEN current_schema() = 'public' THEN 'OK'
        ELSE 'CHECK'
    END AS schema_status,
    current_setting('server_version') AS server_version;

-- 2. 列出目前可見的非系統資料表及檢視表
SELECT
    table_schema,
    table_name,
    table_type
FROM information_schema.tables
WHERE table_schema NOT IN (
    'pg_catalog',
    'information_schema'
)
ORDER BY table_schema, table_name;

-- 3. 確認 ETL 使用的必要資料表存在
WITH required_tables (table_schema, table_name) AS (
    VALUES
        ('public', 'orders'),
        ('public', 'data_quality_issue_log')
)
SELECT
    required_tables.table_schema,
    required_tables.table_name,
    CASE
        WHEN information_schema.tables.table_name IS NOT NULL THEN 'OK'
        ELSE 'MISSING'
    END AS check_status
FROM required_tables
LEFT JOIN information_schema.tables
    ON information_schema.tables.table_schema = required_tables.table_schema
    AND information_schema.tables.table_name = required_tables.table_name
    AND information_schema.tables.table_type = 'BASE TABLE'
ORDER BY required_tables.table_schema, required_tables.table_name;

-- 4. 必要資料表存在後，再執行精確筆數檢查（大型資料表可能需要較長時間）
SELECT COUNT(*) AS orders_row_count
FROM public.orders;

SELECT COUNT(*) AS data_quality_issue_log_row_count
FROM public.data_quality_issue_log;
