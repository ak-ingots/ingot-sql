"""The base of the databases: a component holding the pool of a driver."""

__all__ = ("BaseSqlDatabase",)

import abc
import asyncio
import contextlib
import logging
import typing as t
from collections.abc import AsyncGenerator, AsyncIterator, Iterator
from dataclasses import dataclass

from ingots.puer import Component, Unit

from ..errors import SqlDatabaseError, SqlError
from ..statements import BoundStatement
from .runners import SqlTransaction

if t.TYPE_CHECKING:
    from ingots.puer import Slot

    from ..queries import BaseSqlQueriesUnit

logger = logging.getLogger(__name__)

# the seconds a server gone silent holds a rollback, then the driver to cut it
_ROLLBACK_TIMEOUT: t.Final = 5.0
_CUT_TIMEOUT: t.Final = 1.0


@dataclass(slots=True, kw_only=True)
class Lease[ConnectionType]:
    """Internal: a connection taken from the pool, and whether it is fit for it."""

    connection: ConnectionType
    is_fit: bool = True


class BaseSqlDatabase[ConnectionType, DialectType](Unit, Component):
    """
    A database: the pool of the connections of a driver, ``ConnectionType``,
    opened when the component is configured, closed at the shutdown, and
    the transactions on it. It is a unit too, of :attr:`queries`, those of
    its dialect, ``DialectType`` the marker of it. Await it before use, as
    any component; its queries need no await::

        db = await self.project.sql.databases.default
        async with db.transaction() as tx:
            await tx.execute(insert.bind(name, age))  # a Statement, made once

    The base holds the pool: :meth:`_get_pool_size` connections opened by
    :meth:`_connect` when configured, each to one block at a time, one not
    :meth:`_is_reusable` after its block closed by :meth:`_close` and opened
    again when next needed, all closed at the shutdown. A backend fills
    :attr:`queries` and implements those, :meth:`_begin`, :meth:`_commit`,
    :meth:`_rollback`, :meth:`_execute`, :meth:`_fetch_all`,
    :meth:`_fetch_one` and :meth:`_translate_error`. The base translates the
    errors its hooks raise, never those of the block of a transaction, which
    are the caller's.
    """

    SHUTDOWN_ORDER = 8

    queries: "Slot[BaseSqlQueriesUnit[DialectType]]"
    # a free place of the pool is None: its connection opened when next taken,
    # so that a failure to open one leaves the pool its size
    _pool: asyncio.Queue[ConnectionType | None]
    _is_shut_down: bool

    @t.final
    @contextlib.asynccontextmanager
    async def transaction(
        self,
    ) -> AsyncIterator[SqlTransaction[ConnectionType, DialectType]]:
        """
        A connection of the pool to the block alone, in a transaction:
        committed when the block ends, rolled back when an exception, a
        cancellation too, leaves it. A second transaction waits for a free
        connection. One whose rollback fails, or takes more than 5 seconds, is
        closed, not given back. A cancellation within COMMIT leaves unknown
        whether the transaction was committed.
        """
        async with self._acquire() as lease:
            connection = lease.connection
            try:
                with self._translating():
                    await self._begin(connection)
                yield SqlTransaction(self, connection)
                with self._translating():
                    await self._commit(connection)
            except BaseException:
                # BEGIN and COMMIT too: cancelled, they may be done all the same
                await self._roll_back(lease)
                raise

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
    async def _acquire(self) -> AsyncIterator[Lease[ConnectionType]]:
        if self._is_shut_down:
            raise SqlDatabaseError.for_code(f"{self!r}: shut down", "")
        connection = await self._pool.get()
        if connection is None:
            try:
                with self._translating():
                    connection = await self._connect()
            except BaseException:
                self._pool.put_nowait(None)
                raise
        lease = Lease(connection=connection)
        try:
            yield lease
        finally:
            is_reusable = self._is_reusable(connection) and lease.is_fit
            if self._is_shut_down or not is_reusable:
                try:
                    await self._close_quietly(connection)
                finally:  # cancelled too, the place is kept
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

    async def _roll_back(self, lease: Lease[ConnectionType]) -> None:
        # left in its transaction, the connection would give the next one what
        # this one wrote: a cancellation does not cut the rollback, the limit does
        lease.is_fit = False
        loop = asyncio.get_running_loop()
        until = loop.time() + _ROLLBACK_TIMEOUT
        cancellation: asyncio.CancelledError | None = None
        rollback = asyncio.ensure_future(self._roll_back_quietly(lease.connection))
        try:
            while not rollback.done() and (left := until - loop.time()) > 0:
                try:
                    await asyncio.wait({rollback}, timeout=left)
                except asyncio.CancelledError as error:
                    cancellation = error
            if rollback.done():
                lease.is_fit = rollback.result()
            else:
                logger.warning("%r: the rollback took too long", self)
        finally:
            if rollback.cancel():
                # the driver sees its command cut before the connection closes
                await asyncio.wait({rollback}, timeout=_CUT_TIMEOUT)
        if cancellation is not None:
            raise cancellation

    async def _roll_back_quietly(self, connection: ConnectionType) -> bool:
        # an error of the rollback would hide the one that caused it
        try:
            await self._rollback(connection)
        except Exception:
            logger.warning("%r: the rollback failed", self, exc_info=True)
            return False
        return True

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
        """
        Commits, or raises if the server has rolled the transaction back, or
        would by this COMMIT: the rows of the block are never lost in silence.
        """
        raise NotImplementedError(f"{type(self).__qualname__}._commit")

    @abc.abstractmethod
    async def _rollback(self, connection: ConnectionType) -> None:
        """
        Rolls the transaction back, if there is one: after a BEGIN or a COMMIT
        that failed or was cancelled there may be none. An error closes the
        connection.
        """
        raise NotImplementedError(f"{type(self).__qualname__}._rollback")

    @abc.abstractmethod
    async def _execute(
        self, connection: ConnectionType, statement: BoundStatement[DialectType]
    ) -> int:
        """
        Runs a statement: the rows it changed, -1 if it tells none. Cancelled,
        it stops the statement in the driver, if the driver runs it on.
        """
        raise NotImplementedError(f"{type(self).__qualname__}._execute")

    @abc.abstractmethod
    def _fetch_all(
        self, connection: ConnectionType, statement: BoundStatement[DialectType]
    ) -> AsyncGenerator[tuple[t.Any, ...]]:
        """
        The rows of a query, an asynchronous generator reading a batch at a
        time, its cursor closed by ``aclose()``: as many as they are.
        """
        raise NotImplementedError(f"{type(self).__qualname__}._fetch_all")

    @abc.abstractmethod
    async def _fetch_one(
        self, connection: ConnectionType, statement: BoundStatement[DialectType]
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
