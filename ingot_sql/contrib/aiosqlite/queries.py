"""
The dialect of SQLite: its marker, its statements and its builders, those of
the core being of this dialect.
"""

__all__ = (
    "Sqlite",
    "SqliteSqlQueriesUnit",
    "SqliteSqlTemplateBuilder",
    "SqliteStatement",
)

import typing as t  # noqa: F401, pyflakes does not read a default of a type parameter

from ingots.puer import Slot

from ingot_sql.sql import Statement
from ingot_sql.sql.queries import SqlQueriesUnit, SqlTemplateBuilder


class Sqlite:
    """The marker of the dialect of SQLite, for mypy alone."""


type SqliteStatement[RowType = tuple[t.Any, ...]] = Statement[Sqlite, RowType]


class SqliteSqlTemplateBuilder(SqlTemplateBuilder[Sqlite]):
    """The statements of a template, as SQLite reads them."""


class SqliteSqlQueriesUnit(SqlQueriesUnit[Sqlite]):
    """
    The builders of SQLite, ``db.queries`` of a
    :class:`~ingot_sql.contrib.aiosqlite.SqliteDatabase`.
    """

    sql = Slot(SqliteSqlTemplateBuilder)
