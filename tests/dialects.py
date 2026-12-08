"""
Dialects of the tests, each declaring what it does differently, and the
project that holds their queries: no database anywhere.
"""

import typing as t

from ingots.defaults import Project
from ingots.puer import Slot

from ingot_sql.settings import SqlSettingsUnit
from ingot_sql.sql.queries import SqlQueriesUnit, SqlTemplateBuilder


class Standard:
    """The dialect of the core, nothing overridden."""


class Numbered:
    """Placeholders numbered, ``$1``."""


class Psycopg:
    """A driver of ``%s`` reading every ``%`` of the text."""


class Connector:
    """A driver of ``%s`` that cannot carry a ``%s`` of the text."""


class StandardSqlTemplateBuilder(SqlTemplateBuilder[Standard]):
    pass


class StandardSqlQueriesUnit(SqlQueriesUnit[Standard]):
    sql = Slot(StandardSqlTemplateBuilder)


class NumberedSqlTemplateBuilder(SqlTemplateBuilder[Numbered]):
    @t.override
    def _get_placeholder(self, number: int) -> str:
        return f"${number}"


class NumberedSqlQueriesUnit(SqlQueriesUnit[Numbered]):
    sql = Slot(NumberedSqlTemplateBuilder)


class PsycopgSqlTemplateBuilder(SqlTemplateBuilder[Psycopg]):
    @t.override
    def _get_placeholder(self, number: int) -> str:
        return "%s"

    @t.override
    def _escape_literal(self, text: str) -> str:
        return text.replace("%", "%%")


class PsycopgSqlQueriesUnit(SqlQueriesUnit[Psycopg]):
    sql = Slot(PsycopgSqlTemplateBuilder)


class ConnectorSqlTemplateBuilder(SqlTemplateBuilder[Connector]):
    @t.override
    def _get_placeholder(self, number: int) -> str:
        return "%s"

    @t.override
    def _quote_name(self, name: str) -> str:
        return "`" + name.replace("`", "``") + "`"

    @t.override
    def _escape_literal(self, text: str) -> str:
        if "%s" in text:
            raise ValueError("a %s of the text, read as a placeholder")
        return text


class ConnectorSqlQueriesUnit(SqlQueriesUnit[Connector]):
    sql = Slot(ConnectorSqlTemplateBuilder)


class DialectsProject(Project):
    settings = Slot(SqlSettingsUnit)
    standard = Slot(StandardSqlQueriesUnit)
    replica = Slot(StandardSqlQueriesUnit)
    numbered = Slot(NumberedSqlQueriesUnit)
    psycopg = Slot(PsycopgSqlQueriesUnit)
    connector = Slot(ConnectorSqlQueriesUnit)
