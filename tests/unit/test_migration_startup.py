"""Migration startup evidence must not disclose raw driver diagnostics."""

from types import SimpleNamespace
from unittest.mock import patch

from psycopg.errors import CheckViolation
from sqlalchemy.exc import DBAPIError

from ops.migration_startup import main


def test_migration_startup_redacts_driver_error(capsys):
    error = DBAPIError(
        "SELECT confidential_statement",
        {"secret": "confidential_value"},
        CheckViolation("confidential_message"),
    )
    with patch("ops.migration_startup.command.upgrade", side_effect=error):
        assert main() == 1
    assert capsys.readouterr().out == (
        "MIGRATION_STARTUP FAIL category=database sqlstate=23514 location=unavailable\n"
    )


def test_migration_startup_reports_success_only_after_upgrade(capsys):
    with patch("ops.migration_startup.command.upgrade") as upgrade:
        assert main() == 0
    upgrade.assert_called_once()
    assert upgrade.call_args.args[1] == "head"
    assert capsys.readouterr().out == "MIGRATION_STARTUP PASS\n"


def test_migration_startup_syntax_position_is_numeric_only(capsys):
    original = Exception("confidential_message")
    original.sqlstate = "42601"
    original.diag = SimpleNamespace(
        statement_position="123",
        internal_position="confidential_value",
        internal_query="confidential_statement",
    )
    error = DBAPIError("confidential_statement", {}, original)
    with patch("ops.migration_startup.command.upgrade", side_effect=error):
        assert main() == 1
    assert capsys.readouterr().out == (
        "MIGRATION_STARTUP FAIL category=database sqlstate=42601 location=unavailable\n"
        "MIGRATION_STARTUP SYNTAX statement_position=123\n"
    )
