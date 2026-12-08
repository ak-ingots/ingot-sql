"""The base of the databases: a component holding the pool of a driver."""

__all__ = ("BaseSqlDatabase",)

import abc
import asyncio
import contextlib
import logging
import string
import typing as t
from collections.abc import AsyncGenerator, AsyncIterator, Iterator

from ingots.puer import Component

from ..data import Sql, Statement
from ..errors import SqlDatabaseError, SqlError, SqlStatementError
from .runners import SqlTransaction

logger = logging.getLogger(__name__)


class BaseSqlDatabase[ConnectionType](Component):
    """
    A database: the pool of the connections of a driver, ``ConnectionType``,
    opened when the component is configured, closed at the shutdown, and
    the transactions on it. Await it before use, as any component::

        db = await self.project.sql.databases.default
        async with db.transaction() as tx:
            await tx.execute(Sql("INSERT INTO users VALUES ({}, {})", name, age))

    The base holds the pool: :meth:`_get_pool_size` connections opened by
    :meth:`_connect` when configured, each to one block at a time, one not
    :meth:`_is_reusable` after its block closed by :meth:`_close` and opened
    again when next needed, all closed at the shutdown. A backend implements
    those, :meth:`_get_placeholder`, :meth:`_begin`, :meth:`_commit`,
    :meth:`_rollback`, :meth:`_execute`, :meth:`_fetch_all`,
    :meth:`_fetch_one` and
    :meth:`_translate_error`. The base translates the errors its hooks
    raise, never those of the block of a transaction, which are the
    caller's.
    """

    SHUTDOWN_ORDER = 8

    # a free place of the pool is None: its connection opened when next taken,
    # so that a failure to open one leaves the pool its size
    _pool: asyncio.Queue[ConnectionType | None]
    _is_shut_down: bool

    @t.final
    @contextlib.asynccontextmanager
    async def transaction(self) -> AsyncIterator[SqlTransaction[ConnectionType]]:
        """
        A connection of the pool to the block alone, in a transaction:
        committed when the block ends, rolled back when an exception, a
        cancellation too, leaves it. A second transaction waits for a free
        connection.
        """
        async with contextlib.AsyncExitStack() as stack:
            with self._translating():
                connection = await stack.enter_async_context(self._acquire())
                await self._begin(connection)
            try:
                yield SqlTransaction(self, connection)
            except BaseException:
                await self._roll_back_quietly(connection)
                raise
            try:
                with self._translating():
                    await self._commit(connection)
            except SqlError:
                # the connection goes back to the pool out of a transaction
                await self._roll_back_quietly(connection)
                raise

    @t.final
    def compile(self, sql: Sql[t.Any]) -> Statement[t.Any, t.Any]:
        """
        The text and the values the driver gets, in its style of
        placeholders: pure, no database needed, for the tests and the logs.
        """
        text: list[str] = []
        values: list[t.Any] = []
        self._compile_into(sql, text, values)
        return Statement("".join(text), tuple(values))

    @t.final
    @t.override
    async def _configure(self) -> None:
        size = self._get_pool_size()
        if size < 1:
            raise SqlError(f"{self!r}: a pool of {size}")
        self._pool, self._is_shut_down = asyncio.Queue(), False
        opened: list[ConnectionType] = []
        try:
            with self._translating():
                for _ in range(size):
                    opened.append(await self._connect())
        except BaseException:
            for connection in opened:
                await self._close_quietly(connection)
            raise
        for connection in opened:
            self._pool.put_nowait(connection)
        logger.info("%r: opened, %d connections", self, size)

    @t.final
    @t.override
    async def _shut_down(self) -> None:
        # a connection in a block is closed when the block gives it back
        self._is_shut_down = True
        while not self._pool.empty():
            connection = self._pool.get_nowait()
            if connection is not None:
                await self._close_quietly(connection)
        logger.info("%r: closed", self)

    @t.final
    @contextlib.asynccontextmanager
    async def _acquire(self) -> AsyncIterator[ConnectionType]:
        if self._is_shut_down:
            raise SqlDatabaseError.for_code(f"{self!r}: shut down", "")
        connection = await self._pool.get()
        if connection is None:
            try:
                connection = await self._connect()
            except BaseException:
                self._pool.put_nowait(None)
                raise
        try:
            yield connection
        finally:
            if self._is_shut_down or not self._is_reusable(connection):
                await self._close_quietly(connection)
                self._pool.put_nowait(None)
            else:
                self._pool.put_nowait(connection)

    @contextlib.contextmanager
    def _translating(self) -> Iterator[None]:
        """The errors of the driver raised within, as errors of the core."""
        try:
            yield
        except SqlError:
            raise
        except Exception as error:
            raise self._translate_error(error) from error

    async def _close_quietly(self, connection: ConnectionType) -> None:
        try:
            await self._close(connection)
        except Exception:
            logger.warning("%r: a connection not closed", self, exc_info=True)

    async def _roll_back_quietly(self, connection: ConnectionType) -> None:
        # an error of the rollback would hide the one that caused it
        try:
            await self._rollback(connection)
        except Exception:
            logger.warning("%r: the rollback failed", self, exc_info=True)

    def _compile_into(
        self, sql: Sql[t.Any], text: list[str], values: list[t.Any]
    ) -> None:
        try:
            parts = list(string.Formatter().parse(sql.text))
        except ValueError:
            raise SqlStatementError.for_statement("a brace unmatched", sql) from None
        holes = sum(1 for _, field, _, _ in parts if field is not None)
        if holes != len(sql.values):
            raise SqlStatementError.for_statement(
                "the values do not match the placeholders", sql
            )
        given = iter(sql.values)
        for literal, field, spec, conversion in parts:
            try:
                text.append(self._escape_literal(literal))
            except ValueError as error:
                raise SqlStatementError.for_statement(str(error), sql) from None
            if field is None:
                continue
            if field or spec or conversion:
                raise SqlStatementError.for_statement("a placeholder is {} alone", sql)
            value = next(given)
            if isinstance(value, Sql):
                self._compile_into(value, text, values)
            else:
                values.append(value)
                text.append(self._get_placeholder(len(values)))

    def _escape_literal(self, text: str) -> str:
        """
        The text between the placeholders as the driver reads it: as it is by
        default; a driver of ``%s`` reads a ``%`` of its own as ``%%``.

        :raises ValueError: the text holds what the driver cannot carry.
        """
        return text

    @abc.abstractmethod
    def _get_placeholder(self, number: int) -> str:
        """The placeholder of the driver for the value of this number, from 1."""
        raise NotImplementedError(f"{type(self).__qualname__}._get_placeholder")

    @abc.abstractmethod
    def _get_pool_size(self) -> int:
        """The connections of the pool, opened when the database is configured."""
        raise NotImplementedError(f"{type(self).__qualname__}._get_pool_size")

    @abc.abstractmethod
    async def _connect(self) -> ConnectionType:
        """A connection opened and set up, out of any transaction."""
        raise NotImplementedError(f"{type(self).__qualname__}._connect")

    @abc.abstractmethod
    async def _close(self, connection: ConnectionType) -> None:
        raise NotImplementedError(f"{type(self).__qualname__}._close")

    def _is_reusable(self, connection: ConnectionType) -> bool:
        """
        Whether a connection given back by its block goes back to the pool,
        else it is closed and a new one opened when next needed: a
        connection lost, or one a cancellation left in the middle of a
        reply. Reusable by default.
        """
        return True

    @abc.abstractmethod
    async def _begin(self, connection: ConnectionType) -> None:
        raise NotImplementedError(f"{type(self).__qualname__}._begin")

    @abc.abstractmethod
    async def _commit(self, connection: ConnectionType) -> None:
        raise NotImplementedError(f"{type(self).__qualname__}._commit")

    @abc.abstractmethod
    async def _rollback(self, connection: ConnectionType) -> None:
        raise NotImplementedError(f"{type(self).__qualname__}._rollback")

    @abc.abstractmethod
    async def _execute(
        self, connection: ConnectionType, statement: Statement[t.Any, t.Any]
    ) -> int:
        """
        Runs a statement: the rows it changed, -1 if it tells none. Cancelled,
        it stops the statement in the driver, if the driver runs it on.
        """
        raise NotImplementedError(f"{type(self).__qualname__}._execute")

    @abc.abstractmethod
    def _fetch_all(
        self, connection: ConnectionType, statement: Statement[t.Any, t.Any]
    ) -> AsyncGenerator[tuple[t.Any, ...]]:
        """
        The rows of a query, an asynchronous generator reading a batch at a
        time, its cursor closed by ``aclose()``: as many as they are.
        """
        raise NotImplementedError(f"{type(self).__qualname__}._fetch_all")

    @abc.abstractmethod
    async def _fetch_one(
        self, connection: ConnectionType, statement: Statement[t.Any, t.Any]
    ) -> tuple[t.Any, ...] | None:
        """
        The first row of a query, or none, the cursor closed: the cheapest
        read of the driver for one row.
        """
        raise NotImplementedError(f"{type(self).__qualname__}._fetch_one")

    @abc.abstractmethod
    def _translate_error(self, error: Exception) -> SqlDatabaseError:
        """
        The error of the driver as one of the core: :class:`SqlIntegrityError`,
        :class:`SqlTransientError`, else :class:`SqlDatabaseError`; by its
        code, never by its text, which changes with a version or a locale.
        """
        raise NotImplementedError(f"{type(self).__qualname__}._translate_error")
