"""The database of SQLite: the contract on a file, and what is its own."""

import asyncio
import contextlib
import os
import pathlib
import sqlite3
import tempfile
import typing as t
import unittest
from collections.abc import AsyncIterator

import aiosqlite
from ingots.puer import Slot
from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_sql.contrib.aiosqlite import (
    DefaultSqliteDatabase,
    SqliteProject,
    SqliteSqlDatabasesUnit,
    SqliteSqlUnit,
)
from ingot_sql.project import SqlProject
from ingot_sql.sql import (
    Sql,
    SqlDatabaseError,
    SqlError,
    SqlIntegrityError,
    SqlTransientError,
)
from ingot_sql.testing.contracts import SqlDatabaseContract

DIRECTORY = tempfile.TemporaryDirectory()
PATH = str(pathlib.Path(DIRECTORY.name) / "contract.db")


def tearDownModule() -> None:
    DIRECTORY.cleanup()


class SqliteDatabaseTestCase(SqlDatabaseContract, ProjectTestCase):
    server = ProjectFixture(
        SqliteProject,
        configs={
            "SQLITE_DEFAULT_PATH": PATH,
            "SQLITE_DEFAULT_TIMEOUT": "0.05",
            "SQLITE_DEFAULT_POOL_SIZE": "2",
        },
    )

    @t.override
    async def create_project(self) -> SqlProject:
        return self.server

    @t.override
    @contextlib.asynccontextmanager
    async def hold_lock(self) -> AsyncIterator[None]:
        other = sqlite3.connect(PATH, isolation_level=None)
        try:
            other.execute("BEGIN IMMEDIATE")
            yield
            other.execute("ROLLBACK")
        finally:
            other.close()


class MemoryTestCase(ProjectTestCase):
    memory = ProjectFixture(SqliteProject)

    async def test_the_default_is_a_database_in_memory(self) -> None:
        db = await self.memory.sql.databases.default
        self.assertIsInstance(db, DefaultSqliteDatabase)
        self.assertEqual(repr(db), "<DefaultSqliteDatabase :memory:>")
        async with db.transaction() as tx:
            await tx.execute(Sql("CREATE TABLE t (n INT)"))
            await tx.execute(Sql("INSERT INTO t VALUES ({})", 1))
        async with db.transaction() as tx:
            self.assertEqual(await tx.fetch_one(Sql("SELECT n FROM t")), (1,))

    async def test_the_foreign_keys_are_enforced(self) -> None:
        db = await self.memory.sql.databases.default
        async with db.transaction() as tx:
            await tx.execute(Sql("CREATE TABLE a (uid INT PRIMARY KEY)"))
            await tx.execute(Sql("CREATE TABLE b (a_uid INT REFERENCES a (uid))"))
        with self.assertRaises(SqlIntegrityError) as caught:
            async with db.transaction() as tx:
                await tx.execute(Sql("INSERT INTO b VALUES ({})", 1))
        self.assertEqual(caught.exception.code, "SQLITE_CONSTRAINT_FOREIGNKEY")

    async def test_the_connection_of_the_driver_is_at_hand(self) -> None:
        db = await self.memory.sql.databases.default
        async with db.transaction() as tx:
            self.assertTrue(tx.connection.in_transaction)

    async def test_a_cancelled_statement_is_interrupted(self) -> None:
        db = await self.memory.sql.databases.default
        endless = Sql(
            "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n)"
            " SELECT count(*) FROM n"
        )
        for run in ("execute", "fetch_one", "fetch_all"):
            with self.subTest(run):

                async def query() -> None:
                    async with db.transaction() as tx:
                        if run == "fetch_all":
                            async with tx.fetch_all(endless) as rows:
                                await anext(rows)
                        else:
                            await getattr(tx, run)(endless)

                task = asyncio.create_task(query())
                await asyncio.sleep(0.05)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await asyncio.wait_for(task, 5)
                async with db.transaction() as tx:
                    self.assertEqual(await tx.fetch_one(Sql("SELECT 1")), (1,))

    async def test_a_closed_database_refuses_a_transaction(self) -> None:
        db = await self.memory.sql.databases.default
        await db._shut_down()
        with self.assertRaises(SqlDatabaseError) as caught:
            async with db.transaction():
                pass
        self.assertEqual(caught.exception.code, "")

    async def test_a_failed_commit_rolls_back(self) -> None:
        db = await self.memory.sql.databases.default
        async with db.transaction() as tx:
            await tx.execute(Sql("CREATE TABLE t (n INT)"))
        with self.assertRaises(SqlDatabaseError):
            async with db.transaction() as tx:
                await tx.execute(Sql("INSERT INTO t VALUES ({})", 1))
                # COMMIT fails: no transaction is open any more
                await tx.connection.execute("ROLLBACK")
                await tx.connection.execute("BEGIN")
                await tx.connection.execute("INSERT INTO t VALUES (2)")
                await tx.connection.execute("COMMIT")
        async with db.transaction() as tx:
            self.assertEqual(await tx.fetch_one(Sql("SELECT n FROM t")), (2,))

    async def test_a_failed_rollback_is_logged_and_the_error_kept(self) -> None:
        db = await self.memory.sql.databases.default
        with (
            self.assertLogs("ingot_sql", "WARNING") as logs,
            self.assertRaises(RuntimeError),
        ):
            async with db.transaction() as tx:
                await tx.connection.close()
                raise RuntimeError("the operation failed")
        self.assertIn("the rollback failed", logs.output[0])


