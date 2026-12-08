"""
The runners of the statements of a block on the connection it holds: the
transaction, and one day a connection out of a transaction.
"""

__all__ = ("BaseSqlRunner", "SqlTransaction")

import contextlib
import typing as t
from collections.abc import AsyncGenerator, AsyncIterator

from ..data import Sql, Statement
from ..errors import SqlStatementError

if t.TYPE_CHECKING:
    from .base import BaseSqlDatabase


class BaseSqlRunner[ConnectionType]:
    """
    Runs the statements of a block on the connection the block holds alone,
    by the hooks of its database, their errors translated. While the rows of
    :meth:`fetch_all` are read, no other statement runs: a connection of MySQL
    reads one result at a time.
    """

    def __init__(
        self, database: "BaseSqlDatabase[ConnectionType]", connection: ConnectionType
    ) -> None:
        self._database = database
        self._connection = connection
        self._is_reading = False

    @property
    def connection(self) -> ConnectionType:
        """The connection of the driver, as it is, typed by the backend."""
        return self._connection

    async def execute(self, sql: Sql[t.Any]) -> int:
        """
        Runs a statement: the rows it changed, as the driver counts them; -1
        for a statement that tells none.
        """
        statement = self._compile(sql)
        with self._database._translating():
            return await self._database._execute(self._connection, statement)

    @contextlib.asynccontextmanager
    async def fetch_all[RowType](
        self, sql: Sql[RowType]
    ) -> AsyncIterator[AsyncIterator[RowType]]:
        """
        The rows of a query, read as they come, a batch of the driver held at
        a time; the cursor closed when the block ends, read to the end or
        left by ``break``. A list or an aggregate is the caller's::

            query = Sql[tuple[str, int]]("SELECT name, age FROM users")
            async with tx.fetch_all(query) as rows:
                async for name, age in rows:
                    ...
        """
        statement = self._compile(sql)
        rows = self._database._fetch_all(self._connection, statement)
        self._is_reading = True
        try:
            yield self._read(rows, sql)
        finally:
            self._is_reading = False
            with self._database._translating():
                await rows.aclose()

    async def fetch_one[RowType](self, sql: Sql[RowType]) -> RowType | None:
        """The first row of a query, or none."""
        statement = self._compile(sql)
        with self._database._translating():
            row = await self._database._fetch_one(self._connection, statement)
        # the type of the row is the promise of the author of the query
        return t.cast(RowType | None, row)

    def _compile(self, sql: Sql[t.Any]) -> Statement[t.Any, t.Any]:
        if self._is_reading:
            raise SqlStatementError.for_statement(
                "a statement while rows are read", sql
            )
        return self._database.compile(sql)

    async def _read[RowType](
        self, rows: AsyncGenerator[tuple[t.Any, ...]], sql: Sql[RowType]
    ) -> AsyncIterator[RowType]:
        while True:
            if not self._is_reading:
                raise SqlStatementError.for_statement(
                    "rows read after their block", sql
                )
            with self._database._translating():
                row = await anext(rows, None)
            if row is None:
                return
            yield t.cast(RowType, row)


class SqlTransaction[ConnectionType](BaseSqlRunner[ConnectionType]):
    """
    The statements of a transaction of :meth:`BaseSqlDatabase.transaction`:
    committed when its block ends, rolled back when an exception, a
    cancellation too, leaves it.
    """
