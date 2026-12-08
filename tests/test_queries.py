"""
The queries of a dialect: a statement built from a template with no database,
its values bound, its names quoted, what a dialect and a builder change.
"""

import sqlite3
import typing as t

from ingots.puer import Slot
from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_sql.sql import Sql, SqlName, SqlStatementError, Statement
from ingot_sql.sql.queries import BaseSqlBuilder, SqlQueriesUnit

from .dialects import (
    DialectsProject,
    Psycopg,
    PsycopgSqlQueriesUnit,
    PsycopgSqlTemplateBuilder,
)

SECRET = "s3cret"


def find_age[DialectType](
    queries: SqlQueriesUnit[DialectType], name: str
) -> Statement[DialectType, tuple[int]]:
    """A query of an addon, written once for any dialect."""
    return queries.sql.build(
        Sql[tuple[int]](
            "SELECT {} FROM {} WHERE {} = {}",
            SqlName("age"),
            SqlName("users"),
            SqlName("name"),
            name,
        )
    )


class BuildTestCase(ProjectTestCase):
    app = ProjectFixture(DialectsProject)

    async def test_a_query_of_ones_own_is_built_with_its_names_quoted(self) -> None:
        statement = find_age(self.app.standard, "bee")
        self.assertEqual(statement.text, 'SELECT "age" FROM "users" WHERE "name" = ?')
        self.assertEqual(statement.values, ("bee",))

    async def test_a_statement_built_runs_on_the_driver(self) -> None:
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        connection.execute("CREATE TABLE users (name TEXT, age INT)")
        connection.execute("INSERT INTO users VALUES ('bee', 30)")
        statement = find_age(self.app.standard, "bee")
        row = connection.execute(statement.text, statement.values).fetchone()
        self.assertEqual(row, (30,))

    async def test_the_values_are_bound_in_their_order_across_fragments(self) -> None:
        adult = Sql("age >= {}", 18)
        named = Sql("{} AND name LIKE {}", adult, "b%")
        statement = self.app.numbered.sql.build(
            Sql("SELECT {} FROM users WHERE {} LIMIT {}", 0, named, 10)
        )
        self.assertEqual(
            statement.text,
            "SELECT $1 FROM users WHERE age >= $2 AND name LIKE $3 LIMIT $4",
        )
        self.assertEqual(statement.values, (0, 18, "b%", 10))

    async def test_a_fragment_used_twice_binds_its_values_twice(self) -> None:
        adult = Sql("age >= {}", 18)
        statement = self.app.numbered.sql.build(Sql("{} OR {}", adult, adult))
        self.assertEqual(statement.text, "age >= $1 OR age >= $2")
        self.assertEqual(statement.values, (18, 18))

    async def test_a_fragment_without_values_is_put_as_it_is(self) -> None:
        order = Sql("ORDER BY name")
        statement = self.app.standard.sql.build(Sql("SELECT name FROM users {}", order))
        self.assertEqual(statement.text, "SELECT name FROM users ORDER BY name")
        self.assertEqual(statement.values, ())

    async def test_an_empty_template_is_an_empty_statement(self) -> None:
        statement = self.app.standard.sql.build(Sql(""))
        self.assertEqual((statement.text, statement.values), ("", ()))

    async def test_a_value_of_any_type_comes_out_as_given(self) -> None:
        values = (None, 0, 1.5, b"{}", ["a"], {"b": 1}, ("c",), object())
        statement = self.app.standard.sql.build(
            Sql("{}, {}, {}, {}, {}, {}, {}, {}", *values)
        )
        self.assertEqual(statement.text, "?, ?, ?, ?, ?, ?, ?, ?")
        self.assertIsInstance(statement.values, tuple)
        self.assertEqual(len(statement.values), len(values))
        for given, bound in zip(values, statement.values):
            self.assertIs(bound, given)

    async def test_a_builder_keeps_nothing_between_two_builds(self) -> None:
        builder = self.app.numbered.sql
        sql = Sql("SELECT {}, {}", 1, 2)
        first = builder.build(sql)
        with self.assertRaises(SqlStatementError):
            builder.build(Sql("SELECT {}, 'a", 3))
        second = builder.build(sql)
        self.assertEqual(first, second)
        self.assertEqual((second.text, second.values), ("SELECT $1, $2", (1, 2)))

    async def test_the_repr_of_a_statement_has_no_value(self) -> None:
        statement = self.app.standard.sql.build(
            Sql("SELECT {} WHERE {}", SECRET, Sql("p = {}", SECRET))
        )
        self.assertIn("SELECT ? WHERE p = ?", repr(statement))
        self.assertNotIn(SECRET, repr(statement))


