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
from unittest import mock

import aiosqlite
from ingots.puer import Slot
from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_sql.contrib.aiosqlite import (
    DefaultSqliteDatabase,
    Sqlite,
    SqliteProject,
    SqliteSqlDatabasesUnit,
    SqliteSqlUnit,
    SqliteStatement,
)
from ingot_sql.project import SqlProject
from ingot_sql.sql import (
    BoundStatement,
    SqlDatabaseError,
    SqlError,
    SqlIntegrityError,
    SqlTransientError,
    Statement,
)
from ingot_sql.testing.contracts import SqlDatabaseContract

DIRECTORY = tempfile.TemporaryDirectory()
PATH = str(pathlib.Path(DIRECTORY.name) / "contract.db")
ONE: t.Final = BoundStatement[Sqlite](text="SELECT 1")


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

    async def test_a_transaction_that_reads_takes_no_lock_of_a_writer(self) -> None:
        async with self.hold_lock():
            self.assertEqual(await self._get_names(), [])

    async def test_a_lock_is_waited_for_as_configured(self) -> None:
        query = BoundStatement[Sqlite](text="PRAGMA busy_timeout")
        async with self.db.transaction() as tx:
            self.assertEqual(await tx.fetch_one(query), (50,))


class MemoryTestCase(ProjectTestCase):
    memory = ProjectFixture(SqliteProject)

    async def test_the_default_is_a_database_in_memory_of_one_connection(self) -> None:
        db = await self.memory.sql.databases.default
        self.assertEqual(repr(db), "<DefaultSqliteDatabase :memory:>")
        async with db.transaction() as tx:
            await tx.execute(BoundStatement(text="CREATE TABLE t (n INT)"))
        async with db.transaction() as tx:
            query = BoundStatement[Sqlite](text="SELECT count(*) FROM t")
            self.assertEqual(await tx.fetch_one(query), (0,))

    async def test_a_commit_refused_rolls_back_and_frees_the_connection(self) -> None:
        db = await self.memory.sql.databases.default
        async with db.transaction() as tx:
            await tx.execute(BoundStatement(text="CREATE TABLE a (n INT PRIMARY KEY)"))
            await tx.execute(
                BoundStatement(
                    text="CREATE TABLE b (n INT REFERENCES a (n)"
                    " DEFERRABLE INITIALLY DEFERRED)"
                )
            )
        # the foreign keys are enforced, this one by COMMIT, which leaves the
        # transaction open
        with self.assertRaises(SqlIntegrityError) as caught:
            async with db.transaction() as tx:
                await tx.execute(BoundStatement(text="INSERT INTO b VALUES (1)"))
        self.assertEqual(caught.exception.code, "SQLITE_CONSTRAINT_FOREIGNKEY")
        async with db.transaction() as tx:
            query = BoundStatement[Sqlite](text="SELECT count(*) FROM b")
            self.assertEqual(await tx.fetch_one(query), (0,))

    async def test_a_transaction_sqlite_rolled_back_itself_is_no_failure(self) -> None:
        db = await self.memory.sql.databases.default
        with self.assertNoLogs("ingot_sql", "WARNING"):
            with self.assertRaises(SqlIntegrityError):
                async with db.transaction() as tx:
                    await tx.execute(BoundStatement(text="CREATE TABLE t (n UNIQUE)"))
                    for _ in range(2):
                        await tx.execute(
                            BoundStatement(text="INSERT OR ROLLBACK INTO t VALUES (1)")
                        )

    async def test_a_cancelled_statement_is_interrupted(self) -> None:
        db = await self.memory.sql.databases.default
        endless = BoundStatement[Sqlite](
            text="WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n)"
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
                    self.assertEqual(await tx.fetch_one(ONE), (1,))

    async def test_a_closed_database_refuses_a_transaction(self) -> None:
        db = await self.memory.sql.databases.default
        await db._shut_down()
        with self.assertRaisesRegex(SqlDatabaseError, "shut down"):
            async with asyncio.timeout(5), db.transaction():
                pass

    async def test_a_failed_rollback_is_logged_and_the_error_kept(self) -> None:
        db = await self.memory.sql.databases.default
        with (
            self.assertLogs("ingot_sql", "WARNING") as logs,
            self.assertRaisesRegex(RuntimeError, "the operation failed"),
        ):
            async with db.transaction() as tx:
                await tx.connection.close()
                raise RuntimeError("the operation failed")
        self.assertIn("the rollback failed", logs.output[0])
        async with asyncio.timeout(5), db.transaction() as tx:  # another one
            self.assertEqual(await tx.fetch_one(ONE), (1,))

    async def test_a_value_the_driver_cannot_bind_is_a_database_error(
        self,
    ) -> None:
        db = await self.memory.sql.databases.default
        with self.assertRaises(SqlDatabaseError):
            async with db.transaction() as tx:
                await tx.fetch_one(Statement[Sqlite, t.Any]("SELECT ?").bind(object()))


class StartTestCase(ProjectTestCase):
    async def test_a_start_with_configs_unfit_is_refused(self) -> None:
        missing = os.path.join(DIRECTORY.name, "missing", "app.db")
        for configs, message in (
            ({"SQLITE_DEFAULT_POOL_SIZE": "0"}, "a pool of 0"),
            ({"SQLITE_DEFAULT_POOL_SIZE": "2"}, "a pool in memory"),
            ({"SQLITE_DEFAULT_PATH": missing}, "the database refused"),
        ):
            with self.subTest(message):
                project = await ProjectFixture(SqliteProject, configs=configs).create(
                    self
                )
                with self.assertRaisesRegex(SqlError, message):
                    await project.sql.databases.default


class FlakySqliteDatabase(DefaultSqliteDatabase):
    """Its hooks fail, or wait, when told to."""

    is_reusable = True
    # what opening each next connection does: an error raised, a delay, nothing
    openings: tuple[Exception | float | None, ...] = ()
    prepare_error: Exception | None = None
    begin_error: Exception | None = None
    close_error: Exception | None = None
    close_delay: float = 0
    commit_delay: float = 0
    rollback_delay: float = 0

    @t.override
    def __init__(self) -> None:
        super().__init__()
        self.opened: list[aiosqlite.Connection] = []

    @t.override
    async def _connect(self) -> aiosqlite.Connection:
        opening, self.openings = (*self.openings, None)[0], self.openings[1:]
        if isinstance(opening, Exception):
            raise opening
        await asyncio.sleep(opening or 0)
        return await super()._connect()

    @t.override
    async def _prepare_connection(self, connection: aiosqlite.Connection) -> None:
        self.opened.append(connection)
        if self.prepare_error:
            raise self.prepare_error
        await super()._prepare_connection(connection)

    @t.override
    async def _begin(self, connection: aiosqlite.Connection) -> None:
        if self.begin_error:
            raise self.begin_error
        await super()._begin(connection)

    @t.override
    async def _commit(self, connection: aiosqlite.Connection) -> None:
        await asyncio.sleep(self.commit_delay)
        await super()._commit(connection)

    @t.override
    async def _rollback(self, connection: aiosqlite.Connection) -> None:
        await asyncio.sleep(self.rollback_delay)
        await super()._rollback(connection)

    @t.override
    async def _close(self, connection: aiosqlite.Connection) -> None:
        await super()._close(connection)
        await asyncio.sleep(self.close_delay)
        if self.close_error:
            raise self.close_error

    @t.override
    def _is_reusable(self, connection: aiosqlite.Connection) -> bool:
        return self.is_reusable


class FlakySqlDatabasesUnit(SqliteSqlDatabasesUnit):
    default = Slot(FlakySqliteDatabase)


class FlakySqlUnit(SqliteSqlUnit):
    databases = Slot(FlakySqlDatabasesUnit)


class FlakyProject(SqliteProject):
    sql = Slot(FlakySqlUnit)


class PoolTestCase(ProjectTestCase):
    flaky = ProjectFixture(FlakyProject)
    pair = ProjectFixture(
        FlakyProject,
        configs={"SQLITE_DEFAULT_PATH": PATH, "SQLITE_DEFAULT_POOL_SIZE": "2"},
    )

    def get_db(self, project: FlakyProject) -> FlakySqliteDatabase:
        db = project.sql.databases.default
        assert isinstance(db, FlakySqliteDatabase)
        return db

    async def assert_closed(self, connection: aiosqlite.Connection) -> None:
        with self.assertRaises(ValueError):
            await connection.execute("SELECT 1")

    async def test_the_pool_has_the_connections_of_its_size(self) -> None:
        db = await self.get_db(self.pair)
        async with asyncio.timeout(5):
            async with db.transaction() as one, db.transaction() as two:
                self.assertCountEqual((one.connection, two.connection), db.opened)

    async def test_a_failure_to_open_the_pool_closes_what_it_opened(self) -> None:
        db = self.get_db(self.pair)
        db.openings = (None, sqlite3.OperationalError("not opened"))
        with self.assertRaises(SqlDatabaseError):
            await db
        (connection,) = db.opened
        await self.assert_closed(connection)

    async def test_a_connection_failing_to_be_set_up_is_closed(self) -> None:
        db = self.get_db(self.flaky)
        db.prepare_error = sqlite3.OperationalError("unable to prepare")
        with self.assertRaises(SqlDatabaseError) as caught:
            await db
        self.assertIs(caught.exception.__cause__, db.prepare_error)
        (connection,) = db.opened
        await self.assert_closed(connection)

    async def test_a_failure_to_close_is_logged(self) -> None:
        db = await self.get_db(self.flaky)
        db.close_error = sqlite3.OperationalError("unable to close")
        with self.assertLogs("ingot_sql", "WARNING") as logs:
            await db._shut_down()
        self.assertIn("a connection not closed", logs.output[0])

    async def test_an_error_of_the_core_raised_by_a_hook_leaves_as_it_is(
        self,
    ) -> None:
        db = await self.get_db(self.flaky)
        db.begin_error = SqlTransientError.for_code("locked", "SQLITE_BUSY")
        with self.assertRaises(SqlTransientError) as caught:
            async with db.transaction():
                pass
        self.assertIs(caught.exception, db.begin_error)

    async def test_a_connection_not_reusable_is_closed_and_replaced(self) -> None:
        db = await self.get_db(self.flaky)
        db.is_reusable = False
        async with db.transaction() as tx:
            first = tx.connection
        await self.assert_closed(first)
        db.is_reusable = True
        async with asyncio.timeout(5), db.transaction() as tx:
            second = tx.connection
            self.assertEqual(await tx.fetch_one(ONE), (1,))
        async with db.transaction() as tx:
            self.assertIs(tx.connection, second)

    async def test_a_cancellation_of_the_closing_keeps_the_place(self) -> None:
        db = await self.get_db(self.flaky)
        db.is_reusable, db.close_delay = False, 60
        with self.assertRaises(TimeoutError):
            async with asyncio.timeout(0.05), db.transaction():
                pass
        db.is_reusable, db.close_delay = True, 0
        async with asyncio.timeout(5), db.transaction() as tx:
            self.assertEqual(await tx.fetch_one(ONE), (1,))

    async def test_a_commit_cancelled_is_rolled_back(self) -> None:
        db = await self.get_db(self.flaky)
        db.commit_delay = 60
        with self.assertRaises(TimeoutError):
            async with asyncio.timeout(0.05), db.transaction() as tx:
                await tx.execute(BoundStatement(text="CREATE TABLE t (n INT)"))
        db.commit_delay = 0
        async with asyncio.timeout(5), db.transaction() as tx:
            tables = BoundStatement[Sqlite](text="SELECT count(*) FROM sqlite_schema")
            self.assertEqual(await tx.fetch_one(tables), (0,))

    async def test_a_rollback_is_waited_for_whatever_the_cancellations(self) -> None:
        db = await self.get_db(self.flaky)
        taken: list[object] = []

        async def fail() -> None:
            async with db.transaction() as tx:
                taken.append(tx.connection)
                raise RuntimeError("the operation failed")

        limit = "ingot_sql.sql.databases.base._ROLLBACK_TIMEOUT"
        for cancellations in (0, 1, 3):
            for delay, seconds, is_replaced in ((0.1, 5.0, False), (60, 0.1, True)):
                with self.subTest(cancellations=cancellations, delay=delay):
                    db.rollback_delay = delay
                    with mock.patch(limit, seconds):
                        task = asyncio.create_task(fail())
                        for _ in range(cancellations):
                            await asyncio.sleep(0.01)  # within the rollback
                            task.cancel()
                        with self.assertRaises(
                            asyncio.CancelledError if cancellations else RuntimeError
                        ):
                            await asyncio.wait_for(task, 5)
                    # no rollback goes on behind
                    self.assertEqual(asyncio.all_tasks(), {asyncio.current_task()})
                    db.rollback_delay = 0
                    async with asyncio.timeout(5), db.transaction() as tx:
                        self.assertEqual(tx.connection is not taken[-1], is_replaced)
                        self.assertEqual(await tx.fetch_one(ONE), (1,))

    async def test_a_connection_whose_rollback_is_refused_is_replaced(self) -> None:
        db = await self.get_db(self.flaky)
        with (
            contextlib.ExitStack() as stack,
            self.assertLogs("ingot_sql", "WARNING"),
            self.assertRaises(RuntimeError),
        ):
            async with db.transaction() as tx:
                first = tx.connection
                refused = mock.AsyncMock(side_effect=sqlite3.OperationalError("I/O"))
                stack.enter_context(mock.patch.object(first, "execute", refused))
                raise RuntimeError("the operation failed")
        async with asyncio.timeout(5), db.transaction() as tx:
            self.assertIsNot(tx.connection, first)

    async def test_a_failure_to_open_again_keeps_the_place(self) -> None:
        db = await self.get_db(self.flaky)
        db.is_reusable = False
        async with db.transaction():
            pass
        # refused, then cancelled while it opens
        db.openings = (sqlite3.OperationalError("not opened"), 60)
        with self.assertRaises(SqlDatabaseError):
            async with asyncio.timeout(5), db.transaction():
                pass
        with self.assertRaises(TimeoutError):
            async with asyncio.timeout(0.01), db.transaction():
                pass
        async with asyncio.timeout(5), db.transaction() as tx:
            self.assertEqual(await tx.fetch_one(ONE), (1,))

    async def test_a_connection_given_back_after_the_shutdown_is_closed(
        self,
    ) -> None:
        db = await self.get_db(self.flaky)
        async with db.transaction() as tx:
            await db._shut_down()
            await tx.execute(ONE)
        await self.assert_closed(tx.connection)


class TranslateErrorTestCase(unittest.TestCase):
    def test_an_error_of_the_driver_is_told_by_its_code(self) -> None:
        db = DefaultSqliteDatabase.__new__(DefaultSqliteDatabase)
        for kind, name, expected in (
            (sqlite3.IntegrityError, "SQLITE_CONSTRAINT_CHECK", SqlIntegrityError),
            (sqlite3.OperationalError, "SQLITE_BUSY", SqlTransientError),
            (sqlite3.OperationalError, "SQLITE_BUSY_SNAPSHOT", SqlTransientError),
            (sqlite3.OperationalError, "SQLITE_LOCKED", SqlTransientError),
            (sqlite3.OperationalError, "SQLITE_ERROR", SqlDatabaseError),
            # not of SQLite: of the module, of aiosqlite
            (sqlite3.ProgrammingError, "", SqlDatabaseError),
            (ValueError, "", SqlDatabaseError),
        ):
            with self.subTest(kind.__name__, name=name):
                error = kind("of the driver")
                if name:
                    setattr(error, "sqlite_errorname", name)
                translated = db._translate_error(error)
                self.assertIs(type(translated), expected)
                self.assertEqual(translated.code, name)


# What mypy takes, checked by `make lint`: never called.
async def check_types(
    project: SqliteProject, any_backend: SqlProject, named: SqliteStatement[str]
) -> None:
    bound = named.bind("bee")
    # the alias is the statement of the dialect of SQLite, its database's too
    t.assert_type(bound, BoundStatement[Sqlite])
    async with project.sql.databases.default.transaction() as tx:
        t.assert_type(tx.connection, aiosqlite.Connection)
        await tx.execute(bound)
        await tx.execute(BoundStatement[int](text=""))  # type: ignore[arg-type]
    # the dialect of the databases of any backend is `Any`: nothing is checked
    async with any_backend.sql.databases.default.transaction() as unchecked:
        await unchecked.execute(BoundStatement[int](text=""))
