"""
The SQL unit: the databases of the project, their transactions, the
statements and the errors, written once for any backend.
"""

__all__ = (
    "Sql",
    "SqlDatabaseError",
    "SqlError",
    "SqlIntegrityError",
    "SqlStatementError",
    "SqlTransientError",
    "SqlUnit",
    "Statement",
)

from ingots.puer import Slot, Unit

from .data import Sql, Statement
from .databases import SqlDatabasesUnit
from .errors import (
    SqlDatabaseError,
    SqlError,
    SqlIntegrityError,
    SqlStatementError,
    SqlTransientError,
)


class SqlUnit(Unit):
    """
    SQL in the project: :attr:`databases`, a backend's in a subclass, as
    ``SqliteSqlUnit`` of ``ingot_sql.contrib.aiosqlite``.
    """

    databases = Slot(SqlDatabasesUnit)
