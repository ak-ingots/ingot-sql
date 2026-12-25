"""
The dialect of SQLite: its marker, its statements and the unit of its queries.
"""

__all__ = ("Sqlite", "SqliteQueriesUnit", "SqliteStatement")

import itertools
import typing as t
from collections.abc import Iterator

from ingot_sql.sql import Statement
from ingot_sql.sql.queries import BaseSqlQueriesUnit


class Sqlite:
    """The marker of the dialect of SQLite, for mypy alone."""


type SqliteStatement[*ValuesType] = Statement[Sqlite, *ValuesType]


class SqliteQueriesUnit(BaseSqlQueriesUnit[Sqlite]):
    """
    The queries of SQLite, ``db.queries`` of a
    :class:`~ingot_sql.contrib.aiosqlite.SqliteDatabase`: the mark ``?``, a name
    in double quotes.
    """

    @t.override
    def _generate_placeholders(self) -> Iterator[str]:
        return itertools.repeat("?")

    @t.override
    def _quote_name(self, name: str) -> str:
        return '"' + name.replace('"', '""') + '"'
