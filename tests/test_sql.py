"""The templates and the errors of the core, no database."""

import pickle
import typing as t
import unittest

from ingot_sql.sql import (
    Sql,
    SqlDatabaseError,
    SqlIntegrityError,
    SqlStatementError,
    SqlTransientError,
    Statement,
)


class SqlTestCase(unittest.TestCase):
    def test_the_values_are_out_of_the_repr_of_a_template(self) -> None:
        sql = Sql("SELECT uid FROM users WHERE password = {}", "s3cret")
        self.assertNotIn("s3cret", repr(sql))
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