class NameTestCase(ProjectTestCase):
    app = ProjectFixture(DialectsProject)

    async def test_a_name_is_in_the_text_and_not_among_the_values(self) -> None:
        statement = self.app.standard.sql.build(
            Sql("SELECT {} FROM {}", SqlName("a"), SqlName("t"))
        )
        self.assertEqual(statement.text, 'SELECT "a" FROM "t"')
        self.assertEqual(statement.values, ())

    async def test_a_name_in_a_fragment_is_quoted(self) -> None:
        column = Sql("{} = {}", SqlName("a"), 1)
        statement = self.app.standard.sql.build(Sql("WHERE {}", column))
        self.assertEqual((statement.text, statement.values), ('WHERE "a" = ?', (1,)))

    async def test_what_is_in_a_name_stays_in_its_quotes(self) -> None:
        for name, quoted in (
            ('a"b', '"a""b"'),
            ('a" ; DROP TABLE t; --', '"a"" ; DROP TABLE t; --"'),
            ("it's", '"it\'s"'),
            ("{}", '"{}"'),
            ("{name} {{", '"{name} {{"'),
            ("a?b", '"a?b"'),
            ("/* x", '"/* x"'),
            ("-- x", '"-- x"'),
            ("10%", '"10%"'),
        ):
            with self.subTest(name):
                statement = self.app.standard.sql.build(
                    Sql("SELECT 1 AS {}, {}", SqlName(name), 2)
                )
                self.assertEqual(statement.text, f"SELECT 1 AS {quoted}, ?")
                self.assertEqual(statement.values, (2,))
                connection = sqlite3.connect(":memory:")
                self.addCleanup(connection.close)
                cursor = connection.execute(statement.text, statement.values)
                self.assertEqual(cursor.description[0][0], name)
                self.assertEqual(cursor.fetchone(), (1, 2))

    async def test_a_dialect_quotes_names_its_own_way(self) -> None:
        statement = self.app.connector.sql.build(Sql("SELECT {}", SqlName("a`b")))
        self.assertEqual(statement.text, "SELECT `a``b`")


class DialectTestCase(ProjectTestCase):
    app = ProjectFixture(DialectsProject)

    async def test_an_addon_written_once_gives_the_statement_of_each_dialect(
        self,
    ) -> None:
        for queries, text in (
            (self.app.standard, 'SELECT "age" FROM "users" WHERE "name" = ?'),
            (self.app.numbered, 'SELECT "age" FROM "users" WHERE "name" = $1'),
            (self.app.psycopg, 'SELECT "age" FROM "users" WHERE "name" = %s'),
            (self.app.connector, "SELECT `age` FROM `users` WHERE `name` = %s"),
        ):
            with self.subTest(type(queries).__name__):
                statement = find_age(t.cast(SqlQueriesUnit[t.Any], queries), "bee")
                self.assertEqual((statement.text, statement.values), (text, ("bee",)))

    async def test_the_percent_is_escaped_wherever_it_is_in_the_text(self) -> None:
        statement = self.app.psycopg.sql.build(
            Sql(
                "SELECT 'a%', '%s', \"%\", `%`, [%], 5 % 2 {{%}}, {} -- %s\n"
                "/* %% */ {}",
                "%",
                "%s",
            )
        )
        self.assertEqual(
            statement.text,
            "SELECT 'a%%', '%%s', \"%%\", `%%`, [%%], 5 %% 2 {%%}, %s  \n  %s",
        )
        self.assertEqual(statement.values, ("%", "%s"))

    async def test_the_percent_of_a_fragment_and_a_name_is_escaped_once(
        self,
    ) -> None:
        like = Sql("a LIKE 'b%' AND {} = {}", SqlName("10%"), 1)
        statement = self.app.psycopg.sql.build(Sql("SELECT 1 WHERE {}", like))
        self.assertEqual(
            statement.text, "SELECT 1 WHERE a LIKE 'b%%' AND \"10%%\" = %s"
        )

    async def test_what_the_driver_cannot_carry_is_refused(self) -> None:
        for sql in (
            Sql("SELECT %s"),
            Sql("SELECT '%s', {}", 1),
            Sql('SELECT "%s"'),
            Sql("SELECT `%s`"),
            Sql("SELECT {}", Sql("'%s'")),
            Sql("SELECT {}", SqlName("%s")),
        ):
            with self.subTest(sql.text, values=sql.values):
                with self.assertRaises(SqlStatementError) as caught:
                    self.app.connector.sql.build(sql)
                self.assertEqual(
                    str(caught.exception),
                    "a %s of the text, read as a placeholder",
                )
                self.assertIsInstance(caught.exception.sql, Sql)

    async def test_what_the_driver_carries_is_left_as_it_is(self) -> None:
        statement = self.app.connector.sql.build(Sql("SELECT 'a%' -- 100%\n, {}", "%s"))
        self.assertEqual(statement.text, "SELECT 'a%'  \n, %s")
        self.assertEqual(statement.values, ("%s",))

    async def test_each_owner_of_queries_has_builders_of_its_own(self) -> None:
        self.assertIsNot(self.app.standard.sql, self.app.replica.sql)
        self.assertIs(self.app.standard.sql, self.app.standard.sql)


