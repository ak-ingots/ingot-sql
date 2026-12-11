"""
The runners of the statements of a block on the connection it holds: the
transaction, and one day a connection out of a transaction.
"""

__all__ = ("BaseSqlRunner", "SqlTransaction")

import contextlib
import typing as t
from collections.abc import AsyncGenerator, AsyncIterator

from ..data import Statement
from ..errors import SqlStatementError

if t.TYPE_CHECKING:
    from .base import BaseSqlDatabase


class BaseSqlRunner[ConnectionType, DialectType]:
    """
    Runs the statements of a block on the connection the block holds alone,
    by the hooks of its database, their errors translated. It takes a
    :class:`~ingot_sql.sql.Statement` of the dialect of the database, as the
    ``BaseSqlTemplate`` of its backend builds it. While the rows of
    :meth:`fetch_all` are read, no other statement runs: a connection of MySQL
    reads one result at a time.
    """

    def __init__(
        self,
        database: "BaseSqlDatabase[ConnectionType, DialectType]",
        connection: ConnectionType,
    ) -> None:
        self._database = database
        self._connection = connection
        self._is_reading = False

    @property
    def connection(self) -> ConnectionType:
        """The connection of the driver, as it is, typed by the backend."""
        return self._connection

    async def execute(self, statement: Statement[DialectType, t.Any]) -> int:
        """
        Runs a statement: the rows it changed, as the driver counts them; -1
        for a statement that tells none.
        """
        self._check_not_reading(statement)
        with self._database._translating():
            return await self._database._execute(self._connection, statement)

    @contextlib.asynccontextmanager
    async def fetch_all[RowType](
        self, statement: Statement[DialectType, RowType]
    ) -> AsyncIterator[AsyncIterator[RowType]]:
        """
        The rows of a query, read as they come, a batch of the driver held at
        a time; the cursor closed when the block ends, read to the end or
        left by ``break``. A list or an aggregate is the caller's::

            users: BaseSqlTemplate[DialectType, tuple[str, int]]
            users = db.queries.create_template("SELECT name, age FROM users")
            query = users.build()
            async with tx.fetch_all(query) as rows:
                async for name, age in rows:
                    ...
        """
        self._check_not_reading(statement)
        rows = self._database._fetch_all(self._connection, statement)
        self._is_reading = True
        try:
            yield self._read(rows, statement)
        finally:
            self._is_reading = False
            with self._database._translating():
                await rows.aclose()

    async def fetch_one[RowType](
        self, statement: Statement[DialectType, RowType]
    ) -> RowType | None:
        """The first row of a query, or none."""
        self._check_not_reading(statement)
        with self._database._translating():
            row = await self._database._fetch_one(self._connection, statement)
        # the type of the row is the promise of the author of the query
        return t.cast(RowType | None, row)

    def _check_not_reading(self, statement: Statement[DialectType, t.Any]) -> None:
        if self._is_reading:
            raise SqlStatementError.for_statement(
                "a statement while rows are read", statement
            )

    async def _read[RowType](
        self,
        rows: AsyncGenerator[tuple[t.Any, ...]],
        statement: Statement[DialectType, RowType],
    ) -> AsyncIterator[RowType]:
        while True:
            if not self._is_reading:
                raise SqlStatementError.for_statement(
                    "rows read after their block", statement
                )
            with self._database._translating():
                row = await anext(rows, None)
            if row is None:
                return
            yield t.cast(RowType, row)


class SqlTransaction[ConnectionType, DialectType](
    BaseSqlRunner[ConnectionType, DialectType]
):
    """
    The statements of a transaction of :meth:`BaseSqlDatabase.transaction`:
    committed when its block ends, rolled back when an exception, a
    cancellation too, leaves it.
    """
