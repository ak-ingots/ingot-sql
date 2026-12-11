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
from ingots.puer import Component, Slot, Unit
from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_sql.contrib.aiosqlite import (
    DefaultSqliteDatabase,
    Sqlite,
    SqliteDatabase,
    SqliteProject,
    SqliteQueriesUnit,
    SqliteSqlDatabasesUnit,
    SqliteSqlUnit,
    SqliteStatement,
    SqliteTemplate,
)
from ingot_sql.project import SqlProject
from ingot_sql.sql import (
    BaseSqlTemplate,
    SqlDatabaseError,
    SqlError,
    SqlIntegrityError,
    SqlName,
    SqlStatementError,
    SqlTransientError,
    Statement,
)
from ingot_sql.sql.databases import BaseSqlDatabase
from ingot_sql.sql.queries import BaseSqlQueriesUnit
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
            await tx.execute(SqliteTemplate("CREATE TABLE t (n INT)").build())
            await tx.execute(SqliteTemplate("INSERT INTO t VALUES ({})").build(1))
        async with db.transaction() as tx:
            query = SqliteTemplate("SELECT n FROM t").build()
            self.assertEqual(await tx.fetch_one(query), (1,))

    async def test_the_foreign_keys_are_enforced(self) -> None:
        db = await self.memory.sql.databases.default
        async with db.transaction() as tx:
            await tx.execute(
                SqliteTemplate("CREATE TABLE a (uid INT PRIMARY KEY)").build()
            )
            await tx.execute(
                SqliteTemplate("CREATE TABLE b (a_uid INT REFERENCES a (uid))").build()
            )
        with self.assertRaises(SqlIntegrityError) as caught:
            async with db.transaction() as tx:
                await tx.execute(SqliteTemplate("INSERT INTO b VALUES ({})").build(1))
        self.assertEqual(caught.exception.code, "SQLITE_CONSTRAINT_FOREIGNKEY")

    async def test_the_connection_of_the_driver_is_at_hand(self) -> None:
        db = await self.memory.sql.databases.default
        async with db.transaction() as tx:
            self.assertTrue(tx.connection.in_transaction)

    async def test_a_cancelled_statement_is_interrupted(self) -> None:
        db = await self.memory.sql.databases.default
        endless = SqliteTemplate(
            "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n)"
            " SELECT count(*) FROM n"
        ).build()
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
                    one = SqliteTemplate("SELECT 1").build()
                    self.assertEqual(await tx.fetch_one(one), (1,))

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
            await tx.execute(SqliteTemplate("CREATE TABLE t (n INT)").build())
        with self.assertRaises(SqlDatabaseError):
            async with db.transaction() as tx:
                await tx.execute(SqliteTemplate("INSERT INTO t VALUES ({})").build(1))
                # COMMIT fails: no transaction is open any more
                await tx.connection.execute("ROLLBACK")
                await tx.connection.execute("BEGIN")
                await tx.connection.execute("INSERT INTO t VALUES (2)")
                await tx.connection.execute("COMMIT")
        async with db.transaction() as tx:
            query = SqliteTemplate("SELECT n FROM t").build()
            self.assertEqual(await tx.fetch_one(query), (2,))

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
            await tx.execute(SqliteTemplate("CREATE TABLE t (n INT)").build())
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
            one = SqliteTemplate("SELECT 1").build()
            self.assertEqual(await tx.fetch_one(one), (1,))

    async def test_a_connection_given_back_after_the_shutdown_is_closed(
        self,
    ) -> None:
        db = await self.get_db()
        async with db.transaction() as tx:
            await db._shut_down()
            connection = tx.connection
            await tx.execute(SqliteTemplate("SELECT 1").build())
        with self.assertRaises(ValueError):
            await connection.execute("SELECT 1")


