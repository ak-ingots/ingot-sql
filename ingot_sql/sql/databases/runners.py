"""
The runners of the statements of a block on the connection it holds: the
transaction, and one day a connection out of a transaction.
"""

__all__ = ("BaseSqlRunner", "SqlTransaction")

import contextlib
import typing as t
from collections.abc import AsyncGenerator, AsyncIterator

from ..errors import SqlStatementError
from ..statements import BoundStatement

if t.TYPE_CHECKING:
    from .base import BaseSqlDatabase


class BaseSqlRunner[ConnectionType, DialectType]:
    """
    Runs the statements of a block on the connection the block holds alone,
    by the hooks of its database, their errors translated. It takes a
    :class:`~ingot_sql.sql.BoundStatement` of the dialect of the database, a
    subclass of it too, never a :class:`~ingot_sql.sql.Statement`, which
    ``bind`` makes one of, nor a ``str``. While the rows of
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

    async def execute(self, statement: BoundStatement[DialectType]) -> int:
        """
        Runs a statement: the rows it changed, as the driver counts them; -1
        for a statement that tells none.
        """
        self._check_not_reading(statement)
        with self._database._translating():
            return await self._database._execute(self._connection, statement)

    @contextlib.asynccontextmanager
    async def fetch_all(
        self, statement: BoundStatement[DialectType]
    ) -> AsyncIterator[AsyncIterator[tuple[t.Any, ...]]]:
        """
        The rows of a query, read as they come, a batch of the driver held at
        a time; the cursor closed when the block ends, read to the end or
        left by ``break``. A list or an aggregate is the caller's. A row is a
        tuple, its shape known to the code that wrote the text::

            async with tx.fetch_all(users.bind()) as rows:
                async for name, age in rows:
                    ...

        Values not matching the text are refused by the driver at the first
        row read, not when the block is entered.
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

    async def fetch_one(
        self, statement: BoundStatement[DialectType]
    ) -> tuple[t.Any, ...] | None:
        """The first row of a query, or none."""
        self._check_not_reading(statement)
        with self._database._translating():
            return await self._database._fetch_one(self._connection, statement)

    def _check_not_reading(self, statement: BoundStatement[DialectType]) -> None:
        if self._is_reading:
            raise SqlStatementError.for_statement(
                "a statement while rows are read", statement
            )

    async def _read(
        self,
        rows: AsyncGenerator[tuple[t.Any, ...]],
        statement: BoundStatement[DialectType],
    ) -> AsyncIterator[tuple[t.Any, ...]]:
        while True:
            if not self._is_reading:
                raise SqlStatementError.for_statement(
                    "rows read after their block", statement
                )
            with self._database._translating():
                row = await anext(rows, None)
            if row is None:
                return
            yield row


class SqlTransaction[ConnectionType, DialectType](
    BaseSqlRunner[ConnectionType, DialectType]
):
    """
    The statements of a transaction of :meth:`BaseSqlDatabase.transaction`:
    committed when its block ends, rolled back when an exception, a
    cancellation too, leaves it.
    """
