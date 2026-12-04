# Data Quality ETL

這個專案會從 PostgreSQL 擷取訂單明細、檢查資料品質、計算營收與異常紀錄，並將結果寫回資料庫及產生品質報表。

## Pipeline 流程

1. **Preflight**：在 Extract 前自動確認連線到設定的資料庫與使用者，並檢查必要資料表、欄位、讀寫權限及異常紀錄唯一索引。PostgreSQL 版本與目前 schema 會記錄在日誌中。
2. **Extract**：使用 PostgreSQL server-side cursor，每批讀取 10,000 筆 `public.orders` 訂單資料，避免一次將查詢結果全部緩存在資料庫驅動程式中。後續流程仍會建立完整的 DataFrame，因此總記憶體用量仍會隨資料筆數增加；擷取筆數會記錄於日誌。
3. **Transform**：
   - 已完成、單價不為空且不小於零、數量大於零的明細視為有效資料。
   - 計算有效資料的營收。
   - 以下資料會建立異常紀錄：商品單價缺失、單價小於零、數量缺失或無效、訂單已取消。
4. **Load**：將異常寫入 `public.data_quality_issue_log`；唯一限制會避免重複新增。
5. **Report**：產生每次執行獨立的 JSON、Excel 品質報表與 Matplotlib PNG 圖表。

有效資料只會在轉換階段產生，不會寫回資料庫。

Pipeline 將資料庫操作放在單一交易中，並在 commit 前產生 JSON 與 Excel 報表。若操作或 commit 失敗，資料庫交易會回滾，並嘗試移除本次執行新產生的報表。資料庫與檔案系統不是同一個原子交易；若程序遭強制終止或主機中斷，仍可能留下報表檔案。

## 環境需求

- Python 3
- PostgreSQL
- 專案相依套件：見 `requirements.txt`

## 安裝

在專案根目錄建立並啟用虛擬環境：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## 環境設定

複製 `.env.example`：

```bash
cp .env.example .env.local
```

然後修改 `.env.local`：

```dotenv
DB_HOST=localhost
DB_PORT=5432
DB_NAME=db_name
DB_USER=user_name
DB_PASSWORD=你的資料庫密碼

CONSOLE_RUN_ID_MODE=once
OMIT_REPEATED_TIMES=true
```

設定的優先順序如下（由低到高）：

1. `.env`
2. `.env.local`：覆蓋 `.env` 中相同名稱的設定
3. 作業系統環境變數：優先於兩個設定檔且不會被覆蓋

因此，要由作業系統環境變數覆蓋設定檔中的值，可在執行前設定，例如：

```bash
DB_HOST=postgres.example DB_PASSWORD='你的密碼' python main.py
```

PowerShell：

```powershell
$env:DB_HOST = "postgres.example"
$env:DB_PASSWORD = "你的密碼"
python main.py
```

### 資料庫設定

| 變數 | 說明 | 預設值 |
|---|---|---|
| `DB_HOST` | PostgreSQL 主機 | `localhost` |
| `DB_PORT` | PostgreSQL 連接埠 | `5432` |
| `DB_NAME` | 資料庫名稱 | `python_db` |
| `DB_USER` | 資料庫使用者 | `python_user` |
| `DB_PASSWORD` | 資料庫密碼 | 無預設值 |
| `DB_CONNECT_TIMEOUT` | PostgreSQL 連線逾時秒數（1–300） | `10` |

密碼可以包含一般空白字元或特殊字元。含空格時建議使用雙引號：

```dotenv
DB_PASSWORD="my secret password"
```

`.env`、`.env.*` 都已列入 `.gitignore`；`.env.example` 例外並可提交。請勿將真實密碼寫入 `.env.example` 或版本控制。

### 終端機日誌設定

`CONSOLE_RUN_ID_MODE` 控制終端機中的 run ID 顯示方式：

- `once`：執行開始前印一次 `Run ID`，後續訊息不重複顯示。
- `every`：每則終端機日誌都顯示 `[run=<run_id>]`。

預設值為 `once`。

`OMIT_REPEATED_TIMES` 控制 Rich 終端機是否省略連續重複的時間：

- `true`：省略連續重複的時間（預設）。
- `false`：每則終端機訊息都顯示時間。

值只接受 `true` 或 `false`，大小寫不區分。

終端機和日誌檔都會記錄執行結果。日誌檔 `logs/pipeline.log` 的每筆紀錄都會包含 run ID；結束分隔線只顯示原始文字。

