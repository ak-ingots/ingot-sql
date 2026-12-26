"""The database of SQLite on aiosqlite: a pool of connections, each its thread."""

__all__ = (
    "DefaultSqliteDatabase",
    "SqliteDatabase",
    "SqliteSqlDatabasesUnit",
    "SqliteSqlUnit",
)

import abc
import asyncio
import sqlite3
import typing as t
from collections.abc import AsyncGenerator

import aiosqlite
from ingots.puer import Slot

from ingot_sql.sql import (
    BoundStatement,
    SqlDatabaseError,
    SqlError,
    SqlIntegrityError,
    SqlTransientError,
    SqlUnit,
)
from ingot_sql.sql.databases import BaseSqlDatabase, SqlDatabasesUnit

from .queries import Sqlite, SqliteQueriesUnit

if t.TYPE_CHECKING:
    from .project import SqliteProject


MEMORY: t.Final = ":memory:"


class SqliteDatabase(BaseSqlDatabase[aiosqlite.Connection, Sqlite]):
    """
    A database of SQLite: its pool of connections of aiosqlite, each with
    its thread; one for a database in memory. A transaction begins by ``BEGIN``, its
    locks taken as its statements need them; a lock held by another
    connection is waited for, then ``SqlTransientError``.

    It takes its settings from the hooks, which a subclass implements:
    :meth:`_get_path`, :meth:`_get_timeout` and, of the base,
    :meth:`_get_pool_size`;
    :meth:`_prepare_connection` sets up each connection opened, the foreign
    keys enforced by default.
    """

    ROWS_A_BATCH: t.ClassVar[int] = 100

    queries = Slot(SqliteQueriesUnit)

    @t.override
    def __repr__(self) -> str:
        return f"<{type(self).__qualname__} {self._get_path()}>"

    @abc.abstractmethod
    def _get_path(self) -> str:
        """The file of the database, or ``:memory:``."""
        raise NotImplementedError(f"{type(self).__qualname__}._get_path")

    @abc.abstractmethod
    def _get_timeout(self) -> float:
        """The seconds to wait for a lock held by another connection."""
        raise NotImplementedError(f"{type(self).__qualname__}._get_timeout")

    async def _prepare_connection(self, connection: aiosqlite.Connection) -> None:
        """
        Sets up a connection just opened, by PRAGMAs: the foreign keys
        enforced. A subclass adds its own, ``journal_mode = WAL`` for one.
        """
        await connection.execute("PRAGMA foreign_keys = ON")

    @t.override
    async def _connect(self) -> aiosqlite.Connection:
        path = self._get_path()
        if path == MEMORY and self._get_pool_size() != 1:
            # each connection to :memory: would open a database of its own
            raise SqlError(f"{self!r}: a pool in memory is of one connection")
        # the transactions are begun by BEGIN, not by sqlite3
        connection = await aiosqlite.connect(
            path, timeout=self._get_timeout(), isolation_level=None
        )
        try:
            await self._prepare_connection(connection)
        except BaseException:
            await connection.close()
            raise
        return connection

    @t.override
    async def _close(self, connection: aiosqlite.Connection) -> None:
        await connection.close()

    @t.override
    async def _begin(self, connection: aiosqlite.Connection) -> None:
        await connection.execute("BEGIN")

    @t.override
    async def _commit(self, connection: aiosqlite.Connection) -> None:
        await connection.execute("COMMIT")

    @t.override
    async def _rollback(self, connection: aiosqlite.Connection) -> None:
        # not asked before: a BEGIN cancelled may still wait for its thread
        try:
            await connection.execute("ROLLBACK")
        except sqlite3.OperationalError:
            if connection.in_transaction:
                raise

    @t.override
    async def _execute(
        self, connection: aiosqlite.Connection, statement: BoundStatement[Sqlite]
    ) -> int:
        try:
            async with connection.execute(statement.text, statement.values) as cursor:
                return cursor.rowcount
        except asyncio.CancelledError:
            # aiosqlite runs the statement on in its thread
            await connection.interrupt()
            raise

    @t.override
    async def _fetch_all(
        self, connection: aiosqlite.Connection, statement: BoundStatement[Sqlite]
    ) -> AsyncGenerator[tuple[t.Any, ...]]:
        try:
            async with connection.execute(statement.text, statement.values) as cursor:
                while batch := await cursor.fetchmany(self.ROWS_A_BATCH):
                    for row in batch:
                        yield tuple(row)
        except asyncio.CancelledError:
            await connection.interrupt()
            raise

    @t.override
    async def _fetch_one(
        self, connection: aiosqlite.Connection, statement: BoundStatement[Sqlite]
    ) -> tuple[t.Any, ...] | None:
        try:
            async with connection.execute(statement.text, statement.values) as cursor:
                row = await cursor.fetchone()
                return None if row is None else tuple(row)
        except asyncio.CancelledError:
            await connection.interrupt()
            raise

    @t.override
    def _translate_error(self, error: Exception) -> SqlDatabaseError:
        if not isinstance(error, sqlite3.Error):
            # aiosqlite raises ValueError on a connection closed
            return SqlDatabaseError.for_code(f"{type(error).__name__}: {error}", "")
        try:
            code = error.sqlite_errorname
        except AttributeError:
            # an error of the module sqlite3 itself, not of SQLite, has none
            code = ""
        if isinstance(error, sqlite3.IntegrityError):
            return SqlIntegrityError.for_code("a constraint refused the change", code)
        # an extended code, SQLITE_BUSY_SNAPSHOT for one, keeps its base
        if code.startswith(("SQLITE_BUSY", "SQLITE_LOCKED")):
            return SqlTransientError.for_code("the database is locked", code)
        return SqlDatabaseError.for_code("the database refused the statement", code)


class DefaultSqliteDatabase(SqliteDatabase):
    """The database of the configs ``SQLITE_DEFAULT_*``."""

    project: "SqliteProject"

    @t.override
    def _get_path(self) -> str:
        return self.project.settings.configs.SQLITE_DEFAULT_PATH

    @t.override
    def _get_timeout(self) -> float:
        return self.project.settings.configs.SQLITE_DEFAULT_TIMEOUT

    @t.override
    def _get_pool_size(self) -> int:
        return self.project.settings.configs.SQLITE_DEFAULT_POOL_SIZE


class SqliteSqlDatabasesUnit(SqlDatabasesUnit):
    """The databases, the default one of SQLite."""

    default = Slot(DefaultSqliteDatabase)


class SqliteSqlUnit(SqlUnit):
    databases = Slot(SqliteSqlDatabasesUnit)