class PoolTestCase(ProjectTestCase):
    async def test_a_pool_in_memory_is_of_one(self) -> None:
        for size in ("0", "2"):
            with self.subTest(size):
                fixture = ProjectFixture(
                    SqliteProject, configs={"SQLITE_DEFAULT_POOL_SIZE": size}
                )
                project = await fixture.create(self)
                with self.assertRaises(SqlError) as caught:
                    await project.sql.databases.default
                expected = "a pool of 0" if size == "0" else "a pool in memory"
                self.assertIn(expected, str(caught.exception))

    async def test_a_path_unfit_fails_the_start(self) -> None:
        missing = os.path.join(DIRECTORY.name, "missing", "app.db")
        fixture = ProjectFixture(
            SqliteProject, configs={"SQLITE_DEFAULT_PATH": missing}
        )
        project = await fixture.create(self)
        with self.assertRaises(SqlDatabaseError) as caught:
            await project.sql.databases.default
        self.assertEqual(caught.exception.code, "SQLITE_CANTOPEN")

    async def test_a_file_is_shared_by_the_connections_of_the_pool(self) -> None:
        path = os.path.join(DIRECTORY.name, "pool.db")
        fixture = ProjectFixture(
            SqliteProject,
            configs={"SQLITE_DEFAULT_PATH": path, "SQLITE_DEFAULT_POOL_SIZE": "3"},
        )
        project = await fixture.create(self)
        db = await project.sql.databases.default
        async with db.transaction() as tx:
            await tx.execute(Sql("CREATE TABLE t (n INT)"))
        connections = set()

        async def insert(n: int) -> None:
            async with db.transaction() as tx:
                connections.add(id(tx.connection))
                await asyncio.sleep(0.01)

        await asyncio.gather(*(insert(n) for n in range(3)))
        self.assertEqual(len(connections), 3)


class LockedSqliteDatabase(DefaultSqliteDatabase):
    @t.override
    async def _begin(self, connection: aiosqlite.Connection) -> None:
        raise SqlTransientError.for_code("the database is locked", "SQLITE_BUSY")


class LockedSqlDatabasesUnit(SqliteSqlDatabasesUnit):
    default = Slot(LockedSqliteDatabase)


class LockedSqlUnit(SqliteSqlUnit):
    databases = Slot(LockedSqlDatabasesUnit)


class LockedProject(SqliteProject):
    sql = Slot(LockedSqlUnit)


class BackendErrorsTestCase(ProjectTestCase):
    locked = ProjectFixture(LockedProject)

    async def test_an_error_of_the_core_raised_by_a_hook_leaves_as_it_is(
        self,
    ) -> None:
        db = await self.locked.sql.databases.default
        with self.assertRaises(SqlTransientError) as caught:
            async with db.transaction():
                pass
        self.assertIsNone(caught.exception.__cause__)


