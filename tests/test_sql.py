"""The templates, the statements and the errors of the core, no database."""

import pickle
import typing as t
import unittest

from ingot_sql.contrib.aiosqlite import SqliteTemplate
from ingot_sql.sql import (
    SqlDatabaseError,
    SqlIntegrityError,
    SqlStatementError,
    SqlTransientError,
    Statement,
)

from .dialects import ConnectorTemplate, PsycopgTemplate


class TemplateTestCase(unittest.TestCase):
    def test_what_could_move_a_placeholder_is_refused_when_made(self) -> None:
        for cls in (SqliteTemplate, PsycopgTemplate, ConnectorTemplate):
            for text in (
                "SELECT '{}'",
                "SELECT 'a'",
                'SELECT "a"',
                "SELECT `a`",
                "SELECT $1",
                "SELECT 1 -- {}",
                "SELECT /* {} */ 1",
                "SELECT 1\0",
                "SELECT {",
                "SELECT }",
                "SELECT {0}",
                "SELECT {name}",
                "SELECT {!r}",
                "SELECT {:d}",
                "SELECT {{}}",
                "SELECT {{",
                "SELECT }{",
            ):
                with self.subTest(cls.__name__, text=text):
                    with self.assertRaises(SqlStatementError):
                        cls(text)

    def test_a_digit_right_after_a_placeholder_is_refused(self) -> None:
        for backend in (SqliteTemplate, PsycopgTemplate, ConnectorTemplate):
            with self.subTest(backend), self.assertRaises(SqlStatementError):
                backend("SELECT {}1")
            backend("SELECT {} + 1, a1 = {}")

    def test_each_backend_refuses_what_its_driver_reads(self) -> None:
        for cls, marks in (
            (SqliteTemplate, ("[", "?", ":a", "@a", "#")),
            (ConnectorTemplate, ("#", "%")),
            (PsycopgTemplate, ("%",)),
        ):
            for mark in marks:
                with self.subTest(cls.__name__, mark=mark):
                    with self.assertRaises(SqlStatementError):
                        cls(f"SELECT {mark}")

    def test_what_a_driver_does_not_read_is_accepted(self) -> None:
        self.assertEqual(SqliteTemplate("SELECT 5 % 2").build().text, "SELECT 5 % 2")
        for text in ("SELECT a[1]", "SELECT x::int", "SELECT @a ? # b"):
            with self.subTest(text):
                self.assertEqual(PsycopgTemplate(text).build().text, text)
        for text in ("SELECT 5 - 2 / 1", "SELECT @a, [b], ? :c"):
            with self.subTest(text):
                self.assertEqual(ConnectorTemplate(text).build().text, text)

    def test_the_error_of_a_template_pickles(self) -> None:
        with self.assertRaises(SqlStatementError) as caught:
            SqliteTemplate("SELECT '{}'")
        copy = pickle.loads(pickle.dumps(caught.exception))
        self.assertIs(type(copy), SqlStatementError)
        self.assertEqual(str(copy), str(caught.exception))


class StatementTestCase(unittest.TestCase):
    def test_a_statement_written_by_hand_needs_no_values(self) -> None:
        statement: Statement[t.Any] = Statement("SELECT 1")
        self.assertEqual((statement.text, statement.values), ("SELECT 1", ()))

    def test_the_repr_of_a_statement_shows_its_text_and_no_value(self) -> None:
        statement: Statement[t.Any] = Statement("SELECT ?", ("s3cret",))
        self.assertIn("SELECT ?", repr(statement))
        self.assertNotIn("s3cret", repr(statement))

    def test_the_repr_of_a_template_shows_no_value_built_with_it(self) -> None:
        template = SqliteTemplate("SELECT {}")
        template.build("s3cret")
        self.assertNotIn("s3cret", repr(template))


class ErrorsTestCase(unittest.TestCase):
    def test_an_error_pickles_with_its_context(self) -> None:
        error = SqlStatementError.for_statement(
            "more than one row", SqliteTemplate("SELECT 1")
        )
        copy = pickle.loads(pickle.dumps(error))
        self.assertEqual(str(copy), str(error))
        self.assertIsInstance(copy.sql, SqliteTemplate)
        self.assertEqual(t.cast(SqliteTemplate, copy.sql).build().text, "SELECT 1")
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
        template = SqliteTemplate("SELECT 1")
        self.assertIs(SqlStatementError.for_statement("x", template).sql, template)
        error = SqlTransientError.for_code("the database is locked", "SQLITE_BUSY")
        self.assertEqual(
            (str(error), error.code), ("the database is locked", "SQLITE_BUSY")
        )

    def test_an_error_of_a_runner_holds_the_statement_and_shows_no_value(
        self,
    ) -> None:
        statement: Statement[t.Any] = Statement("SELECT ?", ("s3cret",))
        error = SqlStatementError.for_statement("rows are read", statement)
        self.assertIs(error.sql, statement)
        copy = pickle.loads(pickle.dumps(error))
        self.assertEqual((str(copy), copy.sql), (str(error), statement))
        for shown in (str(error), repr(error), str(copy), repr(copy)):
            self.assertNotIn("s3cret", shown)
