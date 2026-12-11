"""
The dialect of SQLite: its marker, its statements, its ``BaseSqlTemplate`` and the unit
of its queries.
"""

__all__ = ("Sqlite", "SqliteQueriesUnit", "SqliteTemplate", "SqliteStatement")

import typing as t

from ingot_sql.sql import BaseSqlTemplate, Statement
from ingot_sql.sql.queries import BaseSqlQueriesUnit


class Sqlite:
    """The marker of the dialect of SQLite, for mypy alone."""


type SqliteStatement[RowType = tuple[t.Any, ...]] = Statement[Sqlite, RowType]


class SqliteTemplate[RowType = tuple[t.Any, ...]](BaseSqlTemplate[Sqlite, RowType]):
    """A template of SQLite, its placeholder ``?``."""

    # ``[`` quotes a name; ``?``, ``:a``, ``@a`` and ``#a`` are placeholders
    FORBIDDEN = (*BaseSqlTemplate.FORBIDDEN, "[", "?", ":", "@", "#")

    @t.override
    def _get_placeholder(self) -> str:
        return "?"

    @t.override
    def _quote_name(self, name: str) -> str:
        return '"' + name.replace('"', '""') + '"'


class SqliteQueriesUnit(BaseSqlQueriesUnit[Sqlite]):
    """
    The queries of SQLite, ``db.queries`` of a
    :class:`~ingot_sql.contrib.aiosqlite.SqliteDatabase`.
    """

    @t.override
    def create_template(self, text: t.LiteralString) -> SqliteTemplate[t.Any]:
        return SqliteTemplate(text)
