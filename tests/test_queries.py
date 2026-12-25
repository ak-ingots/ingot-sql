"""
The queries unit of a dialect, ``generate_placeholders`` and ``quote_name``, and the
statements of code written once for any dialect: no database.
"""

import itertools
import re
import typing as t
from collections.abc import Iterator

from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_sql.sql import (
    BoundStatement,
    SqlStatementError,
    Statement,
)
from ingot_sql.sql.databases import SqlTransaction
from ingot_sql.sql.queries import BaseSqlQueriesUnit
from ingot_sql.sql.schema import BaseSqlName, SqlColumn, SqlTable

from .dialects import (
    Connector,
    DialectsProject,
    Mariadb,
    Name,
    Numbered,
    Psycopg,
)


class UsersTable(SqlTable):
    tbl_name = "users"
    name = SqlColumn("name")
    age = SqlColumn("age")


def prepare_find_age[DialectType](
    queries: BaseSqlQueriesUnit[DialectType],
) -> Statement[DialectType, str]:
    """A statement of an addon, prepared once for any dialect."""
    users = UsersTable()
    quote, marks = queries.quote_name, queries.generate_placeholders()
    return Statement(
        f"SELECT {quote(users.age)} FROM {quote(users)}"
        f" WHERE {quote(users.name)} = {next(marks)}"
    )


def count_users[DialectType](
    queries: BaseSqlQueriesUnit[DialectType],
    *,
    min_age: int | None = None,
    names: tuple[str, ...] = (),
    max_age: int | None = None,
) -> BoundStatement[DialectType]:
    """A text of its own on each call, bound at once."""
    users = UsersTable()
    quote, marks = queries.quote_name, queries.generate_placeholders()
    conditions: list[str] = []
    values: list[t.Any] = []
    if min_age is not None:
        conditions.append(f"{quote(users.age)} >= {next(marks)}")
        values.append(min_age)
    if names:
        listed = ", ".join(itertools.islice(marks, len(names)))
        conditions.append(f"{quote(users.name)} IN ({listed})")
        values.extend(names)
    if max_age is not None:
        conditions.append(f"{quote(users.age)} <= {next(marks)}")
        values.append(max_age)
    text = f"SELECT count(*) FROM {quote(users)}"
    if conditions:
        text += f" WHERE {' AND '.join(conditions)}"
    return BoundStatement(text=text, values=tuple(values))


class PlaceholderTestCase(ProjectTestCase):
    app = ProjectFixture(DialectsProject)

    async def test_each_dialect_marks_a_value_its_own_way(self) -> None:
        for queries, marks in (
            (self.app.sqlite, ["?", "?", "?"]),
            (self.app.psycopg, ["%s", "%s", "%s"]),
            (self.app.connector, ["%s", "%s", "%s"]),
            (self.app.numbered, ["$1", "$2", "$3"]),
        ):
            with self.subTest(queries.name):
                given = queries.generate_placeholders()
                self.assertEqual([next(given) for _ in range(3)], marks)

    async def test_the_marks_have_no_end(self) -> None:
        for queries in (self.app.sqlite, self.app.numbered):
            with self.subTest(queries.name):
                given = list(itertools.islice(queries.generate_placeholders(), 1000))
                self.assertEqual(len(given), 1000)
        numbered = list(
            itertools.islice(self.app.numbered.generate_placeholders(), 1000)
        )
        self.assertEqual(numbered, [f"${n}" for n in range(1, 1001)])

    async def test_each_call_starts_at_the_first_mark(self) -> None:
        queries = self.app.numbered
        first, second = queries.generate_placeholders(), queries.generate_placeholders()
        self.assertIsNot(first, second)
        # taken by turns: neither counts for the other
        self.assertEqual(next(first), "$1")
        self.assertEqual(next(second), "$1")
        self.assertEqual(next(first), "$2")
        self.assertEqual(next(first), "$3")
        self.assertEqual(next(second), "$2")
        # a text begun after those still starts at the first
        self.assertEqual(next(queries.generate_placeholders()), "$1")

    async def test_a_condition_an_in_and_a_condition_are_numbered_in_order(
        self,
    ) -> None:
        bound = count_users(
            self.app.numbered, min_age=18, names=("a", "b", "c"), max_age=65
        )
        self.assertEqual(
            bound.text,
            'SELECT count(*) FROM "users" WHERE "age" >= $1'
            ' AND "name" IN ($2, $3, $4) AND "age" <= $5',
        )
        self.assertEqual(bound.values, (18, "a", "b", "c", 65))
        # the number of a mark is the place of its value
        numbers = [int(number) for number in re.findall(r"\$(\d+)", bound.text)]
        self.assertEqual(numbers, list(range(1, len(bound.values) + 1)))

    async def test_pieces_joined_by_hand_take_their_marks_from_one_iterator(
        self,
    ) -> None:
        marks = self.app.numbered.generate_placeholders()
        adult = f"age >= {next(marks)}"
        named = f"name IN ({', '.join(itertools.islice(marks, 2))})"
        recent = f"age <= {next(marks)}"
        bound = BoundStatement[Numbered](
            text=f"SELECT 1 WHERE {adult} AND {named} AND {recent}",
            values=(18, "a", "b", 65),
        )
        self.assertEqual(
            bound.text,
            "SELECT 1 WHERE age >= $1 AND name IN ($2, $3) AND age <= $4",
        )

    async def test_a_unit_without_its_hook_raises_at_the_call_naming_it(
        self,
    ) -> None:
        with self.assertRaises(NotImplementedError) as caught:
            self.app.bare.generate_placeholders()
        self.assertIn("_generate_placeholders", str(caught.exception))

    async def test_the_two_calls_are_final(self) -> None:
        for name in ("generate_placeholders", "quote_name"):
            with self.subTest(name):
                self.assertTrue(getattr(BaseSqlQueriesUnit, name).__final__)