class ShopTemplateBuilder(PsycopgSqlTemplateBuilder):
    @t.override
    def _get_placeholder(self, number: int) -> str:
        return f":p{number}"


class CountBuilder(BaseSqlBuilder[Psycopg]):
    def build(self, table: str, age: int) -> Statement[Psycopg, tuple[int]]:
        return self._render(
            Sql("SELECT count(*) FROM {} WHERE age > {}", SqlName(table), age)
        )


class CountingQueriesUnit(PsycopgSqlQueriesUnit):
    dql_count = Slot(CountBuilder)


class ShopQueriesUnit(CountingQueriesUnit):
    sql = Slot(ShopTemplateBuilder)


class ShopProject(DialectsProject):
    counting = Slot(CountingQueriesUnit)
    shop = Slot(ShopQueriesUnit)


class BuilderTestCase(ProjectTestCase):
    app = ProjectFixture(ShopProject)

    async def test_a_builder_renders_through_the_template_of_its_unit(self) -> None:
        statement = self.app.counting.dql_count.build("users", 18)
        self.assertEqual(statement.text, 'SELECT count(*) FROM "users" WHERE age > %s')
        self.assertEqual(statement.values, (18,))

    async def test_a_template_builder_replaced_once_is_used_by_the_others(
        self,
    ) -> None:
        self.assertIsInstance(self.app.shop.sql, ShopTemplateBuilder)
        statement = self.app.shop.dql_count.build("users", 18)
        self.assertEqual(statement.text, 'SELECT count(*) FROM "users" WHERE age > :p1')


