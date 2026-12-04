# 專案輸出檔案與目錄的共用路徑工具。

import re
from pathlib import Path

from config.settings import get_project_dir


DEFAULT_DIRNAME = "default"
DEFAULT_FILENAME = "default.txt"
DEFAULT_DIR_PATTERN = r"[\w-]+(?:/[\w-]+)*"
DEFAULT_FILE_PATTERN = r"[\w.-]+"


def get_current_dir_path() -> Path:
    """取得專案或打包後執行檔所在的資料目錄。"""
    return get_project_dir()


def _validate_project_path(path: Path, project_path: Path) -> None:
    """拒絕符號連結及解析後位於專案根目錄之外的輸出路徑。"""
    try:
        relative_path = path.relative_to(project_path)
        path.resolve().relative_to(project_path.resolve())
    except ValueError as exc:
        raise ValueError("輸出路徑不得超出專案根目錄。") from exc

    current_path = project_path
    for part in relative_path.parts:
        current_path /= part
        if current_path.is_symlink():
            raise ValueError("輸出路徑不得為符號連結。")


def validate_report_output_path(
    path: Path,
    report_root: str,
    *,
    must_not_exist: bool = False,
) -> Path:
    """驗證報表路徑位於專案內專用的 reports 目錄。"""
    if not isinstance(path, Path):
        raise ValueError("輸出路徑必須是 Path 物件。")

    project_path = get_current_dir_path().resolve()
    reports_path = project_path / "reports"
    configured_root = project_path / get_dirname(report_root)
    _validate_project_path(configured_root, project_path)

    try:
        configured_root.resolve().relative_to(reports_path.resolve())
    except ValueError as exc:
        message = "ROOT_REPORT_DIR 必須位於專案的 reports 目錄內。"
        raise ValueError(message) from exc

    output_path = path if path.is_absolute() else project_path / path
    _validate_project_path(output_path, project_path)
    try:
        output_path.resolve().relative_to(configured_root.resolve())
    except ValueError as exc:
        message = "報表輸出路徑必須位於 ROOT_REPORT_DIR 內。"
        raise ValueError(message) from exc

    if must_not_exist and output_path.exists():
        raise FileExistsError(f"報表輸出檔案已存在：{output_path}")

    return output_path


def get_correct_name(
    name: str,
    pattern: str,
    err_message: str,
) -> str:
    """驗證名稱格式；無效名稱會引發 ValueError。"""
    if not isinstance(name, str):
        raise ValueError(err_message)

    if not name or name in {".", ".."} or not re.fullmatch(pattern, name):
        raise ValueError(err_message)

    return name


def get_dirname(dirname: str = DEFAULT_DIRNAME) -> str:
    """取得經過驗證的資料夾名稱；不合法時引發 ValueError。"""
    return get_correct_name(
        name=dirname,
        pattern=DEFAULT_DIR_PATTERN,
        err_message=f"資料夾名稱 '{dirname}' 不合法。",
    )


def get_filename(filename: str = DEFAULT_FILENAME) -> str:
    """取得經過驗證的檔案名稱；不合法時引發 ValueError。"""
    return get_correct_name(
        name=filename,
        pattern=DEFAULT_FILE_PATTERN,
        err_message=f"檔案名稱 '{filename}' 不合法。",
    )


def create_dir_path(
    dirname: str = DEFAULT_DIRNAME,
    *,
    exist_ok: bool = True,
) -> Path:
    """建立專案根目錄下的指定資料夾並回傳路徑。"""
    project_path = get_current_dir_path()
    dir_path = project_path / get_dirname(dirname)
    _validate_project_path(dir_path, project_path)

    dir_path.mkdir(parents=True, exist_ok=exist_ok)
    _validate_project_path(dir_path, project_path)

    return dir_path


def create_file_path(
    dirname: str = DEFAULT_DIRNAME,
    filename: str = DEFAULT_FILENAME,
) -> Path:
    """建立完整檔案路徑；必要時會自動建立父資料夾。"""
    filename = get_filename(filename)
    dir_path = create_dir_path(dirname)
    file_path = dir_path / filename
    _validate_project_path(file_path, get_current_dir_path())
    return file_path