單筆日誌可用 Rich 樣式設定終端機訊息顏色；未設定的日誌維持預設顏色。顏色只套用於終端機，`logs/pipeline.log` 仍會寫入不含顏色標記的原始訊息：

```python
logging.info("資料載入完成！", extra={"console_style": "green"})
logging.info("發現異常資料", extra={"console_style": "bold yellow"})
logging.info("Pipeline 執行失敗", extra={"console_style": "bold red"})
```

若同一筆訊息需要不同顏色，可透過 `console_renderable` 提供 Rich `Text`。日誌檔仍記錄一般的純文字訊息，不會包含終端機樣式：

```python
from rich.text import Text

logging.info(
    "Pipeline 完成！新增異常紀錄：3 筆",
    extra={
        "console_renderable": Text.assemble(
            ("Pipeline 完成！", "green"),
            ("新增異常紀錄：", "white"),
            ("3 筆", "bold yellow"),
        )
    },
)
```

## 資料庫資料表

資料庫需預先建立：

- `public.orders`：至少包含 `order_item_id`、`order_id`、`unit_price`、`quantity` 和 `status`。
- `public.data_quality_issue_log`：包含 `order_item_id`、`order_id`、`issue_type`、`issue_description` 和 `run_id`。

`public.data_quality_issue_log` 的 `(order_item_id, issue_type)` 應設定唯一限制，以便重複執行時略過已存在的異常。

## 執行

確認環境設定及資料表已備妥後，在專案根目錄執行：

```bash
python main.py
```

一次執行會依序完成 Extract、Transform、Load 與 Report。每次執行新增的異常筆數會顯示於終端機；相同資料及異常類型已存在時，不會重複新增。

### macOS 執行檔

程式以 PyInstaller `--onedir` 打包後，請將 `.env.local` 放在執行檔旁邊。打包模式會以執行檔所在資料夾讀取設定，並在該處建立 `logs/` 與 `reports/`：

首次啟動時 Matplotlib 會建立字型快取，可能較久；快取會保存在使用者家目錄的 `~/.matplotlib/`，之後啟動會重用。

```bash
source .venv/bin/activate
python -m PyInstaller --clean --onedir --contents-directory data_quantity_internal --name data_quantity main.py
cp .env.local dist/data_quantity/.env.local
./dist/data_quantity/data_quantity
```

如需執行跨次報表比較，將比較工具及其 `compare_internal/` 資料夾放在主程式旁邊，讓它讀取相同的 `reports/`，並避免單檔每次啟動都解壓：

```bash
python -m PyInstaller --clean --onedir --contents-directory compare_internal --name compare_reports compare_reports.py
cp dist/compare_reports/compare_reports dist/data_quantity/compare_reports
mkdir -p dist/data_quantity/compare_internal
cp -R dist/compare_reports/compare_internal/. dist/data_quantity/compare_internal/
./dist/data_quantity/compare_reports
```

每次修改程式後都要重新打包；若重建後 `.env.local` 不在 `dist/data_quantity/`，請再複製一次。請勿分享或提交含資料庫密碼的 `.env.local`。

### 報表輸出

每次執行會建立 JSON、Excel 與 Matplotlib PNG 圖表：

```text
reports/program/YYYY/MM/<run_id>/data_quality_YYYYMMDD_<run_id>.json
reports/excel/YYYY/MM/<run_id>/data_quality_YYYYMMDD_<run_id>.xlsx
reports/program/YYYY/MM/<run_id>/data_quality_YYYYMMDD_<run_id>.png
```

JSON 報表保留供程式讀取；Excel 報表分為「摘要」與「處理時間」工作表，並提供欄位篩選；PNG 圖表呈現有效／異常資料筆數、品質率與 ETL 各階段耗時。報表資料包含原始資料筆數、有效資料筆數、異常資料筆數、異常項目數量、有效率、異常率、本次新增筆數，以及處理時間資訊。

同一次執行產生的報表會依格式分別放在 `JSON_REPORT_DIR` 與 `EXCEL_REPORT_DIR` 下相同年月及 run ID 的資料夾中。Pipeline 發生錯誤時，會移除本次執行在兩個目錄下的 run ID 資料夾及其內容；已存在的 run ID 資料夾不會被覆寫或清除。

