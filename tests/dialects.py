"""Dialects of the tests, each as a backend declares its own: no database."""

import itertools
import typing as t
from collections.abc import Iterator

from ingots.defaults import Project
from ingots.puer import Slot

from ingot_sql.contrib.aiosqlite import SqliteQueriesUnit
from ingot_sql.sql.queries import BaseSqlQueriesUnit
from ingot_sql.sql.schema import BaseSqlName


class Numbered:
    """A driver numbering its marks, as asyncpg, and reading a ``%s``."""


class NumberedFork(Numbered):
    """Its statements go to the driver of its parent, not back."""


class Name(BaseSqlName):
    """A name made by hand, for the tests of what a dialect does with one."""

    def __init__(self, name: str) -> None:
        self._name = name

    @t.override
    def get_name(self) -> str:
        return self._name


class NumberedSqlQueriesUnit(BaseSqlQueriesUnit[Numbered]):
    FORBIDDEN_IN_NAMES = (*BaseSqlQueriesUnit.FORBIDDEN_IN_NAMES, "%s")

    @t.override
    def _generate_placeholders(self) -> Iterator[str]:
        return (f"${number}" for number in itertools.count(1))

    @t.override
    def _quote_name(self, name: str) -> str:
        return f"[{name}]"


class DialectsProject(Project):
    sqlite = Slot(SqliteQueriesUnit)
    numbered = Slot(NumberedSqlQueriesUnit)
    # a backend that forgot its hooks
    bare = Slot(BaseSqlQueriesUnit)