class RefusalTestCase(ProjectTestCase):
    app = ProjectFixture(DialectsProject)

    async def test_the_error_tells_the_template_refused(self) -> None:
        for sql in (
            Sql("SELECT {}"),
            Sql("SELECT {}", 1, 2),
            Sql("SELECT 'a"),
            Sql("SELECT {0}", 1),
            Sql("SELECT {name}", 1),
            Sql("SELECT {!r}", 1),
            Sql("SELECT {:d}", 1),
        ):
            with self.subTest(sql.text):
                with self.assertRaises(SqlStatementError) as caught:
                    self.app.standard.sql.build(sql)
                self.assertIs(caught.exception.sql, sql)

    async def test_a_nul_character_is_refused_wherever_it_is(self) -> None:
        for sql in (
            Sql("SELECT 1\x00"),
            Sql("SELECT '\x00', {}", SECRET),
            Sql("SELECT {} -- \x00", SECRET),
            Sql("SELECT {} WHERE {}", SECRET, Sql("a\x00")),
            Sql("SELECT {} FROM {}", SECRET, SqlName("a\x00b")),
        ):
            with self.subTest(sql.text):
                with self.assertRaises(SqlStatementError) as caught:
                    self.app.standard.sql.build(sql)
                self.assertIs(caught.exception.sql, sql)
                self.assertNotIn(SECRET, str(caught.exception))

    async def test_a_nul_character_of_a_value_is_bound(self) -> None:
        statement = self.app.standard.sql.build(Sql("SELECT {}", "a\x00b"))
        self.assertEqual(statement.values, ("a\x00b",))

    async def test_the_error_carries_no_value(self) -> None:
        for sql in (
            Sql("SELECT {}", SECRET, SECRET),
            Sql("SELECT {}, {}", SECRET),
            Sql("SELECT 1", SECRET),
            Sql("SELECT '{}'", SECRET),
            Sql("SELECT -- {}", SECRET),
            Sql("SELECT {}, 'a", SECRET),
            Sql("SELECT {}, /* a", SECRET),
            Sql("SELECT {}, {", SECRET),
            Sql("SELECT {name}", SECRET),
            Sql("SELECT {}1", SECRET),
            Sql("SELECT {}, ?", SECRET),
            Sql("SELECT {}, {}", SECRET, Sql(":name")),
            Sql("SELECT {}", Sql("p = '{}'", SECRET)),
            Sql("SELECT {}, {}", SECRET, Sql("'a")),
        ):
            with self.subTest(sql.text):
                with self.assertRaises(SqlStatementError) as caught:
                    self.app.standard.sql.build(sql)
                self.assertNotIn(SECRET, str(caught.exception))
                self.assertNotIn(SECRET, repr(caught.exception))

    async def test_the_error_of_the_driver_hook_carries_no_value(self) -> None:
        sql = Sql("SELECT {}, '%s'", SECRET)
        with self.assertRaises(SqlStatementError) as caught:
            self.app.connector.sql.build(sql)
        self.assertIs(caught.exception.sql, sql)
        self.assertNotIn(SECRET, str(caught.exception))
        self.assertNotIn(SECRET, repr(caught.exception))


# What mypy refuses, checked by `make lint`: never called. Each `type: ignore`
# is a line that must be an error, else mypy reports the ignore unused.
class Mysql:
    pass


class Mariadb(Mysql):
    pass


class Postgresql:
    pass


def take_mysql(statement: Statement[Mysql, t.Any]) -> None:
    pass


def take_mariadb(statement: Statement[Mariadb, t.Any]) -> None:
    pass


def take_ages(statement: Statement[Mysql, tuple[int]]) -> None:
    pass


def check_types(
    mysql: SqlQueriesUnit[Mysql],
    mariadb: SqlQueriesUnit[Mariadb],
    postgresql: SqlQueriesUnit[Postgresql],
) -> None:
    ages = mysql.sql.build(Sql[tuple[int]]("SELECT age FROM users"))
    t.assert_type(ages, Statement[Mysql, tuple[int]])
    t.assert_type(find_age(postgresql, "bee"), Statement[Postgresql, tuple[int]])
    take_ages(ages)
    take_mysql(ages)
    take_mysql(mariadb.sql.build(Sql("SELECT 1")))

    other = postgresql.sql.build(Sql("SELECT 1"))
    take_mysql(other)  # type: ignore[arg-type]
    plain = mysql.sql.build(Sql("SELECT 1"))
    take_mariadb(plain)  # type: ignore[arg-type]
    names = mysql.sql.build(Sql[tuple[str]]("SELECT name FROM users"))
    take_ages(names)  # type: ignore[arg-type]
    take_mysql(Sql("SELECT 1"))  # type: ignore[arg-type]
    take_mysql("SELECT 1")  # type: ignore[arg-type]
    mysql.sql.build("SELECT 1")  # type: ignore[arg-type]


def check_crossed[A, B](a: SqlQueriesUnit[A], b: SqlQueriesUnit[B]) -> None:
    def take_b(statement: Statement[B, t.Any]) -> None:
        pass

    statement = a.sql.build(Sql("SELECT 1"))
    take_b(statement)  # type: ignore[arg-type]
