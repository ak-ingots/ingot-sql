"""The database of SQLite: the contract on a file, and what is its own."""

import asyncio
import contextlib
import itertools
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
    SqliteProject,
    SqliteQueriesUnit,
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
    SqlStatementError,
    SqlTransientError,
    Statement,
)
from ingot_sql.sql.databases import BaseSqlDatabase, SqlTransaction
from ingot_sql.sql.queries import BaseSqlQueriesUnit
from ingot_sql.sql.schema import SqlColumn, SqlTable
from ingot_sql.testing.contracts import SqlDatabaseContract

from ..dialects import Name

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
            await tx.execute(BoundStatement(text="CREATE TABLE t (n INT)"))
            await tx.execute(Statement[Sqlite, int]("INSERT INTO t VALUES (?)").bind(1))
        async with db.transaction() as tx:
            query = BoundStatement[Sqlite](text="SELECT n FROM t")
            self.assertEqual(await tx.fetch_one(query), (1,))

    async def test_the_foreign_keys_are_enforced(self) -> None:
        db = await self.memory.sql.databases.default
        async with db.transaction() as tx:
            await tx.execute(
                BoundStatement(text="CREATE TABLE a (uid INT PRIMARY KEY)")
            )
            await tx.execute(
                BoundStatement(text="CREATE TABLE b (a_uid INT REFERENCES a (uid))")
            )
        with self.assertRaises(SqlIntegrityError) as caught:
            async with db.transaction() as tx:
                await tx.execute(
                    BoundStatement(text="INSERT INTO b VALUES (?)", values=(1,))
                )
        self.assertEqual(caught.exception.code, "SQLITE_CONSTRAINT_FOREIGNKEY")

    async def test_the_connection_of_the_driver_is_at_hand(self) -> None:
        db = await self.memory.sql.databases.default
        async with db.transaction() as tx:
            self.assertTrue(tx.connection.in_transaction)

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
                    one = BoundStatement[Sqlite](text="SELECT 1")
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
            await tx.execute(BoundStatement(text="CREATE TABLE t (n INT)"))
        with self.assertRaises(SqlDatabaseError):
            async with db.transaction() as tx:
                await tx.execute(
                    BoundStatement(text="INSERT INTO t VALUES (?)", values=(1,))
                )
                # COMMIT fails: no transaction is open any more
                await tx.connection.execute("ROLLBACK")
                await tx.connection.execute("BEGIN")
                await tx.connection.execute("INSERT INTO t VALUES (2)")
                await tx.connection.execute("COMMIT")
        async with db.transaction() as tx:
            query = BoundStatement[Sqlite](text="SELECT n FROM t")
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
            await tx.execute(BoundStatement(text="CREATE TABLE t (n INT)"))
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
            one = BoundStatement[Sqlite](text="SELECT 1")
            self.assertEqual(await tx.fetch_one(one), (1,))

    async def test_a_connection_given_back_after_the_shutdown_is_closed(
        self,
    ) -> None:
        db = await self.get_db()
        async with db.transaction() as tx:
            await db._shut_down()
            connection = tx.connection
            await tx.execute(BoundStatement(text="SELECT 1"))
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
        self.assertEqual(next(db.queries.generate_placeholders()), "?")
        self.assertEqual(db.queries.quote_name(Name('a"b')), '"a""b"')

    async def test_a_statement_is_prepared_with_no_database_opened(self) -> None:
        missing = os.path.join(DIRECTORY.name, "missing", "app.db")
        fixture = ProjectFixture(
            SqliteProject, configs={"SQLITE_DEFAULT_PATH": missing}
        )
        project = await fixture.create(self)
        queries = project.sql.databases.default.queries
        mark = next(queries.generate_placeholders())
        table = queries.quote_name(Name("t"))
        bound = Statement[Sqlite, int](f"SELECT {mark} FROM {table}").bind(1)
        self.assertEqual((bound.text, bound.values), ('SELECT ? FROM "t"', (1,)))

    async def test_an_addon_written_once_runs_on_the_database(self) -> None:
        db = await self.memory.sql.databases.default
        users = UsersStorage(db)
        async with db.transaction() as tx:
            await tx.execute(
                BoundStatement(text="CREATE TABLE users (name TEXT, age INT)")
            )
            await users.add(tx, "bee", 30)
            await users.add(tx, "o'bee", 12)
            self.assertEqual(await users.get_age(tx, "bee"), 30)
            self.assertEqual(await users.get_age(tx, "o'bee"), 12)
            self.assertIsNone(await users.get_age(tx, "nobody"))
            # a value is no SQL, whatever it holds
            self.assertIsNone(await users.get_age(tx, "' OR 1=1 --"))
            # an IN with a quote in a value
            marks = db.queries.generate_placeholders()
            listed = ", ".join(itertools.islice(marks, 2))
            adults = BoundStatement[Sqlite](
                text=f"SELECT name FROM users WHERE name IN ({listed})"
                f" AND age < {next(marks)}",
                values=("bee", "o'bee", 18),
            )
            self.assertEqual(await tx.fetch_one(adults), ("o'bee",))


