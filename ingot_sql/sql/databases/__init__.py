"""The databases: the SQL databases of the project, each a component."""

__all__ = ("BaseSqlDatabase", "BaseSqlRunner", "SqlDatabasesUnit", "SqlTransaction")

import typing as t

from ingots.puer import Slot, Unit

from .base import BaseSqlDatabase
from .runners import BaseSqlRunner, SqlTransaction


class SqlDatabasesUnit(Unit):
    """
    The databases of the project: :attr:`default`, abstract here. A backend
    gives a subclass with its own, ``SqliteSqlDatabasesUnit`` of
    ``ingot_sql.contrib.aiosqlite`` for one; an application with more
    databases adds them in a subclass of that, each with configs of its own.
    """

    # of any dialect: code of any backend is not checked for it
    default: "Slot[BaseSqlDatabase[t.Any, t.Any]]" = Slot(
        BaseSqlDatabase  # type: ignore[type-abstract]
    )
