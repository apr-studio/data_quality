from unittest.mock import patch

import pytest

from infrastructure import database as db


def test_accepts_complete_database_config():
    with patch.object(db, "DB_PASSWORD", "secret"):
        db.validate_db_config()


def test_rejects_missing_database_config():
    with patch.object(db, "DB_HOST", ""):
        with pytest.raises(db.DatabaseConfigurationError) as context:
            db.validate_db_config()

    assert "DB_HOST" in str(context.value)


def test_rejects_invalid_database_port():
    with patch.object(db, "DB_PASSWORD", "secret"):
        with patch.object(db, "DB_PORT", 70000):
            with pytest.raises(db.DatabaseConfigurationError) as context:
                db.validate_db_config()

    assert "DB_PORT" in str(context.value)


def test_rejects_invalid_connect_timeout():
    with patch.object(db, "DB_PASSWORD", "secret"):
        with patch.object(db, "DB_CONNECT_TIMEOUT", 301):
            with pytest.raises(db.DatabaseConfigurationError) as context:
                db.validate_db_config()

    assert "DB_CONNECT_TIMEOUT" in str(context.value)


def test_rejects_missing_password_before_connecting():
    with patch.object(db, "DB_PASSWORD", ""):
        with pytest.raises(db.DatabaseConfigurationError):
            db.get_connection()


def test_passes_valid_config_to_psycopg():
    connection = object()

    with patch.object(db, "DB_PASSWORD", "secret"):
        with patch("infrastructure.database.psycopg.connect") as mock_connect:
            mock_connect.return_value = connection
            result = db.get_connection()

    assert result is connection
    mock_connect.assert_called_once_with(
        host=db.DB_HOST,
        port=db.DB_PORT,
        dbname=db.DB_NAME,
        user=db.DB_USER,
        connect_timeout=db.DB_CONNECT_TIMEOUT,
        password="secret",
    )