class SqliteReadsTestCase(ProjectTestCase):
    """What the queries unit gives, as SQLite itself reads it."""

    memory = ProjectFixture(SqliteProject)

    async def test_a_name_stays_one_name_whatever_is_in_it(self) -> None:
        db = await self.memory.sql.databases.default
        quote = db.queries.quote_name
        # a table and a column holding a quote, a backtick and a percent
        for number, name in enumerate(
            (
                'a"b',
                "a`b",
                "10%",
                "it's",
                "{}",
                "a?b",
                ":a",
                "@a",
                "#a",
                "[a]",
                "x -- y",
                "/* x",
                'a" ; DROP TABLE t; --',
            )
        ):
            with self.subTest(name):
                table, column = Name(f"{number} {name}"), Name(name)
                async with db.transaction() as tx:
                    await tx.execute(
                        BoundStatement(
                            text=f"CREATE TABLE {quote(table)} ({quote(column)} INT)"
                        )
                    )
                    await tx.execute(
                        BoundStatement(
                            text=f"INSERT INTO {quote(table)} VALUES (?)", values=(1,)
                        )
                    )
                    row = await tx.fetch_one(
                        BoundStatement(
                            text=f"SELECT {quote(column)}, ? FROM {quote(table)}",
                            values=(2,),
                        )
                    )
                self.assertEqual(row, (1, 2))

    async def test_a_value_is_never_read_as_sql(self) -> None:
        db = await self.memory.sql.databases.default
        select = Statement[Sqlite, str]("SELECT ?")
        for value in ("' OR 1=1 --", '"; DROP TABLE t', "?", ":a", "{}", "a\0b"):
            with self.subTest(value):
                async with db.transaction() as tx:
                    self.assertEqual(await tx.fetch_one(select.bind(value)), (value,))

    async def test_a_value_the_driver_cannot_bind_is_a_database_error(
        self,
    ) -> None:
        db = await self.memory.sql.databases.default
        statement = Statement[Sqlite, t.Any]("SELECT ?").bind(object())
        with self.assertRaises(SqlDatabaseError):
            async with db.transaction() as tx:
                await tx.fetch_one(statement)


class RefusedStatementTestCase(ProjectTestCase):
    memory = ProjectFixture(SqliteProject)

    async def test_a_statement_run_while_rows_are_read_is_in_the_error(
        self,
    ) -> None:
        db = await self.memory.sql.databases.default
        query = BoundStatement[Sqlite](text="SELECT 1")
        refused = Statement[Sqlite, str]("SELECT ?").bind("s3cret")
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
        query = Statement[Sqlite, str]("SELECT ?").bind("s3cret")
        async with db.transaction() as tx:
            async with tx.fetch_all(query) as rows:
                kept = rows
            with self.assertRaises(SqlStatementError) as caught:
                await anext(kept)
        self.assertIs(caught.exception.sql, query)
        self.assertNotIn("s3cret", str(caught.exception))
        self.assertNotIn("s3cret", repr(caught.exception))