class QuoteNameTestCase(ProjectTestCase):
    app = ProjectFixture(DialectsProject)

    async def test_each_dialect_quotes_a_name_its_own_way(self) -> None:
        for queries, name, text in (
            (self.app.sqlite, "a", '"a"'),
            (self.app.sqlite, 'a"b', '"a""b"'),
            (self.app.sqlite, "x; DROP TABLE t; --", '"x; DROP TABLE t; --"'),
            (self.app.sqlite, "{} ? :a '", '"{} ? :a \'"'),
            (self.app.connector, "a", "`a`"),
            (self.app.connector, "a`b", "`a``b`"),
            (self.app.connector, "10%", "`10%`"),
            (self.app.psycopg, 'a"b', '"a""b"'),
            (self.app.psycopg, "10%", '"10%%"'),
        ):
            with self.subTest(queries.name, name=name):
                self.assertEqual(queries.quote_name(Name(name)), text)

    async def test_a_name_is_quoted_as_what_get_name_gives(self) -> None:
        users = UsersTable()
        self.assertEqual(self.app.sqlite.quote_name(users), '"users"')
        self.assertEqual(self.app.connector.quote_name(users.age), "`age`")

    async def test_a_nul_in_a_name_is_refused_by_every_dialect(self) -> None:
        for queries in (self.app.sqlite, self.app.psycopg, self.app.connector):
            for text in ("a\0b", "\0"):
                with self.subTest(queries.name, name=text):
                    name = Name(text)
                    with self.assertRaises(SqlStatementError) as caught:
                        queries.quote_name(name)
                    self.assertIs(caught.exception.sql, name)

    async def test_a_nul_is_refused_before_the_hook_and_a_bare_unit(self) -> None:
        for queries in (self.app.unreached, self.app.bare):
            with self.subTest(queries.name):
                with self.assertRaises(SqlStatementError):
                    queries.quote_name(Name("a\0b"))

    async def test_a_placeholder_in_a_name_is_refused_by_the_connector_alone(
        self,
    ) -> None:
        name = Name("a%sb")
        with self.assertRaises(SqlStatementError) as caught:
            self.app.connector.quote_name(name)
        self.assertIs(caught.exception.sql, name)
        self.assertEqual(self.app.sqlite.quote_name(name), '"a%sb"')
        self.assertEqual(self.app.psycopg.quote_name(name), '"a%%sb"')

    async def test_a_name_with_no_such_mark_passes_the_connector(self) -> None:
        for text in ("a%", "%", "s%", "a%b"):
            with self.subTest(text):
                self.assertEqual(self.app.connector.quote_name(Name(text)), f"`{text}`")

    async def test_a_unit_without_its_name_hook_names_it(self) -> None:
        with self.assertRaises(NotImplementedError) as caught:
            self.app.bare.quote_name(Name("a"))
        self.assertIn("_quote_name", str(caught.exception))


class GenericAddonTestCase(ProjectTestCase):
    app = ProjectFixture(DialectsProject)

    async def test_a_statement_prepared_once_gives_the_text_of_each_dialect(
        self,
    ) -> None:
        for queries, text in (
            (self.app.sqlite, 'SELECT "age" FROM "users" WHERE "name" = ?'),
            (self.app.psycopg, 'SELECT "age" FROM "users" WHERE "name" = %s'),
            (self.app.connector, "SELECT `age` FROM `users` WHERE `name` = %s"),
            (self.app.numbered, 'SELECT "age" FROM "users" WHERE "name" = $1'),
        ):
            with self.subTest(queries.name):
                statement = prepare_find_age(t.cast(BaseSqlQueriesUnit[t.Any], queries))
                first, second = statement.bind("bee"), statement.bind("bo")
                self.assertEqual((first.text, first.values), (text, ("bee",)))
                self.assertEqual((second.text, second.values), (text, ("bo",)))

    async def test_a_query_put_together_on_a_call_has_its_marks_and_values(
        self,
    ) -> None:
        names = ("a", "b", "c")
        for queries, mark, quote in (
            (self.app.sqlite, "?", '"'),
            (self.app.psycopg, "%s", '"'),
            (self.app.connector, "%s", "`"),
        ):
            with self.subTest(queries.name):
                typed = t.cast(BaseSqlQueriesUnit[t.Any], queries)
                q = quote
                bound = count_users(typed, min_age=18, names=names)
                self.assertEqual(
                    bound.text,
                    f"SELECT count(*) FROM {q}users{q} WHERE {q}age{q} >= {mark}"
                    f" AND {q}name{q} IN ({mark}, {mark}, {mark})",
                )
                self.assertEqual(bound.values, (18, "a", "b", "c"))

    async def test_an_in_of_one_value_and_of_none(self) -> None:
        sqlite = t.cast(BaseSqlQueriesUnit[t.Any], self.app.sqlite)
        one = count_users(sqlite, names=("a",))
        self.assertEqual(
            (one.text, one.values),
            ('SELECT count(*) FROM "users" WHERE "name" IN (?)', ("a",)),
        )
        none = count_users(sqlite)
        self.assertEqual((none.text, none.values), ('SELECT count(*) FROM "users"', ()))


