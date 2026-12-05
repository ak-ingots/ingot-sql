"""The databases: the SQL databases of the project, each a component."""

__all__ = ("BaseSqlDatabase", "BaseSqlRunner", "SqlDatabasesUnit", "SqlTransaction")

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

    default = Slot(BaseSqlDatabase)  # type: ignore[type-abstract]
