"""
Dialects of the tests, each as a backend declares its own, and the project
that holds their queries units: no database anywhere.
"""

import itertools
import typing as t
from collections.abc import Iterator

from ingots.defaults import Project
from ingots.puer import Slot

from ingot_sql.contrib.aiosqlite import SqliteQueriesUnit
from ingot_sql.sql.queries import BaseSqlQueriesUnit
from ingot_sql.sql.schema import BaseSqlName


class Psycopg:
    """A driver of ``%s`` reading every ``%`` of the text."""


class Connector:
    """A driver of ``%s`` that cannot carry a ``%s`` of the text."""


class Numbered:
    """A driver numbering its marks, ``$1``, ``$2``, as asyncpg does."""


class Mariadb(Connector):
    """Reads what the connector does: its statements go to it, not back."""


class Name(BaseSqlName):
    """A name made by hand, for the tests of what a dialect does with one."""

    def __init__(self, name: str) -> None:
        self._name = name

    @t.override
    def get_name(self) -> str:
        return self._name


class PsycopgSqlQueriesUnit(BaseSqlQueriesUnit[Psycopg]):
    @t.override
    def _generate_placeholders(self) -> Iterator[str]:
        return itertools.repeat("%s")

    @t.override
    def _quote_name(self, name: str) -> str:
        return '"' + name.replace('"', '""').replace("%", "%%") + '"'


class ConnectorSqlQueriesUnit(BaseSqlQueriesUnit[Connector]):
    FORBIDDEN_IN_NAMES = (*BaseSqlQueriesUnit.FORBIDDEN_IN_NAMES, "%s")

    @t.override
    def _generate_placeholders(self) -> Iterator[str]:
        return itertools.repeat("%s")

    @t.override
    def _quote_name(self, name: str) -> str:
        return "`" + name.replace("`", "``") + "`"


class NumberedSqlQueriesUnit(BaseSqlQueriesUnit[Numbered]):
    @t.override
    def _generate_placeholders(self) -> Iterator[str]:
        return (f"${number}" for number in itertools.count(1))

    @t.override
    def _quote_name(self, name: str) -> str:
        return '"' + name.replace('"', '""') + '"'


class UnreachedHookQueriesUnit(BaseSqlQueriesUnit[Psycopg]):
    """Its hook is never to be reached by a name the dialect refuses."""

    @t.override
    def _quote_name(self, name: str) -> str:
        raise AssertionError(f"the hook was given {name!r}")


class DialectsProject(Project):
    sqlite = Slot(SqliteQueriesUnit)
    psycopg = Slot(PsycopgSqlQueriesUnit)
    connector = Slot(ConnectorSqlQueriesUnit)
    numbered = Slot(NumberedSqlQueriesUnit)
    replica = Slot(ConnectorSqlQueriesUnit)
    unreached = Slot(UnreachedHookQueriesUnit)
    # a backend that forgot its hooks
    bare = Slot(BaseSqlQueriesUnit)