class FlakySqliteDatabase(DefaultSqliteDatabase):
    """Its connections not reusable while told, its opening failing once."""

    is_reusable = True
    fails = 0
    opens_before_failing = 0
    is_prepare_failing = False
    is_close_failing = False
    closed: list[aiosqlite.Connection]

    @t.override
    async def _connect(self) -> aiosqlite.Connection:
        if self.fails and not self.opens_before_failing:
            self.fails -= 1
            raise sqlite3.OperationalError("unable to open database file")
        self.opens_before_failing = max(0, self.opens_before_failing - 1)
        return await super()._connect()

    @t.override
    async def _prepare_connection(self, connection: aiosqlite.Connection) -> None:
        if self.is_prepare_failing:
            raise sqlite3.OperationalError("unable to prepare")
        await super()._prepare_connection(connection)

    @t.override
    async def _close(self, connection: aiosqlite.Connection) -> None:
        self.closed.append(connection)
        await super()._close(connection)
        if self.is_close_failing:
            raise sqlite3.OperationalError("unable to close")

    @t.override
    def _is_reusable(self, connection: aiosqlite.Connection) -> bool:
        return self.is_reusable


class FlakySqlDatabasesUnit(SqliteSqlDatabasesUnit):
    default = Slot(FlakySqliteDatabase)


class FlakySqlUnit(SqliteSqlUnit):
    databases = Slot(FlakySqlDatabasesUnit)


class FlakyProject(SqliteProject):
    sql = Slot(FlakySqlUnit)


class BasePoolTestCase(ProjectTestCase):
    flaky = ProjectFixture(FlakyProject)
    pair = ProjectFixture(
        FlakyProject,
        configs={"SQLITE_DEFAULT_PATH": PATH, "SQLITE_DEFAULT_POOL_SIZE": "2"},
    )

    async def get_db(
        self, project: FlakyProject | None = None, **attrs: t.Any
    ) -> FlakySqliteDatabase:
        db = (project or self.flaky).sql.databases.default
        assert isinstance(db, FlakySqliteDatabase)
        db.closed = []
        for name, value in attrs.items():
            setattr(db, name, value)
        return await db

    async def test_a_failure_to_open_the_pool_closes_what_it_opened(self) -> None:
        with self.assertRaises(SqlDatabaseError):
            await self.get_db(self.pair, fails=1, opens_before_failing=1)
        db = self.pair.sql.databases.default
        assert isinstance(db, FlakySqliteDatabase)
        self.assertEqual(len(db.closed), 1)

    async def test_a_connection_failing_to_be_set_up_is_closed(self) -> None:
        with self.assertRaises(SqlDatabaseError) as caught:
            await self.get_db(is_prepare_failing=True)
        self.assertIsInstance(caught.exception.__cause__, sqlite3.OperationalError)

    async def test_a_failure_to_close_is_logged(self) -> None:
        db = await self.get_db(is_close_failing=True)
        with self.assertLogs("ingot_sql", "WARNING") as logs:
            await db._shut_down()
        self.assertIn("a connection not closed", logs.output[0])

    async def test_a_connection_not_reusable_is_replaced(self) -> None:
        db = await self.get_db()
        db.is_reusable = False
        async with db.transaction() as tx:
            first = tx.connection
        db.is_reusable = True
        async with db.transaction() as tx:
            self.assertIsNot(tx.connection, first)
            second = tx.connection
        async with db.transaction() as tx:
            self.assertIs(tx.connection, second)

    async def test_a_failure_to_open_again_keeps_the_place(self) -> None:
        db = await self.get_db()
        db.is_reusable = False
        async with db.transaction():
            pass
        db.is_reusable, db.fails = True, 1
        with self.assertRaises(SqlDatabaseError):
            async with db.transaction():
                pass
        async with db.transaction() as tx:
            self.assertEqual(await tx.fetch_one(Sql("SELECT 1")), (1,))

    async def test_a_connection_given_back_after_the_shutdown_is_closed(
        self,
    ) -> None:
        db = await self.get_db()
        async with db.transaction() as tx:
            await db._shut_down()
            connection = tx.connection
            await tx.execute(Sql("SELECT 1"))
        with self.assertRaises(ValueError):
            await connection.execute("SELECT 1")


class ErrorsTestCase(unittest.TestCase):
    def test_an_error_not_of_sqlite_has_no_code(self) -> None:
        db = DefaultSqliteDatabase.__new__(DefaultSqliteDatabase)
        error = db._translate_error(ValueError("no active connection"))
        self.assertIs(type(error), SqlDatabaseError)
        self.assertEqual(error.code, "")