class QueriesTestCase(ProjectTestCase):
    memory = ProjectFixture(SqliteProject)

    async def test_the_queries_of_sqlite_are_under_its_database(self) -> None:
        db = self.memory.sql.databases.default
        self.assertIsInstance(db, Unit)
        self.assertIsInstance(db, Component)
        self.assertIsInstance(db.queries, SqliteQueriesUnit)
        self.assertIsInstance(db.queries, BaseSqlQueriesUnit)
        self.assertEqual(db.queries.full_name, "sql.databases.default.queries")
        template: BaseSqlTemplate[Sqlite] = db.queries.create_template("SELECT {}")
        self.assertIsInstance(template, SqliteTemplate)

    async def test_a_statement_is_built_with_no_database_opened(self) -> None:
        missing = os.path.join(DIRECTORY.name, "missing", "app.db")
        fixture = ProjectFixture(
            SqliteProject, configs={"SQLITE_DEFAULT_PATH": missing}
        )
        project = await fixture.create(self)
        template = project.sql.databases.default.queries.create_template(
            "SELECT {} FROM {}"
        )
        statement = template.build(1, SqlName("t"))
        self.assertEqual(
            (statement, statement.text),
            (Statement('SELECT ? FROM "t"', (1,)), 'SELECT ? FROM "t"'),
        )

    async def test_the_database_compiles_nothing_itself(self) -> None:
        for cls in (BaseSqlDatabase, SqliteDatabase, DefaultSqliteDatabase):
            for name in ("compile", "_get_placeholder", "_escape_literal"):
                with self.subTest(cls.__name__, name=name):
                    self.assertFalse(hasattr(cls, name))

    async def test_an_addon_written_once_runs_on_the_database(self) -> None:
        db = await self.memory.sql.databases.default
        async with db.transaction() as tx:
            await tx.execute(
                SqliteTemplate("CREATE TABLE users (name TEXT, age INT)").build()
            )
        await add_user(db, "bee", 30)
        self.assertEqual(await find_age(db, "bee"), 30)
        self.assertIsNone(await find_age(db, "nobody"))

    async def test_the_runners_run_a_statement_built_before(self) -> None:
        db = await self.memory.sql.databases.default
        create = SqliteTemplate("CREATE TABLE t (n INT)").build()
        insert = SqliteTemplate("INSERT INTO t VALUES ({})").build(1)
        query = SqliteTemplate[tuple[int]]("SELECT n FROM t").build()
        async with db.transaction() as tx:
            await tx.execute(create)
            self.assertEqual(await tx.execute(insert), 1)
            self.assertEqual(await tx.execute(insert), 1)
            self.assertEqual(await tx.fetch_one(query), (1,))
            async with tx.fetch_all(query) as rows:
                self.assertEqual([row async for row in rows], [(1,), (1,)])

    async def test_the_runners_run_a_statement_written_by_hand(self) -> None:
        db = await self.memory.sql.databases.default
        statement: SqliteStatement = Statement("SELECT 'a', ?", (1,))
        async with db.transaction() as tx:
            self.assertEqual(await tx.fetch_one(statement), ("a", 1))


class SqliteReadsTestCase(ProjectTestCase):
    """What ``SqliteTemplate`` builds, as SQLite itself reads it."""

    memory = ProjectFixture(SqliteProject)

    async def test_a_name_stays_one_name_whatever_is_in_it(self) -> None:
        db = await self.memory.sql.databases.default
        for number, name in enumerate(
            (
                'a"b',
                "it's",
                "{}",
                "a?b",
                ":a",
                "@a",
                "#a",
                "[a]",
                "10%",
                "x -- y",
                "/* x",
                'a" ; DROP TABLE t; --',
            )
        ):
            with self.subTest(name):
                table = SqlName(f"{number} {name}")
                create = SqliteTemplate("CREATE TABLE {} ({} INT)")
                insert = SqliteTemplate("INSERT INTO {} VALUES ({})")
                query = SqliteTemplate("SELECT {}, {} FROM {}")
                async with db.transaction() as tx:
                    await tx.execute(create.build(table, SqlName(name)))
                    await tx.execute(insert.build(table, 1))
                    row = await tx.fetch_one(query.build(SqlName(name), 2, table))
                self.assertEqual(row, (1, 2))

    async def test_a_value_is_never_read_as_sql(self) -> None:
        db = await self.memory.sql.databases.default
        for value in ("' OR 1=1 --", '"; DROP TABLE t', "?", ":a", "{}", "a\0b"):
            with self.subTest(value):
                statement = SqliteTemplate("SELECT {}").build(value)
                self.assertEqual(statement.text, "SELECT ?")
                async with db.transaction() as tx:
                    self.assertEqual(await tx.fetch_one(statement), (value,))

    async def test_fragments_put_their_values_where_sqlite_reads_them(
        self,
    ) -> None:
        db = await self.memory.sql.databases.default
        pair = SqliteTemplate("{}, {}").build(2, 3)
        statement = SqliteTemplate("SELECT {}, {}, {}").build(1, pair, 4)
        async with db.transaction() as tx:
            self.assertEqual(await tx.fetch_one(statement), (1, 2, 3, 4))

    async def test_a_value_the_driver_cannot_bind_is_a_database_error(
        self,
    ) -> None:
        db = await self.memory.sql.databases.default
        statement = SqliteTemplate("SELECT {}").build(t.cast(t.Any, object()))
        with self.assertRaises(SqlDatabaseError):
            async with db.transaction() as tx:
                await tx.fetch_one(statement)