class ShopQueriesUnit(SqliteQueriesUnit):
    @t.override
    def _quote_name(self, name: str) -> str:
        return "`" + name.replace("`", "``") + "`"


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
        self.assertEqual(replica.queries.full_name, "sql.databases.replica.queries")

    async def test_queries_replaced_once_serve_every_database_of_the_class(
        self,
    ) -> None:
        for db in (self.shop.sql.databases.default, self.shop.sql.databases.replica):
            with self.subTest(db.name):
                await db
                quote = db.queries.quote_name
                self.assertEqual(quote(Name("n")), "`n`")
                mark = next(db.queries.generate_placeholders())
                statement = BoundStatement[Sqlite](
                    text=f"SELECT {mark} AS {quote(Name('n'))}",
                    values=(1,),
                )
                async with db.transaction() as tx:
                    self.assertEqual(await tx.fetch_one(statement), (1,))


class UsersTable(SqlTable):
    tbl_name = "users"
    name = SqlColumn("name")
    age = SqlColumn("age")


class UsersStorage[DialectType]:
    """A storage of an addon, written once for any dialect."""

    def __init__(self, db: BaseSqlDatabase[t.Any, DialectType]) -> None:
        users = UsersTable()
        quote, marks = db.queries.quote_name, db.queries.generate_placeholders()
        self._insert: Statement[DialectType, str, int] = Statement(
            f"INSERT INTO {quote(users)} ({quote(users.name)}, {quote(users.age)})"
            f" VALUES ({next(marks)}, {next(marks)})"
        )
        marks = db.queries.generate_placeholders()
        self._get_age: Statement[DialectType, str] = Statement(
            f"SELECT {quote(users.age)} FROM {quote(users)}"
            f" WHERE {quote(users.name)} = {next(marks)}"
        )

    async def add(
        self, tx: SqlTransaction[t.Any, DialectType], name: str, age: int
    ) -> None:
        await tx.execute(self._insert.bind(name, age))

    async def get_age(
        self, tx: SqlTransaction[t.Any, DialectType], name: str
    ) -> int | None:
        row = await tx.fetch_one(self._get_age.bind(name))
        age: int | None = None if row is None else row[0]
        return age


# What mypy refuses, checked by `make lint`: never called. Each `type: ignore`
# is a line that must be an error, else mypy reports the ignore unused.
class Mysql:
    pass


class Sqlitefork(Sqlite):
    pass


async def check_types(
    project: SqliteProject,
    any_backend: SqlProject,
    mysql: BoundStatement[Mysql],
    narrower: BoundStatement[Sqlitefork],
    fork: BaseSqlDatabase[t.Any, Sqlitefork],
    named: SqliteStatement[str, int],
) -> None:
    db = project.sql.databases.default
    # the alias is the statement of the dialect of SQLite
    t.assert_type(named, Statement[Sqlite, str, int])
    ages = named.bind("bee", 30)
    t.assert_type(ages, BoundStatement[Sqlite])
    async with db.transaction() as tx:
        await tx.execute(ages)
        # a statement of a subclass of the dialect passes
        await tx.execute(narrower)
    async with fork.transaction() as forked:
        await forked.execute(ages)  # type: ignore[arg-type]
    # the dialect of the databases of any backend is `Any`: nothing is checked
    async with any_backend.sql.databases.default.transaction() as unchecked:
        await unchecked.execute(mysql)


class ErrorsTestCase(unittest.TestCase):
    def test_an_error_not_of_sqlite_has_no_code(self) -> None:
        db = DefaultSqliteDatabase.__new__(DefaultSqliteDatabase)
        error = db._translate_error(ValueError("no active connection"))
        self.assertIs(type(error), SqlDatabaseError)
        self.assertEqual(error.code, "")