class RemovedTestCase(ProjectTestCase):
    async def test_the_template_and_the_single_placeholder_are_gone(self) -> None:
        for name in ("create_template", "get_placeholder"):
            with self.subTest(name):
                self.assertFalse(hasattr(BaseSqlQueriesUnit, name))


# What mypy refuses, checked by `make lint`: never called. Each `type: ignore`
# is a line that must be an error, else mypy reports the ignore unused.
async def check_runners(
    tx: SqlTransaction[t.Any, Connector],
    named: Statement[Connector, str, int],
    mariadb: BoundStatement[Mariadb],
    psycopg: BoundStatement[Psycopg],
) -> None:
    await tx.execute(named.bind("bee", 30))
    await tx.fetch_one(named.bind("bee", 30))
    tx.fetch_all(named.bind("bee", 30))
    # a dialect of the connector's passes
    await tx.execute(mariadb)
    await tx.fetch_one(mariadb)
    tx.fetch_all(mariadb)
    row = await tx.fetch_one(named.bind("bee", 30))
    t.assert_type(row, tuple[t.Any, ...] | None)

    await tx.execute(psycopg)  # type: ignore[arg-type]
    await tx.fetch_one(psycopg)  # type: ignore[arg-type]
    tx.fetch_all(psycopg)  # type: ignore[arg-type]
    # not bound
    await tx.execute(named)  # type: ignore[arg-type]
    await tx.fetch_one(named)  # type: ignore[arg-type]
    tx.fetch_all(named)  # type: ignore[arg-type]
    # a text
    await tx.execute("DELETE FROM users")  # type: ignore[arg-type]
    await tx.fetch_one("SELECT 1")  # type: ignore[arg-type]
    tx.fetch_all("SELECT 1")  # type: ignore[arg-type]


async def check_reverse(
    tx: SqlTransaction[t.Any, Mariadb], bound: BoundStatement[Connector]
) -> None:
    # a statement of the parent dialect does not go to the child
    await tx.execute(bound)  # type: ignore[arg-type]


def check_bind(named: Statement[Connector, str, int]) -> None:
    t.assert_type(named.bind("bee", 30), BoundStatement[Connector])
    named.bind(30, 30)  # type: ignore[arg-type]
    named.bind("bee", None)  # type: ignore[arg-type]
    named.bind("bee")  # type: ignore[call-arg]
    named.bind("bee", 30, 1)  # type: ignore[call-arg]
    named.bind()  # type: ignore[call-arg]


def check_declared(mysql: Statement[Connector, str]) -> None:
    crossed: Statement[Psycopg, str] = mysql  # type: ignore[assignment]
    other: Statement[Connector, int] = mysql  # type: ignore[assignment]
    # not told: two marks for one value, the text of another dialect
    Statement[Connector, str]("SELECT ?, ?")
    del crossed, other


def check_queries(
    connector: BaseSqlQueriesUnit[Connector], psycopg: BaseSqlQueriesUnit[Psycopg]
) -> None:
    t.assert_type(prepare_find_age(psycopg), Statement[Psycopg, str])
    t.assert_type(count_users(connector), BoundStatement[Connector])
    t.assert_type(next(connector.generate_placeholders()), str)
    connector.quote_name("users")  # type: ignore[arg-type]
    connector.quote_name(UsersTable.age)  # type: ignore[arg-type]

    class Own(BaseSqlQueriesUnit[Connector]):
        @t.override  # type: ignore[misc]
        def quote_name(self, name: BaseSqlName) -> str:
            return ""

        @t.override  # type: ignore[misc]
        def generate_placeholders(self) -> Iterator[str]:
            return iter(())


async def check_crossed[A, B](
    a: BaseSqlQueriesUnit[A], b: BaseSqlQueriesUnit[B], tx: SqlTransaction[t.Any, B]
) -> None:
    statement: Statement[A, str] = Statement(
        f"SELECT {next(a.generate_placeholders())}"
    )
    await tx.execute(statement.bind("a"))  # type: ignore[arg-type]
    del b