class RefusedStatementTestCase(ProjectTestCase):
    memory = ProjectFixture(SqliteProject)

    async def test_a_statement_run_while_rows_are_read_is_in_the_error(
        self,
    ) -> None:
        db = await self.memory.sql.databases.default
        query = SqliteTemplate("SELECT 1").build()
        refused = SqliteTemplate("SELECT {}").build("s3cret")
        async with db.transaction() as tx, tx.fetch_all(query):
            for run in ("execute", "fetch_one", "fetch_all"):
                with self.subTest(run):
                    with self.assertRaises(SqlStatementError) as caught:
                        if run == "fetch_all":
                            async with tx.fetch_all(refused):
                                pass
                        else:
                            await getattr(tx, run)(refused)
                    self.assertIs(caught.exception.sql, refused)
                    self.assertNotIn("s3cret", str(caught.exception))
                    self.assertNotIn("s3cret", repr(caught.exception))

    async def test_rows_read_after_their_block_are_refused_with_their_query(
        self,
    ) -> None:
        db = await self.memory.sql.databases.default
        query = SqliteTemplate("SELECT {}").build("s3cret")
        async with db.transaction() as tx:
            async with tx.fetch_all(query) as rows:
                kept = rows
            with self.assertRaises(SqlStatementError) as caught:
                await anext(kept)
        self.assertIs(caught.exception.sql, query)
        self.assertNotIn("s3cret", str(caught.exception))
        self.assertNotIn("s3cret", repr(caught.exception))


class ShopTemplate[RowType = tuple[t.Any, ...]](SqliteTemplate[RowType]):
    @t.override
    def _quote_name(self, name: str) -> str:
        return "`" + name.replace("`", "``") + "`"


class ShopQueriesUnit(SqliteQueriesUnit):
    @t.override
    def create_template(self, text: t.LiteralString) -> ShopTemplate[t.Any]:
        return ShopTemplate(text)


class ShopDatabase(DefaultSqliteDatabase):
    queries = Slot(ShopQueriesUnit)


class ShopSqlDatabasesUnit(SqliteSqlDatabasesUnit):
    default = Slot(ShopDatabase)
    replica = Slot(ShopDatabase)


class ShopSqlUnit(SqliteSqlUnit):
    databases = Slot(ShopSqlDatabasesUnit)


class ShopProject(SqliteProject):
    sql = Slot(ShopSqlUnit)


class MasterAndReplicaTestCase(ProjectTestCase):
    shop = ProjectFixture(ShopProject)

    async def test_each_database_has_queries_of_its_own(self) -> None:
        master = self.shop.sql.databases.default
        replica = self.shop.sql.databases.replica
        self.assertIsNot(master.queries, replica.queries)
        self.assertIsNot(
            master.queries.create_template("SELECT 1"),
            replica.queries.create_template("SELECT 1"),
        )
        self.assertEqual(replica.queries.full_name, "sql.databases.replica.queries")

    async def test_queries_replaced_once_serve_every_database_of_the_class(
        self,
    ) -> None:
        for db in (self.shop.sql.databases.default, self.shop.sql.databases.replica):
            with self.subTest(db.name):
                await db
                statement = db.queries.create_template("SELECT {} AS {}").build(
                    1, SqlName("n")
                )
                self.assertEqual(statement.text, "SELECT ? AS `n`")
                async with db.transaction() as tx:
                    self.assertEqual(await tx.fetch_one(statement), (1,))


