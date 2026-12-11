"""
Dialects of the tests, each as a backend declares its own, and the project
that holds their queries units: no database anywhere.
"""

import typing as t

from ingots.defaults import Project
from ingots.puer import Slot

from ingot_sql.contrib.aiosqlite import SqliteQueriesUnit
from ingot_sql.sql import BaseSqlTemplate, SqlStatementError
from ingot_sql.sql.queries import BaseSqlQueriesUnit


class Psycopg:
    """A driver of ``%s`` reading every ``%`` of the text."""


class Connector:
    """A driver of ``%s`` that cannot carry a ``%s`` of the text."""


class PsycopgTemplate[RowType = tuple[t.Any, ...]](BaseSqlTemplate[Psycopg, RowType]):
    FORBIDDEN = (*BaseSqlTemplate.FORBIDDEN, "%")

    @t.override
    def _get_placeholder(self) -> str:
        return "%s"

    @t.override
    def _quote_name(self, name: str) -> str:
        return '"' + name.replace('"', '""').replace("%", "%%") + '"'


class ConnectorTemplate[RowType = tuple[t.Any, ...]](
    BaseSqlTemplate[Connector, RowType]
):
    FORBIDDEN = (*BaseSqlTemplate.FORBIDDEN, "#", "%")

    @t.override
    def _get_placeholder(self) -> str:
        return "%s"

    @t.override
    def _quote_name(self, name: str) -> str:
        if "%s" in name:
            raise SqlStatementError.for_statement("a placeholder in a name", self)
        return "`" + name.replace("`", "``") + "`"


class PsycopgSqlQueriesUnit(BaseSqlQueriesUnit[Psycopg]):
    @t.override
    def create_template(self, text: t.LiteralString) -> PsycopgTemplate[t.Any]:
        return PsycopgTemplate(text)


class ConnectorSqlQueriesUnit(BaseSqlQueriesUnit[Connector]):
    @t.override
    def create_template(self, text: t.LiteralString) -> ConnectorTemplate[t.Any]:
        return ConnectorTemplate(text)


class DialectsProject(Project):
    sqlite = Slot(SqliteQueriesUnit)
    psycopg = Slot(PsycopgSqlQueriesUnit)
    connector = Slot(ConnectorSqlQueriesUnit)
    replica = Slot(ConnectorSqlQueriesUnit)
    # a backend that forgot its hook
    bare = Slot(BaseSqlQueriesUnit)
