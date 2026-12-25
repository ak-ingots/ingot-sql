"""The queries unit of a dialect, no database, and what mypy refuses."""

import itertools
import typing as t
from collections.abc import Iterator

from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_sql.contrib.aiosqlite import Sqlite
from ingot_sql.sql import BoundStatement, SqlStatementError, Statement
from ingot_sql.sql.databases import SqlTransaction
from ingot_sql.sql.queries import BaseSqlQueriesUnit
from ingot_sql.sql.schema import BaseSqlName

from .dialects import DialectsProject, Name, Numbered, NumberedFork


class QueriesTestCase(ProjectTestCase):
    app = ProjectFixture(DialectsProject)

    async def test_the_marks_of_sqlite_have_no_end(self) -> None:
        marks = self.app.sqlite.generate_placeholders()
        self.assertEqual(list(itertools.islice(marks, 1000)), ["?"] * 1000)

    async def test_each_text_takes_its_marks_from_the_first(self) -> None:
        queries = self.app.numbered
        first, second = queries.generate_placeholders(), queries.generate_placeholders()
        # taken by turns: neither counts for the other
        self.assertEqual([next(first), next(second), next(first)], ["$1", "$1", "$2"])

    async def test_sqlite_quotes_a_name_by_double_quotes_a_quote_doubled(self) -> None:
        self.assertEqual(self.app.sqlite.quote_name(Name('a"b`%s')), '"a""b`%s"')

    async def test_a_name_the_driver_cannot_carry_is_refused(self) -> None:
        # a NUL by every dialect, what a backend adds by its own
        for queries, text in (
            (self.app.sqlite, "a\0b"),
            (self.app.numbered, "a\0b"),
            (self.app.numbered, "a%sb"),
        ):
            with self.subTest(queries.name, text=text):
                name = Name(text)
                with self.assertRaises(SqlStatementError) as caught:
                    queries.quote_name(name)
                self.assertIs(caught.exception.sql, name)

    async def test_a_unit_without_its_hooks_names_them(self) -> None:
        with self.assertRaisesRegex(NotImplementedError, "_generate_placeholders"):
            self.app.bare.generate_placeholders()
        with self.assertRaisesRegex(NotImplementedError, "_quote_name"):
            self.app.bare.quote_name(Name("a"))


# What mypy takes and refuses, checked by `make lint`: never called. Each
# `type: ignore` is a line that must be an error, else mypy reports the ignore
# unused.
async def check_runners(
    tx: SqlTransaction[t.Any, Numbered],
    fork_tx: SqlTransaction[t.Any, NumberedFork],
    named: Statement[Numbered, str, int],
    fork: BoundStatement[NumberedFork],
    sqlite: BoundStatement[Sqlite],
) -> None:
    bound = named.bind("bee", 30)
    t.assert_type(bound, BoundStatement[Numbered])
    t.assert_type(await tx.execute(bound), int)
    t.assert_type(await tx.fetch_one(bound), tuple[t.Any, ...] | None)
    # a dialect of the driver's passes, not the other way
    await tx.execute(fork)
    await fork_tx.execute(bound)  # type: ignore[arg-type]

    await tx.execute(sqlite)  # type: ignore[arg-type]
    await tx.fetch_one(sqlite)  # type: ignore[arg-type]
    tx.fetch_all(sqlite)  # type: ignore[arg-type]
    # not bound
    await tx.execute(named)  # type: ignore[arg-type]
    await tx.fetch_one(named)  # type: ignore[arg-type]
    tx.fetch_all(named)  # type: ignore[arg-type]
    # a text
    await tx.execute("SELECT 1")  # type: ignore[arg-type]
    await tx.fetch_one("SELECT 1")  # type: ignore[arg-type]
    tx.fetch_all("SELECT 1")  # type: ignore[arg-type]

    named.bind(30, 30)  # type: ignore[arg-type]
    named.bind("bee")  # type: ignore[call-arg]
    named.bind("bee", 30, 1)  # type: ignore[call-arg]


def check_queries[DialectType](
    queries: BaseSqlQueriesUnit[DialectType], numbered: BaseSqlQueriesUnit[Numbered]
) -> Statement[DialectType, str]:
    numbered.quote_name("users")  # type: ignore[arg-type]

    class Own(BaseSqlQueriesUnit[Numbered]):
        @t.override  # type: ignore[misc]
        def quote_name(self, name: BaseSqlName) -> str:
            return ""

        @t.override  # type: ignore[misc]
        def generate_placeholders(self) -> Iterator[str]:
            return iter(())

    # the author of an addon: a statement of whatever dialect it is given
    return Statement(f"SELECT {next(queries.generate_placeholders())}")
