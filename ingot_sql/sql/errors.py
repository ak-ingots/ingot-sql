"""
The errors of SQL, :class:`SqlError` the base of all: a statement unfit,
found before the driver, or an error of the driver as one of the core.
"""

__all__ = (
    "SqlDatabaseError",
    "SqlError",
    "SqlIntegrityError",
    "SqlStatementError",
    "SqlTransientError",
)

import typing as t

from .data import Statement

if t.TYPE_CHECKING:
    from .schema import SqlTable
    from .template import BaseSqlTemplate


class SqlError(Exception):
    """An error of SQL; ``args`` are the message, then its context."""

    @t.override
    def __str__(self) -> str:
        return str(self.args[0])


class SqlStatementError(SqlError):
    """
    A statement unfit, found before the driver. A bug of its code. A
    :class:`~ingot_sql.sql.BaseSqlTemplate` refuses a template when made, and params not
    matching its placeholders or a name when it builds. A runner refuses a
    statement run while rows are read, or rows read after their block. A
    :class:`~ingot_sql.sql.schema.SqlShardedTable` of no shard refuses to give
    its name.
    """

    args: (
        "tuple[str, BaseSqlTemplate[t.Any, t.Any] | Statement[t.Any, t.Any] | SqlTable]"
    )

    @classmethod
    def for_statement(
        cls,
        message: str,
        sql: "BaseSqlTemplate[t.Any, t.Any] | Statement[t.Any, t.Any]",
    ) -> t.Self:
        return cls(message, sql)

    @classmethod
    def for_table(cls, message: str, table: "SqlTable") -> t.Self:
        return cls(message, table)

    @property
    def sql(
        self,
    ) -> "BaseSqlTemplate[t.Any, t.Any] | Statement[t.Any, t.Any] | SqlTable":
        """
        What was refused: the template, the statement given to a runner, or
        the table. None shows values.
        """
        return self.args[1]


class SqlDatabaseError(SqlError):
    """
    An error of the driver, translated by the backend: the error of the
    driver its cause, its code kept, ``SQLITE_ERROR``, ``1146``, ``42P01``.
    Its text, which may hold a value of the statement, stays in the cause.
    Raised as it is, a bug or a failure not to act on: a syntax, a table
    missing.
    """

    args: tuple[str, str]

    @classmethod
    def for_code(cls, message: str, code: str) -> t.Self:
        return cls(message, code)

    @property
    def code(self) -> str:
        """The code of the driver; empty when it tells none."""
        return self.args[1]


class SqlIntegrityError(SqlDatabaseError):
    """
    A constraint refused the change: a unique key, a foreign key, a column
    not null, a check. An answer for the logic of the domain.
    """


class SqlTransientError(SqlDatabaseError):
    """
    The transaction may succeed run again: a deadlock, a serialization
    failure, a lock not taken in time, the connection lost. The retry is the
    caller's, of the whole transaction.
    """
