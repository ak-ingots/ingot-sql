"""
The contract of a database: what a backend guarantees, whatever its driver.
Its statements are of the SQL every backend speaks, on a table of its own.
"""

__all__ = ("SqlDatabaseContract",)

import abc
import asyncio
import contextlib
import typing as t

from ingot_sql.sql import (
    Sql,
    SqlDatabaseError,
    SqlIntegrityError,
    SqlName,
    SqlStatementError,
    SqlTransientError,
    Statement,
)
from ingot_sql.sql.databases import BaseSqlDatabase, SqlTransaction

from .base import BaseSqlContract

ROWS: t.Final = 250  # more than a batch of a driver, a hundred or so


class Failure(Exception):
    pass


class SqlDatabaseContract(BaseSqlContract):
    """
    The default database of a project: a transaction commits, rolls back on
    an error and a cancellation, holds its connection alone; its builders
    make statements the server reads as written, the comments left out by
    default, their values bound and their names quoted; the rows stream; the
    errors of the driver are those of the core, by kind.

    The comments as ``SQL_KEEP_COMMENTS`` of the project says: run it once
    for each value the application uses.
    """

    @abc.abstractmethod
    def hold_lock(self) -> contextlib.AbstractAsyncContextManager[None]:
        """
        Holds a lock on the table ``ingot_sql_contract`` from outside the
        project, a transaction of another connection writing it, longer
        than the database of the project waits for one.
        """
        raise NotImplementedError(f"{type(self).__qualname__}.hold_lock")

    @t.override
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.db: BaseSqlDatabase[t.Any, t.Any]
        self.db = await self.project.sql.databases.default
        drop = self.db.queries.sql.build(Sql("DROP TABLE IF EXISTS ingot_sql_contract"))
        create = self.db.queries.sql.build(
            Sql(
                "CREATE TABLE ingot_sql_contract"
                " (name VARCHAR(100) PRIMARY KEY, age INT NOT NULL)"
            )
        )
        async with self.db.transaction() as tx:
            await tx.execute(drop)
            await tx.execute(create)
        self.addAsyncCleanup(self._run, drop)

    async def test_a_transaction_commits_at_the_end_of_its_block(self) -> None:
        async with self.db.transaction() as tx:
            self.assertEqual(await self._insert(tx, "al", 30), 1)
        self.assertEqual(await self._get_names(), ["al"])

    async def test_an_error_of_the_block_rolls_back_and_leaves_as_it_is(
        self,
    ) -> None:
        with self.assertRaises(Failure):
            async with self.db.transaction() as tx:
                await self._insert(tx, "al", 30)
                raise Failure()
        self.assertEqual(await self._get_names(), [])

    async def test_a_cancellation_rolls_back(self) -> None:
        inserted = asyncio.Event()

        async def insert_then_wait() -> None:
            async with self.db.transaction() as tx:
                await self._insert(tx, "al", 30)
                inserted.set()
                await asyncio.sleep(60)

        task = asyncio.create_task(insert_then_wait())
        await inserted.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(await self._get_names(), [])

    async def test_a_transaction_holds_its_connection_alone(self) -> None:
        spans: list[tuple[float, float, object]] = []
        loop = asyncio.get_running_loop()

        async def hold() -> None:
            async with self.db.transaction() as tx:
                start = loop.time()
                await asyncio.sleep(0.02)
                spans.append((start, loop.time(), tx.connection))

        await asyncio.gather(hold(), hold(), hold())
        for i, (start, end, connection) in enumerate(spans):
            for other_start, other_end, other in spans[i + 1 :]:
                if start < other_end and other_start < end:
                    self.assertIsNot(connection, other)

    async def test_the_values_are_bound_across_fragments(self) -> None:
        async with self.db.transaction() as tx:
            for name, age in (("al", 30), ("bo", 12), ("b'; DROP TABLE x; --", 40)):
                await self._insert(tx, name, age)
            adult = Sql("age >= {}", 18)
            query = self.db.queries.sql.build(
                Sql(
                    "SELECT name FROM ingot_sql_contract"
                    " WHERE {} AND name LIKE {} ORDER BY name",
                    adult,
                    "b%",
                )
            )
            async with tx.fetch_all(query) as rows:
                self.assertEqual(
                    [row async for row in rows], [("b'; DROP TABLE x; --",)]
                )

    async def test_a_percent_sign_of_the_text_is_itself(self) -> None:
        async with self.db.transaction() as tx:
            for name in ("al", "bo"):
                await self._insert(tx, name, 30)
            query = self.db.queries.sql.build(
                Sql(
                    "SELECT name FROM ingot_sql_contract"
                    " WHERE name LIKE 'a%' AND age >= {}",
                    18,
                )
            )
            async with tx.fetch_all(query) as rows:
                self.assertEqual([row async for row in rows], [("al",)])

    async def test_the_literals_reach_the_server_as_written(self) -> None:
        query = self.db.queries.sql.build(
            Sql(
                "SELECT '{}', '{{1,2}}', 'it''s', 'say \"{x}\"', '?', {}"
                " /* it's \"{}\" ? */ -- it's {} ?",
                1,
            )
        )
        async with self.db.transaction() as tx:
            row = await tx.fetch_one(query)
        self.assertEqual(row, ("{}", "{{1,2}}", "it's", 'say "{x}"', "?", 1))

    async def test_the_comments_are_dropped_or_kept_by_the_config(self) -> None:
        is_keeping = self.project.settings.configs.SQL_KEEP_COMMENTS
        query = self.db.queries.sql.build(Sql("SELECT/* it's ? {} */{} -- c", 1))
        self.assertEqual("/*" in query.text, is_keeping)
        self.assertEqual("--" in query.text, is_keeping)
        async with self.db.transaction() as tx:
            self.assertEqual(await tx.fetch_one(query), (1,))
        hint = Sql("SELECT /*+ x */ {}", 1)
        if is_keeping:
            self.assertIn("/*+ x */", self.db.queries.sql.build(hint).text)
        else:
            with self.assertRaises(SqlStatementError):
                self.db.queries.sql.build(hint)

    async def test_the_names_are_quoted_by_the_dialect(self) -> None:
        table, name = SqlName("ingot_sql_contract"), SqlName("name")
        query = self.db.queries.sql.build(
            Sql("SELECT {} FROM {} ORDER BY {}", name, table, name)
        )
        async with self.db.transaction() as tx:
            await self._insert(tx, "al", 30)
            self.assertEqual(await tx.fetch_one(query), ("al",))

    async def test_execute_tells_the_rows_changed(self) -> None:
        async with self.db.transaction() as tx:
            for name in ("al", "bo", "cy"):
                await self._insert(tx, name, 30)
            update = self.db.queries.sql.build(
                Sql("UPDATE ingot_sql_contract SET age = {} WHERE age = {}", 31, 30)
            )
            self.assertEqual(await tx.execute(update), 3)

    async def test_the_rows_stream_and_a_block_left_early_closes_them(self) -> None:
        async with self.db.transaction() as tx:
            for n in range(ROWS):
                await self._insert(tx, f"n{n:04}", n)
            query = self.db.queries.sql.build(
                Sql("SELECT age FROM ingot_sql_contract ORDER BY name")
            )
            async with tx.fetch_all(query) as rows:
                self.assertEqual(sum([age async for (age,) in rows]), sum(range(ROWS)))
            async with tx.fetch_all(query) as rows:
                self.assertEqual(
                    [await anext(rows) for _ in range(3)], [(0,), (1,), (2,)]
                )
            delete = self.db.queries.sql.build(
                Sql("DELETE FROM ingot_sql_contract WHERE age >= {}", 3)
            )
            self.assertEqual(await tx.execute(delete), ROWS - 3)
        self.assertEqual(len(await self._get_names()), 3)

    async def test_no_statement_runs_while_rows_are_read(self) -> None:
        query = self.db.queries.sql.build(Sql("SELECT name FROM ingot_sql_contract"))
        refused = self.db.queries.sql.build(
            Sql("DELETE FROM ingot_sql_contract WHERE name <> {}", "s3cret")
        )
        async with self.db.transaction() as tx:
            await self._insert(tx, "al", 30)
            async with tx.fetch_all(query):
                with self.assertRaises(SqlStatementError) as caught:
                    await tx.execute(refused)
                self._assert_refused(caught.exception, refused)
                with self.assertRaises(SqlStatementError) as caught:
                    await tx.fetch_one(refused)
                self._assert_refused(caught.exception, refused)
                with self.assertRaises(SqlStatementError) as caught:
                    async with contextlib.AsyncExitStack() as stack:
                        await stack.enter_async_context(tx.fetch_all(refused))
                self._assert_refused(caught.exception, refused)
        self.assertEqual(await self._get_names(), ["al"])

    async def test_rows_are_not_read_after_their_block(self) -> None:
        query = self.db.queries.sql.build(
            Sql("SELECT name FROM ingot_sql_contract WHERE name <> {}", "s3cret")
        )
        async with self.db.transaction() as tx:
            await self._insert(tx, "al", 30)
            async with tx.fetch_all(query) as rows:
                kept = rows
            with self.assertRaises(SqlStatementError) as caught:
                await anext(kept)
        self._assert_refused(caught.exception, query)

    async def test_fetch_one_gives_the_first_row_or_none(self) -> None:
        async with self.db.transaction() as tx:
            query = self.db.queries.sql.build(
                Sql("SELECT age FROM ingot_sql_contract ORDER BY name")
            )
            self.assertIsNone(await tx.fetch_one(query))
            await self._insert(tx, "bo", 12)
            await self._insert(tx, "al", 30)
            self.assertEqual(await tx.fetch_one(query), (30,))
            # the rows left unread hold the connection no longer
            self.assertEqual(await self._insert(tx, "cy", 40), 1)

    async def test_a_constraint_refused_is_an_integrity_error(self) -> None:
        async with self.db.transaction() as tx:
            await self._insert(tx, "al", 30)
        for name, age in (("al", 31), ("bo", None)):
            with self.subTest(name), self.assertRaises(SqlIntegrityError) as caught:
                async with self.db.transaction() as tx:
                    await self._insert(tx, name, age)
            self.assertNotIn("al", str(caught.exception))  # the values out of it
            self.assertIsNotNone(caught.exception.__cause__)
        self.assertEqual(await self._get_names(), ["al"])

    async def test_a_lock_held_elsewhere_is_a_transient_error(self) -> None:
        async with self.hold_lock():
            with self.assertRaises(SqlTransientError):
                async with self.db.transaction() as tx:
                    await self._insert(tx, "al", 30)
        async with self.db.transaction() as tx:
            await self._insert(tx, "al", 30)
        self.assertEqual(await self._get_names(), ["al"])

    async def test_a_table_missing_is_a_database_error(self) -> None:
        query = self.db.queries.sql.build(
            Sql("SELECT * FROM ingot_sql_contract_missing")
        )
        with self.assertRaises(SqlDatabaseError) as caught:
            async with self.db.transaction() as tx:
                await tx.execute(query)
        self.assertIs(type(caught.exception), SqlDatabaseError)

    def _assert_refused(
        self, error: SqlStatementError, statement: Statement[t.Any, t.Any]
    ) -> None:
        self.assertIs(error.sql, statement)
        self.assertNotIn("s3cret", str(error))
        self.assertNotIn("s3cret", repr(error))

    async def _insert(
        self, tx: SqlTransaction[t.Any, t.Any], name: str, age: int | None
    ) -> int:
        sql = Sql("INSERT INTO ingot_sql_contract VALUES ({}, {})", name, age)
        return await tx.execute(self.db.queries.sql.build(sql))

    async def _get_names(self) -> list[str]:
        query = self.db.queries.sql.build(
            Sql[tuple[str]]("SELECT name FROM ingot_sql_contract ORDER BY name")
        )
        async with self.db.transaction() as tx, tx.fetch_all(query) as rows:
            return [name async for (name,) in rows]

    async def _run(self, statement: Statement[t.Any, t.Any]) -> None:
        async with self.db.transaction() as tx:
            await tx.execute(statement)
