"""
The ``BaseSqlTemplate`` of a dialect and its queries unit: a statement built with no
database, its values bound, its names quoted, its fragments spliced.
"""

import importlib.util
import typing as t

from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_sql import sql as ingot_sql_sql
from ingot_sql.contrib import aiosqlite as ingot_sql_aiosqlite
from ingot_sql.contrib.aiosqlite import SqliteTemplate
from ingot_sql.settings import SqlConfigs
from ingot_sql.sql import (
    BaseSqlTemplate,
    SqlName,
    SqlStatementError,
    SqlValue,
    Statement,
)
from ingot_sql.sql import queries as ingot_sql_queries
from ingot_sql.sql.queries import BaseSqlQueriesUnit

from .dialects import (
    Connector,
    ConnectorTemplate,
    DialectsProject,
    Psycopg,
    PsycopgTemplate,
)

SECRET = "s3cret"


def find_age[DialectType](
    queries: BaseSqlQueriesUnit[DialectType], name: str
) -> Statement[DialectType, tuple[int]]:
    """A query of an addon, written once for any dialect."""
    template: BaseSqlTemplate[DialectType, tuple[int]] = queries.create_template(
        "SELECT {} FROM {} WHERE {} = {}"
    )
    return template.build(SqlName("age"), SqlName("users"), SqlName("name"), name)


class BuildTestCase(ProjectTestCase):
    async def test_a_value_is_bound_by_the_placeholder_of_the_driver(self) -> None:
        for cls, text in (
            (SqliteTemplate, "SELECT ?, ?"),
            (PsycopgTemplate, "SELECT %s, %s"),
            (ConnectorTemplate, "SELECT %s, %s"),
        ):
            with self.subTest(cls.__name__):
                statement = cls("SELECT {}, {}").build("a", 2)
                self.assertEqual((statement.text, statement.values), (text, ("a", 2)))

    async def test_a_template_without_placeholders_takes_no_params(self) -> None:
        for text in ("SELECT 1", ""):
            with self.subTest(text):
                statement = SqliteTemplate(text).build()
                self.assertEqual((statement.text, statement.values), (text, ()))

    async def test_a_value_of_any_sql_type_comes_out_as_given(self) -> None:
        values: tuple[SqlValue, ...] = ("a", 1, True, 1.5, b"{}", None)
        statement = SqliteTemplate("{}, {}, {}, {}, {}, {}").build(*values)
        self.assertIsInstance(statement.values, tuple)
        for given, bound in zip(values, statement.values, strict=True):
            self.assertIs(bound, given)

    async def test_the_type_of_a_value_is_not_checked_at_run_time(self) -> None:
        value = t.cast(t.Any, ["not", "a", "value"])
        statement = SqliteTemplate("SELECT {}").build(value)
        self.assertEqual(statement.text, "SELECT ?")
        self.assertIs(statement.values[0], value)

    async def test_params_not_matching_the_placeholders_are_refused(self) -> None:
        for text, params in (
            ("SELECT {}", ()),
            ("SELECT {}", (SECRET, SECRET)),
            ("SELECT 1", (SECRET,)),
            ("SELECT {}, {}", (SECRET,)),
        ):
            with self.subTest(text, params=len(params)):
                template = SqliteTemplate(text)
                with self.assertRaises(SqlStatementError) as caught:
                    template.build(*params)
                self.assertIs(caught.exception.sql, template)
                self.assertNotIn(SECRET, str(caught.exception))
                self.assertNotIn(SECRET, repr(caught.exception))

    async def test_a_template_builds_many_statements_and_keeps_nothing(self) -> None:
        template = ConnectorTemplate("SELECT {}")
        first = template.build(1)
        with self.assertRaises(SqlStatementError):
            template.build(1, 2)
        second = template.build(2)
        self.assertEqual((first.text, first.values), ("SELECT %s", (1,)))
        self.assertEqual((second.text, second.values), ("SELECT %s", (2,)))

    async def test_the_repr_of_a_statement_built_has_no_value(self) -> None:
        older = SqliteTemplate("p = {}").build(SECRET)
        statement = SqliteTemplate("SELECT {} WHERE {}").build(SECRET, older)
        self.assertNotIn(SECRET, repr(statement))

    async def test_a_backend_without_its_hooks_builds_nothing(self) -> None:
        template: BaseSqlTemplate[t.Any] = BaseSqlTemplate("SELECT {}")
        for param in (1, SqlName("a")):
            with self.subTest(param):
                with self.assertRaises(NotImplementedError):
                    template.build(param)


