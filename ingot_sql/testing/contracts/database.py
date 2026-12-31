"""
The contract of a database: what a backend guarantees, whatever its driver.
Its statements are of the SQL every backend speaks, written with the queries
of the database, on tables of their own.
"""

__all__ = ("SqlDatabaseContract",)

import abc
import asyncio
import contextlib
import time
import typing as t

from ingot_sql.sql import (
    BoundStatement,
    SqlDatabaseError,
    SqlIntegrityError,
    SqlStatementError,
    SqlTransientError,
    Statement,
)
from ingot_sql.sql.databases import BaseSqlDatabase, SqlTransaction
from ingot_sql.sql.schema import BaseSqlName, SqlColumn, SqlTable

from .base import BaseSqlContract

ROWS: t.Final = 250  # more than a batch of a driver, a hundred or so
MOMENTS: t.Final = 40
SECRET: t.Final = "s3cret"


class Failure(Exception):
    pass


class ContractTable(SqlTable):
    tbl_name = "ingot_sql_contract"
    name = SqlColumn("name")
    age = SqlColumn("age")


class Name(BaseSqlName):
    def __init__(self, name: str) -> None:
        self._name = name

    @t.override
    def get_name(self) -> str:
        return self._name


class SqlDatabaseContract(BaseSqlContract):
    """
    The default database of a project: a transaction commits, rolls back on
    an error and a cancellation, never loses its rows in silence, holds its
    connection alone; the ``queries`` of the database give statements the
    server reads as written, their values bound and their names quoted; the
    rows stream; values that do not match the text are an error of the
    database; the errors of the driver are those of the core, by kind.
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
        self._table = table = ContractTable()
        self._quote = self.db.queries.quote_name
        quote, marks = self._quote, self.db.queries.generate_placeholders()
        drop = BoundStatement[t.Any](text=f"DROP TABLE IF EXISTS {quote(table)}")
        create = BoundStatement[t.Any](
            text=f"CREATE TABLE {quote(table)}"
            f" ({quote(table.name)} VARCHAR(100) PRIMARY KEY,"
            f" {quote(table.age)} INT NOT NULL)"
        )
        self._insert = Statement[t.Any, str, int | None](
            f"INSERT INTO {quote(table)} VALUES ({next(marks)}, {next(marks)})"
        )
        async with self.db.transaction() as tx:
            await tx.execute(drop)
            await tx.execute(create)
        self.addAsyncCleanup(self._run, drop)

    async def test_a_transaction_commits_at_the_end_of_its_block(self) -> None:
        async with self.db.transaction() as tx:
            self.assertEqual(await self._add(tx, "al", 30), 1)
        self.assertEqual(await self._get_names(), ["al"])

    async def test_an_error_of_the_block_rolls_back_and_leaves_as_it_is(
        self,
    ) -> None:
        with self.assertRaises(Failure):
            async with self.db.transaction() as tx:
                await self._add(tx, "al", 30)
                raise Failure()
        self.assertEqual(await self._get_names(), [])

    async def test_rows_written_beside_an_error_caught_are_never_lost_in_silence(
        self,
    ) -> None:
        async with self.db.transaction() as tx:
            await self._add(tx, "al", 30)
        kept = ["al", "bo"]
        try:
            async with self.db.transaction() as tx:
                await self._add(tx, "bo", 30)
                with contextlib.suppress(SqlIntegrityError):
                    await self._add(tx, "al", 30)
        except SqlDatabaseError:
            kept = ["al"]
        self.assertCountEqual(await self._get_names(), kept)

    async def test_a_cancellation_rolls_back(self) -> None:
        inserted = asyncio.Event()

        async def insert_then_wait() -> None:
            async with self.db.transaction() as tx:
                await self._add(tx, "al", 30)
                inserted.set()
                await asyncio.sleep(60)

        task = asyncio.create_task(insert_then_wait())
        # bounded: an insert that fails sets nothing
        await asyncio.wait_for(inserted.wait(), 10)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(await self._get_names(), [])

    async def test_a_cancellation_at_any_moment_leaves_no_transaction_open(
        self,
    ) -> None:
        async def insert(name: str) -> None:
            async with self.db.transaction() as tx:
                await self._add(tx, name, 30)

        start = time.perf_counter()
        for i in range(5):
            await insert(f"whole {i}")
        whole = (time.perf_counter() - start) / 5
        # spread over BEGIN, the insert and COMMIT, once or again soon after
        for step in range(MOMENTS):
            for turns in (None, step % 7):
                with self.subTest(step=step, again=turns):
                    task = asyncio.create_task(insert(f"{step} {turns}"))
                    until = time.perf_counter() + whole * step / MOMENTS
                    while time.perf_counter() < until and not task.done():
                        await asyncio.sleep(0)
                    task.cancel()
                    if turns is not None:
                        for _ in range(turns):
                            await asyncio.sleep(0)
                        task.cancel()
                    async with asyncio.timeout(20):
                        await asyncio.wait({task})
                        if not task.cancelled():
                            self.assertIsNone(task.exception())
                        # a row seen, then gone with a rollback, was of a
                        # transaction left open; one that appears is of a
                        # COMMIT the server was still at
                        seen = await self._get_names_of_each_connection()
                        names = await self._get_names()
                        for rows in seen:
                            self.assertEqual(set(rows) - set(names), set())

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

    async def test_the_values_of_pieces_joined_by_hand_are_bound_in_order(
        self,
    ) -> None:
        table = self._table
        quote, marks = self._quote, self.db.queries.generate_placeholders()
        adult = f"{quote(table.age)} >= {next(marks)}"
        named = f"{quote(table.name)} LIKE {next(marks)}"
        query = BoundStatement[t.Any](
            text=f"SELECT {quote(table.name)} FROM {quote(table)}"
            f" WHERE {adult} AND {named} ORDER BY {quote(table.name)}",
            values=(18, "b%"),
        )
        async with self.db.transaction() as tx:
            for name, age in (("al", 30), ("bo", 12), ("b'; DROP TABLE x; --", 40)):
                await self._add(tx, name, age)
            async with tx.fetch_all(query) as rows:
                self.assertEqual(
                    [row async for row in rows], [("b'; DROP TABLE x; --",)]
                )

    async def test_the_values_reach_the_server_as_given(self) -> None:
        values = ("{}", "it's", 'say "x"', "?", "%s", "-- /* #", 1)
        marks = self.db.queries.generate_placeholders()
        listed = ", ".join(next(marks) for _ in values)
        query = BoundStatement[t.Any](text=f"SELECT {listed}", values=values)
        async with self.db.transaction() as tx:
            self.assertEqual(await tx.fetch_one(query), values)

    async def test_a_name_stays_one_name_whatever_is_in_it(self) -> None:
        quote = self._quote
        names = ('a"b', "a`b", "10%", 'a"`10%b')
        for number, name in enumerate(names):
            with self.subTest(name):
                table, column = Name(f"ingot_sql_names_{number}_{name}"), Name(name)
                drop = BoundStatement[t.Any](
                    text=f"DROP TABLE IF EXISTS {quote(table)}"
                )
                self.addAsyncCleanup(self._run, drop)
                marks = self.db.queries.generate_placeholders()
                insert = Statement[t.Any, int](
                    f"INSERT INTO {quote(table)} ({quote(column)})"
                    f" VALUES ({next(marks)})"
                )
                marks = self.db.queries.generate_placeholders()
                find = Statement[t.Any, int](
                    f"SELECT {quote(column)} FROM {quote(table)}"
                    f" WHERE {quote(column)} = {next(marks)}"
                )
                async with self.db.transaction() as tx:
                    await tx.execute(drop)
                    await tx.execute(
                        BoundStatement(
                            text=f"CREATE TABLE {quote(table)} ({quote(column)} INT)"
                        )
                    )
                    await tx.execute(insert.bind(1))
                    self.assertEqual(await tx.fetch_one(find.bind(1)), (1,))

    async def test_a_statement_bound_twice_runs_twice_with_its_rows(self) -> None:
        table = self._table
        quote, marks = self._quote, self.db.queries.generate_placeholders()
        find = Statement[t.Any, str](
            f"SELECT {quote(table.age)} FROM {quote(table)}"
            f" WHERE {quote(table.name)} = {next(marks)}"
        )
        async with self.db.transaction() as tx:
            await self._add(tx, "al", 30)
            await self._add(tx, "bo", 12)
            first, second = find.bind("al"), find.bind("bo")
            self.assertEqual(first.text, second.text)
            self.assertEqual(await tx.fetch_one(first), (30,))
            self.assertEqual(await tx.fetch_one(second), (12,))
            # a bound statement is not spent by a run
            self.assertEqual(await tx.fetch_one(first), (30,))
            async with tx.fetch_all(second) as rows:
                self.assertEqual([row async for row in rows], [(12,)])

    async def test_values_that_do_not_match_the_text_are_a_database_error(
        self,
    ) -> None:
        table = self._table
        quote, marks = self._quote, self.db.queries.generate_placeholders()
        selected = f"SELECT {quote(table.age)} FROM {quote(table)}"
        one_mark = f"{selected} WHERE {quote(table.name)} = {next(marks)}"
        marks = self.db.queries.generate_placeholders()
        two_marks = (
            f"{selected} WHERE {quote(table.name)} = {next(marks)}"
            f" OR {quote(table.name)} = {next(marks)}"
        )
        mismatched = (
            ("one value for two marks", two_marks, (SECRET,)),
            ("two values for one mark", one_mark, (SECRET, SECRET)),
            ("no value for a mark", one_mark, ()),
            ("one value for no mark", selected, (SECRET,)),
        )
        for run in ("execute", "fetch_one", "fetch_all"):
            for what, text, values in mismatched:
                with self.subTest(f"{run}: {what}"):
                    bound = BoundStatement[t.Any](text=text, values=values)
                    is_entered = False
                    with self.assertRaises(SqlDatabaseError) as caught:
                        async with self.db.transaction() as tx:
                            await self._add(tx, "al", 30)
                            if run == "execute":
                                await tx.execute(bound)
                            elif run == "fetch_one":
                                await tx.fetch_one(bound)
                            else:
                                # the rows are asked for at the first read
                                async with tx.fetch_all(bound) as rows:
                                    is_entered = True
                                    await anext(rows)
                    self.assertEqual(is_entered, run == "fetch_all")
                    self.assertNotIn(SECRET, str(caught.exception))
                    self.assertNotIn(SECRET, repr(caught.exception))
                    # the insert is rolled back, and the next transaction works
                    self.assertEqual(await self._get_names(), [])

    async def test_execute_tells_the_rows_changed(self) -> None:
        table = self._table
        quote, marks = self._quote, self.db.queries.generate_placeholders()
        update = BoundStatement[t.Any](
            text=f"UPDATE {quote(table)} SET {quote(table.age)} = {next(marks)}"
            f" WHERE {quote(table.age)} = {next(marks)}",
            values=(31, 30),
        )
        async with self.db.transaction() as tx:
            for name in ("al", "bo", "cy"):
                await self._add(tx, name, 30)
            self.assertEqual(await tx.execute(update), 3)

    async def test_the_rows_are_read_as_they_come(self) -> None:
        table, column = Name("ingot_sql_contract_rows"), Name("n")
        quote, marks = self._quote, self.db.queries.generate_placeholders()
        drop = BoundStatement[t.Any](text=f"DROP TABLE IF EXISTS {quote(table)}")
        create = BoundStatement[t.Any](
            text=f"CREATE TABLE {quote(table)} ({quote(column)} BIGINT)"
        )
        insert = Statement[t.Any, int](
            f"INSERT INTO {quote(table)} VALUES ({next(marks)})"
        )
        # the last row has no absolute value: its error comes when it is read
        query = BoundStatement[t.Any](
            text=f"SELECT abs({quote(column)}) FROM {quote(table)}"
        )
        self.addAsyncCleanup(self._run, drop)
        async with self.db.transaction() as tx:
            await tx.execute(drop)
            await tx.execute(create)
            for n in (*range(ROWS), -(2**63)):
                await tx.execute(insert.bind(n))
        read: list[int] = []
        with self.assertRaises(SqlDatabaseError):
            async with self.db.transaction() as tx, tx.fetch_all(query) as rows:
                async for (n,) in rows:
                    read.append(n)
        # a batch at least came before the error, in the order of the rows
        self.assertGreater(len(read), 0)
        self.assertEqual(read, list(range(len(read))))

    async def test_rows_are_read_to_the_end_or_closed_with_their_block(self) -> None:
        table, quote = self._table, self._quote
        query = BoundStatement[t.Any](
            text=f"SELECT {quote(table.age)} FROM {quote(table)}"
            f" ORDER BY {quote(table.name)}"
        )
        drop = BoundStatement[t.Any](text=f"DROP TABLE {quote(table)}")
        async with self.db.transaction() as tx:
            for n in range(ROWS):
                await self._add(tx, f"n{n:04}", n)
            async with tx.fetch_all(query) as rows:
                self.assertEqual([age async for (age,) in rows], list(range(ROWS)))
            with self.assertRaises(Failure):
                async with tx.fetch_all(query) as left:
                    self.assertEqual(await anext(left), (0,))
                    raise Failure()
            # refused by a server while a cursor of the table is open
            await tx.execute(drop)

    async def test_no_statement_runs_while_rows_are_read(self) -> None:
        table = self._table
        quote, marks = self._quote, self.db.queries.generate_placeholders()
        query = BoundStatement[t.Any](
            text=f"SELECT {quote(table.name)} FROM {quote(table)}"
        )
        refused = BoundStatement[t.Any](
            text=f"DELETE FROM {quote(table)}"
            f" WHERE {quote(table.name)} <> {next(marks)}",
            values=(SECRET,),
        )
        async with self.db.transaction() as tx:
            await self._add(tx, "al", 30)
            async with tx.fetch_all(query):
                for run in (
                    tx.execute,
                    tx.fetch_one,
                    lambda statement: tx.fetch_all(statement).__aenter__(),
                ):
                    with self.assertRaises(SqlStatementError) as caught:
                        await run(refused)
                    self._assert_refused(caught.exception, refused)
        self.assertEqual(await self._get_names(), ["al"])

    async def test_rows_are_not_read_after_their_block(self) -> None:
        table = self._table
        quote, marks = self._quote, self.db.queries.generate_placeholders()
        query = BoundStatement[t.Any](
            text=f"SELECT {quote(table.name)} FROM {quote(table)}"
            f" WHERE {quote(table.name)} <> {next(marks)}",
            values=(SECRET,),
        )
        async with self.db.transaction() as tx:
            await self._add(tx, "al", 30)
            async with tx.fetch_all(query) as rows:
                kept = rows
            with self.assertRaises(SqlStatementError) as caught:
                await anext(kept)
        self._assert_refused(caught.exception, query)

    async def test_fetch_one_gives_the_first_row_or_none(self) -> None:
        table = self._table
        quote = self._quote
        query = BoundStatement[t.Any](
            text=f"SELECT {quote(table.age)} FROM {quote(table)}"
            f" ORDER BY {quote(table.name)}"
        )
        async with self.db.transaction() as tx:
            self.assertIsNone(await tx.fetch_one(query))
            await self._add(tx, "bo", 12)
            await self._add(tx, "al", 30)
            self.assertEqual(await tx.fetch_one(query), (30,))
            # the rows left unread hold the connection no longer
            self.assertEqual(await self._add(tx, "cy", 40), 1)

    async def test_a_constraint_refused_is_an_integrity_error(self) -> None:
        async with self.db.transaction() as tx:
            await self._add(tx, SECRET, 30)
        for name, age in ((SECRET, 31), (f"{SECRET}, no age", None)):
            with self.subTest(name), self.assertRaises(SqlIntegrityError) as caught:
                async with self.db.transaction() as tx:
                    await self._add(tx, name, age)
            self.assertNotIn(SECRET, repr(caught.exception))
            self.assertIsNotNone(caught.exception.__cause__)
        self.assertEqual(await self._get_names(), [SECRET])

    async def test_a_lock_held_elsewhere_is_a_transient_error(self) -> None:
        async with self.hold_lock():
            with self.assertRaises(SqlTransientError):
                async with self.db.transaction() as tx:
                    await self._add(tx, "al", 30)
        async with self.db.transaction() as tx:
            await self._add(tx, "al", 30)
        self.assertEqual(await self._get_names(), ["al"])

    async def test_a_table_missing_is_a_database_error(self) -> None:
        quote = self._quote
        query = BoundStatement[t.Any](
            text=f"SELECT * FROM {quote(Name('ingot_sql_contract_missing'))}"
        )
        with self.assertRaises(SqlDatabaseError) as caught:
            async with self.db.transaction() as tx:
                await tx.execute(query)
        self.assertIs(type(caught.exception), SqlDatabaseError)

    def _assert_refused(
        self, error: SqlStatementError, statement: BoundStatement[t.Any]
    ) -> None:
        self.assertIs(error.sql, statement)
        self.assertNotIn(SECRET, str(error))
        self.assertNotIn(SECRET, repr(error))

    async def _add(
        self, tx: SqlTransaction[t.Any, t.Any], name: str, age: int | None
    ) -> int:
        return await tx.execute(self._insert.bind(name, age))

    async def _get_names(self) -> list[str]:
        table = self._table
        quote = self._quote
        query = BoundStatement[t.Any](
            text=f"SELECT {quote(table.name)} FROM {quote(table)}"
            f" ORDER BY {quote(table.name)}"
        )
        async with self.db.transaction() as tx, tx.fetch_all(query) as rows:
            return [name async for (name,) in rows]

    async def _get_names_of_each_connection(self) -> list[list[str]]:
        seen: list[list[str]] = []
        query = BoundStatement[t.Any](
            text=f"SELECT {self._quote(self._table.name)}"
            f" FROM {self._quote(self._table)}"
        )
        with contextlib.suppress(Failure):
            async with contextlib.AsyncExitStack() as stack:
                for _ in range(self.db._get_pool_size()):
                    tx = await stack.enter_async_context(self.db.transaction())
                    async with tx.fetch_all(query) as rows:
                        seen.append([name async for (name,) in rows])
                raise Failure()
        return seen

    async def _run(self, statement: BoundStatement[t.Any]) -> None:
        async with self.db.transaction() as tx:
            await tx.execute(statement)
