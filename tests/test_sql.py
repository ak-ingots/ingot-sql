"""The statements and the errors of the core, no database."""

import pickle
import typing as t
import unittest

from ingot_sql.contrib.aiosqlite import DefaultSqliteDatabase
from ingot_sql.sql import (
    Sql,
    SqlDatabaseError,
    SqlIntegrityError,
    SqlStatementError,
    SqlTransientError,
    Statement,
)


def compile(sql: Sql) -> Statement[t.Any]:
    return DefaultSqliteDatabase.__new__(DefaultSqliteDatabase).compile(sql)


class CompileTestCase(unittest.TestCase):
    def test_the_values_are_bound_in_their_order_across_fragments(self) -> None:
        adult = Sql("age >= {}", 18)
        query = Sql("SELECT name FROM users WHERE {} AND name LIKE {}", adult, "b%")
        self.assertEqual(
            compile(query),
            Statement(
                "SELECT name FROM users WHERE age >= ? AND name LIKE ?", (18, "b%")
            ),
        )

    def test_a_fragment_without_values_is_put_as_it_is(self) -> None:
        order = Sql("ORDER BY name")
        self.assertEqual(
            compile(Sql("SELECT name FROM users {}", order)).text,
            "SELECT name FROM users ORDER BY name",
        )

    def test_double_braces_are_the_braces_themselves(self) -> None:
        self.assertEqual(
            compile(Sql("SELECT '{{}}', {}", 1)), Statement("SELECT '{}', ?", (1,))
        )

    def test_a_statement_unfit_is_refused_before_the_driver(self) -> None:
        for sql in (
            Sql("SELECT {}"),
            Sql("SELECT {}", 1, 2),
            Sql("SELECT {0}", 1),
            Sql("SELECT {name}", 1),
            Sql("SELECT {!r}", 1),
            Sql("SELECT {:d}", 1),
            Sql("SELECT '{'"),
        ):
            with self.subTest(sql.text), self.assertRaises(SqlStatementError) as caught:
                compile(sql)
            self.assertIs(caught.exception.sql, sql)

    def test_the_text_is_escaped_as_the_driver_reads_it(self) -> None:
        class PercentDatabase(DefaultSqliteDatabase):
            @t.override
            def _escape_literal(self, text: str) -> str:
                if "%s" in text:
                    raise ValueError("a %s of the text, read as a placeholder")
                return text.replace("%", "%%")

        db = PercentDatabase.__new__(PercentDatabase)
        self.assertEqual(
            db.compile(Sql("SELECT 'a%' WHERE {}", Sql("n = {}", 1))).text,
            "SELECT 'a%%' WHERE n = ?",
        )
        sql = Sql("SELECT '%s', {}", 1)
        with self.assertRaises(SqlStatementError) as caught:
            db.compile(sql)
        self.assertEqual(
            (str(caught.exception), caught.exception.sql),
            ("a %s of the text, read as a placeholder", sql),
        )

    def test_the_values_are_out_of_the_representations(self) -> None:
        sql = Sql("SELECT uid FROM users WHERE password = {}", "s3cret")
        self.assertNotIn("s3cret", repr(sql))
        self.assertNotIn("s3cret", repr(compile(sql)))
        self.assertEqual(sql.values, ("s3cret",))


class ErrorsTestCase(unittest.TestCase):
    def test_an_error_pickles_with_its_context(self) -> None:
        error = SqlStatementError.for_statement("more than one row", Sql("SELECT 1"))
        copy = pickle.loads(pickle.dumps(error))
        self.assertEqual((str(copy), copy.sql.text), (str(error), "SELECT 1"))
        for database_error in (
            SqlDatabaseError.for_code("the database refused", "SQLITE_ERROR"),
            SqlIntegrityError.for_code("a constraint refused", "1062"),
            SqlTransientError.for_code("the database is locked", "40001"),
        ):
            with self.subTest(type(database_error).__name__):
                copied = pickle.loads(pickle.dumps(database_error))
                self.assertIs(type(copied), type(database_error))
                self.assertEqual(copied.args, database_error.args)

    def test_the_errors_tell_their_context(self) -> None:
        sql = Sql("SELECT 1")
        self.assertIs(SqlStatementError.for_statement("x", sql).sql, sql)
        error = SqlTransientError.for_code("the database is locked", "SQLITE_BUSY")
        self.assertEqual(
            (str(error), error.code), ("the database is locked", "SQLITE_BUSY")
        )