class NameTestCase(ProjectTestCase):
    async def test_a_name_is_in_the_text_and_not_among_the_values(self) -> None:
        statement = SqliteTemplate("SELECT {} FROM {}").build(
            SqlName("a"), SqlName("t")
        )
        self.assertEqual(
            (statement.text, statement.values), ('SELECT "a" FROM "t"', ())
        )

    async def test_each_dialect_quotes_a_name_its_own_way(self) -> None:
        for cls, name, text in (
            (SqliteTemplate, 'a"b', 'SELECT "a""b"'),
            (SqliteTemplate, "x; DROP TABLE t; --", 'SELECT "x; DROP TABLE t; --"'),
            (SqliteTemplate, "{} ? :a '", 'SELECT "{} ? :a \'"'),
            (ConnectorTemplate, "a`b", "SELECT `a``b`"),
            (ConnectorTemplate, "10%", "SELECT `10%`"),
            (PsycopgTemplate, 'a"b', 'SELECT "a""b"'),
            (PsycopgTemplate, "10%", 'SELECT "10%%"'),
        ):
            with self.subTest(cls.__name__, name=name):
                self.assertEqual(cls("SELECT {}").build(SqlName(name)).text, text)

    async def test_a_nul_in_a_name_is_refused(self) -> None:
        for cls in (SqliteTemplate, PsycopgTemplate, ConnectorTemplate):
            with self.subTest(cls.__name__):
                with self.assertRaises(SqlStatementError) as caught:
                    cls("SELECT {}, {}").build(SECRET, SqlName("a\0b"))
                self.assertNotIn(SECRET, str(caught.exception))
                self.assertNotIn(SECRET, repr(caught.exception))

    async def test_a_nul_in_a_value_is_bound(self) -> None:
        self.assertEqual(SqliteTemplate("SELECT {}").build("a\0b").values, ("a\0b",))

    async def test_a_name_the_driver_cannot_carry_is_refused_by_its_hook(
        self,
    ) -> None:
        template = ConnectorTemplate("SELECT {}, {}")
        with self.assertRaises(SqlStatementError) as caught:
            template.build(SECRET, SqlName("a%s"))
        self.assertIs(caught.exception.sql, template)
        self.assertNotIn(SECRET, str(caught.exception))


class FragmentTestCase(ProjectTestCase):
    async def test_a_statement_is_a_fragment_between_two_spaces(self) -> None:
        older = ConnectorTemplate("age >= {}").build(18)
        names = ConnectorTemplate("SELECT name FROM users WHERE {} AND name <> {}")
        statement = names.build(older, "bee")
        self.assertEqual(
            statement.text,
            "SELECT name FROM users WHERE  age >= %s  AND name <> %s",
        )
        self.assertEqual(statement.values, (18, "bee"))

    async def test_the_values_of_nested_fragments_keep_their_order(self) -> None:
        adult = SqliteTemplate("a >= {}").build(18)
        named = SqliteTemplate("{} AND n = {}").build(adult, "bo")
        statement = SqliteTemplate("{}, {}, {}").build(0, named, 10)
        self.assertEqual(statement.text, "?,   a >= ?  AND n = ? , ?")
        self.assertEqual(statement.values, (0, 18, "bo", 10))

    async def test_a_fragment_used_twice_binds_its_values_twice(self) -> None:
        adult = SqliteTemplate("a >= {}").build(18)
        statement = SqliteTemplate("{} OR {}").build(adult, adult)
        self.assertEqual(statement.text, " a >= ?  OR  a >= ? ")
        self.assertEqual(statement.values, (18, 18))

    async def test_an_empty_fragment_adds_nothing_but_spaces(self) -> None:
        statement = SqliteTemplate("SELECT 1{}").build(SqliteTemplate("").build())
        self.assertEqual((statement.text, statement.values), ("SELECT 1  ", ()))

    async def test_a_statement_written_by_hand_is_a_fragment_too(self) -> None:
        hand: Statement[t.Any] = Statement("b = ?", (2,))
        statement = SqliteTemplate("a = {} AND {}").build(1, hand)
        self.assertEqual(
            (statement.text, statement.values), ("a = ? AND  b = ? ", (1, 2))
        )


