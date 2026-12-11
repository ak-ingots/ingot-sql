"""
The SQL unit: the databases of the project, their transactions, the
statements and the errors, written once for any backend.
"""

__all__ = (
    "BaseSqlTemplate",
    "SqlDatabaseError",
    "SqlError",
    "SqlIntegrityError",
    "SqlName",
    "SqlStatementError",
    "SqlTransientError",
    "SqlUnit",
    "SqlValue",
    "Statement",
)

from ingots.puer import Slot, Unit

from .data import SqlName, SqlValue, Statement
from .databases import SqlDatabasesUnit
from .errors import (
    SqlDatabaseError,
    SqlError,
    SqlIntegrityError,
    SqlStatementError,
    SqlTransientError,
)
from .template import BaseSqlTemplate


class SqlUnit(Unit):
    """
    SQL in the project: :attr:`databases`, a backend's in a subclass, as
    ``SqliteSqlUnit`` of ``ingot_sql.contrib.aiosqlite``.
    """

    databases = Slot(SqlDatabasesUnit)