async def add_user[DialectType](
    db: BaseSqlDatabase[t.Any, DialectType], name: str, age: int
) -> None:
    """A storage of an addon, written once for any dialect."""
    template: BaseSqlTemplate[DialectType] = db.queries.create_template(
        "INSERT INTO {} VALUES ({}, {})"
    )
    async with db.transaction() as tx:
        await tx.execute(template.build(SqlName("users"), name, age))


async def find_age[DialectType](
    db: BaseSqlDatabase[t.Any, DialectType], name: str
) -> int | None:
    template: BaseSqlTemplate[DialectType, tuple[int]] = db.queries.create_template(
        "SELECT {} FROM {} WHERE {} = {}"
    )
    statement = template.build(SqlName("age"), SqlName("users"), SqlName("name"), name)
    async with db.transaction() as tx:
        row = await tx.fetch_one(statement)
    return None if row is None else row[0]


# What mypy refuses, checked by `make lint`: never called. Each `type: ignore`
# is a line that must be an error, else mypy reports the ignore unused.
class Mysql:
    pass


class Sqlitefork(Sqlite):
    pass


async def check_types(
    project: SqliteProject,
    any_backend: SqlProject,
    mysql: Statement[Mysql],
    narrower: Statement[Sqlitefork],
    fork: BaseSqlDatabase[t.Any, Sqlitefork],
) -> None:
    db = project.sql.databases.default
    template: BaseSqlTemplate[Sqlite, tuple[str, int]] = db.queries.create_template(
        "SELECT name, age FROM t"
    )
    ages = template.build()
    t.assert_type(ages, SqliteStatement[tuple[str, int]])
    t.assert_type(
        SqliteTemplate[tuple[str, int]]("SELECT name, age FROM t").build(),
        SqliteStatement[tuple[str, int]],
    )
    plain = SqliteTemplate("SELECT 1").build()
    async with db.transaction() as tx:
        await tx.execute(plain)
        await tx.execute(narrower)
        row = await tx.fetch_one(ages)
        t.assert_type(row, tuple[str, int] | None)
        async with tx.fetch_all(ages) as rows:
            async for _, age in rows:
                t.assert_type(age, int)
        await tx.execute(mysql)  # type: ignore[arg-type]
        await tx.fetch_one(mysql)  # type: ignore[arg-type]
        tx.fetch_all(mysql)  # type: ignore[arg-type]
        await tx.execute(SqliteTemplate("DELETE FROM t"))  # type: ignore[arg-type]
        await tx.fetch_one(SqliteTemplate("SELECT 1"))  # type: ignore[arg-type]
        tx.fetch_all(SqliteTemplate("SELECT 1"))  # type: ignore[arg-type]
        await tx.execute("DELETE FROM t")  # type: ignore[arg-type]
        await tx.fetch_one("SELECT 1")  # type: ignore[arg-type]
        tx.fetch_all("SELECT 1")  # type: ignore[arg-type]
    async with fork.transaction() as forked:
        await forked.execute(plain)  # type: ignore[arg-type]
    # the dialect of the databases of any backend is `Any`: nothing is checked
    async with any_backend.sql.databases.default.transaction() as unchecked:
        await unchecked.execute(mysql)


async def check_crossed[A, B](
    a: BaseSqlDatabase[t.Any, A], b: BaseSqlDatabase[t.Any, B]
) -> None:
    statement = a.queries.create_template("SELECT 1").build()
    async with b.transaction() as tx:
        await tx.execute(statement)  # type: ignore[arg-type]


class ErrorsTestCase(unittest.TestCase):
    def test_an_error_not_of_sqlite_has_no_code(self) -> None:
        db = DefaultSqliteDatabase.__new__(DefaultSqliteDatabase)
        error = db._translate_error(ValueError("no active connection"))
        self.assertIs(type(error), SqlDatabaseError)
        self.assertEqual(error.code, "")