可在 `.env.local` 以 `ROOT_REPORT_DIR` 設定報表根目錄；可使用專案目錄下任何合法的相對路徑，例如 `reports/archive` 或 `quality_output`，不限定在 `reports/` 內。為避免路徑逃逸，絕對路徑、`..` 與符號連結仍會被拒絕；儲存函式也會驗證完整輸出路徑並拒絕覆寫既有報表檔案。`JSON_REPORT_DIR`、`EXCEL_REPORT_DIR` 可設定各格式品質報表子目錄，`COMPARISON_REPORT_DIR` 可設定比較報表子目錄。品質報表會在各自子目錄下依年月及 run ID 建立資料夾。

路徑名稱只接受合法的相對目錄或檔名；不合法值會直接引發 `ValueError`，不會記錄警告後改用預設路徑。

- `valid_rate` 與 `invalid_rate` 以百分比表示並四捨五入至小數點後兩位。
- `invalid_records` 是有異常的不同 `order_item_id` 數量。
- `issue_count` 是異常紀錄總數。
- `inserted_count` 是本次實際新增到資料庫的筆數。
- `processing_time` 記錄含時區的 `started_at`、`finished_at`、總耗時 `duration_seconds`，以及 extract、transform、load 各階段的耗時（秒）。總耗時涵蓋 ETL 階段，不含報表產生與寫檔時間。
- `report_time` 記錄報表產生與寫檔的 `started_at`、`finished_at` 與獨立的 `duration_seconds`。

### 跨報表比較

跨次比較是獨立流程，不會在 `main.py` 執行 ETL 時自動啟動，也不需要資料庫連線。累積至少兩份有效報表後，在專案根目錄執行：

```bash
python compare_reports.py
```

可在 Python 程式或 Notebook 中比較多次執行的報表。比較結果會依執行時間排序，並提供各指標相對於前一份報表的差值：

```python
from reporting import (
    compare_quality_reports,
    save_quality_report_comparison,
    setup_comparison_report,
)

comparison = compare_quality_reports()
excel_path, chart_path = save_quality_report_comparison(
    comparison,
    setup_comparison_report(),
)
print(comparison.to_string(index=False))
print(f"Excel 圖表：{excel_path}")
print(f"PNG 圖表：{chart_path}")
```

未指定路徑時，會遞迴讀取 `JSON_REPORT_DIR` 下各年月資料夾的 JSON 報表。比較結果與兩張趨勢圖（資料筆數、品質率）會輸出至 `COMPARISON_REPORT_DIR/YYYY/MM/<run_id>/`，分別為含圖表的 Excel 檔與 PNG 圖片。至少需要兩份含有效時間戳的報表；比較時優先使用含時區的 `processing_time.started_at`，若沒有則使用 `report_time.started_at`。兩者皆缺少的報表會記錄警告並略過。比較前請確認報表使用相同資料範圍與品質規則。`inserted_count` 是該次新寫入資料庫的異常數，不等同於 `issue_count`。

## 測試

測試使用 Python 內建的 `unittest`，不需要連接 PostgreSQL：

```bash
python -m unittest discover -s tests -v
```

執行單一測試模組：

```bash
python -m unittest discover -s tests -p "test_transform.py" -v
python -m unittest discover -s tests -p "test_extract.py" -v
python -m unittest discover -s tests -p "test_etl_logging.py" -v
python -m unittest discover -s tests -p "test_db.py" -v
python -m unittest discover -s tests -p "test_report_comparison.py" -v
python -m unittest discover -s tests -p "test_compare_reports.py" -v
```

資料庫載入需要透過 `python main.py` 執行完整流程。

## 專案結構

```text
.
├── main.py            # Pipeline CLI 入口
├── compare_reports.py # 跨次報表比較 CLI 入口
├── pipeline.py        # ETL Pipeline 編排
├── config/
│   └── settings.py    # 環境變數設定
├── etl/
│   ├── extract.py     # 擷取訂單資料
│   └── load.py        # 寫入異常紀錄
├── quality/
│   └── rules.py       # 資料品質規則與營收計算
├── reporting/
│   ├── quality_report.py # 品質報表統計與儲存
│   └── report_comparison.py # 跨報表指標比較
├── infrastructure/
│   ├── database.py    # PostgreSQL 連線與設定驗證
│   └── paths.py       # 檔案與目錄路徑工具
├── logging_setup/
│   ├── setup.py       # 設定與啟用日誌處理器
│   ├── common.py      # 共用格式器與 run ID filter
│   ├── console_handler.py
│   └── file_handler.py
├── .env.example       # 環境設定範本
└── tests/             # unittest 測試
```