class QueriesUnitTestCase(ProjectTestCase):
    app = ProjectFixture(DialectsProject)

    async def test_the_unit_gives_the_template_of_its_backend(self) -> None:
        for queries, cls in (
            (self.app.sqlite, SqliteTemplate),
            (self.app.psycopg, PsycopgTemplate),
            (self.app.connector, ConnectorTemplate),
        ):
            with self.subTest(cls.__name__):
                self.assertIsInstance(queries.create_template("SELECT 1"), cls)

    async def test_each_call_makes_a_template(self) -> None:
        queries = self.app.connector
        self.assertIsNot(
            queries.create_template("SELECT {}"),
            queries.create_template("SELECT {}"),
        )

    async def test_a_bad_text_is_refused(self) -> None:
        with self.assertRaises(SqlStatementError):
            self.app.connector.create_template("SELECT 'a'")

    async def test_a_unit_without_its_hook_gives_no_template(self) -> None:
        with self.assertRaises(NotImplementedError):
            self.app.bare.create_template("SELECT 1")

    async def test_an_addon_written_once_gives_the_statement_of_each_dialect(
        self,
    ) -> None:
        for queries, text in (
            (self.app.sqlite, 'SELECT "age" FROM "users" WHERE "name" = ?'),
            (self.app.psycopg, 'SELECT "age" FROM "users" WHERE "name" = %s'),
            (self.app.connector, "SELECT `age` FROM `users` WHERE `name` = %s"),
        ):
            with self.subTest(queries.name):
                statement = find_age(t.cast(BaseSqlQueriesUnit[t.Any], queries), "bee")
                self.assertEqual((statement.text, statement.values), (text, ("bee",)))


class RemovedTestCase(ProjectTestCase):
    async def test_the_reading_of_templates_is_gone(self) -> None:
        for module in ("scanner", "template", "data", "base"):
            with self.subTest(module):
                self.assertIsNone(
                    importlib.util.find_spec(f"ingot_sql.sql.queries.{module}")
                )
        for package, name in (
            (ingot_sql_queries, "SqlTemplateBuilder"),
            (ingot_sql_queries, "BaseSqlBuilder"),
            (ingot_sql_queries, "SqlSyntax"),
            (ingot_sql_queries, "SqlQuote"),
            (ingot_sql_aiosqlite, "SqliteTemplateBuilder"),
            (SqlConfigs, "SQL_KEEP_COMMENTS"),
        ):
            with self.subTest(name):
                self.assertFalse(hasattr(package, name))

    async def test_the_statements_are_public_from_the_sql_package(self) -> None:
        for name in ("BaseSqlTemplate", "SqlName", "SqlValue", "Statement"):
            with self.subTest(name):
                self.assertIn(name, ingot_sql_sql.__all__)


# What mypy refuses, checked by `make lint`: never called. Each `type: ignore`
# is a line that must be an error, else mypy reports the ignore unused.
class Mariadb(Connector):
    pass


class MariadbTemplate[RowType = tuple[t.Any, ...]](BaseSqlTemplate[Mariadb, RowType]):
    pass


def take_connector(statement: Statement[Connector, t.Any]) -> None:
    pass


def take_ages(statement: Statement[Connector, tuple[int]]) -> None:
    pass


def check_types(
    connector: BaseSqlQueriesUnit[Connector], psycopg: BaseSqlQueriesUnit[Psycopg]
) -> None:
    ages = ConnectorTemplate[tuple[int]]("SELECT age FROM users").build()
    t.assert_type(ages, Statement[Connector, tuple[int]])
    t.assert_type(find_age(psycopg, "bee"), Statement[Psycopg, tuple[int]])
    take_ages(ages)
    mariadb = MariadbTemplate("SELECT 1").build()
    take_connector(mariadb)
    where = ConnectorTemplate("SELECT 1 WHERE {}")
    where.build(mariadb)

    other = PsycopgTemplate("SELECT 1").build()
    take_connector(other)  # type: ignore[arg-type]
    where.build(other)  # type: ignore[arg-type]
    plain = ConnectorTemplate("SELECT 1").build()
    MariadbTemplate("SELECT 1 WHERE {}").build(plain)  # type: ignore[arg-type]
    names = ConnectorTemplate[tuple[str]]("SELECT name FROM t").build()
    take_ages(names)  # type: ignore[arg-type]
    take_connector(ConnectorTemplate("SELECT 1"))  # type: ignore[arg-type]
    take_connector("SELECT 1")  # type: ignore[arg-type]
    where.build(ConnectorTemplate("a = 1"))  # type: ignore[arg-type]
    where.build(object())  # type: ignore[arg-type]
    where.build(["a"])  # type: ignore[arg-type]


def check_crossed[A, B](a: BaseSqlQueriesUnit[A], b: BaseSqlQueriesUnit[B]) -> None:
    def take_b(statement: Statement[B, t.Any]) -> None:
        pass

    statement = a.create_template("SELECT 1").build()
    take_b(statement)  # type: ignore[arg-type]
    b.create_template("SELECT {}").build(statement)  # type: ignore[arg-type]
