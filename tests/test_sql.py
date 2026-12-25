"""The statements and the errors of the core, no database."""

import pickle
import typing as t
import unittest

from ingot_sql.sql import (
    BoundStatement,
    SqlDatabaseError,
    SqlIntegrityError,
    SqlStatementError,
    SqlTransientError,
    Statement,
)

from .dialects import Name, Numbered

SECRET = "s3cret"


class StatementTestCase(unittest.TestCase):
    def test_a_statement_keeps_its_text_as_given_and_reads_nothing_of_it(
        self,
    ) -> None:
        # two marks for one value, a mark in quotes, the text of another dialect
        for text in ("SELECT ?, ?", "SELECT '%s'", "SELECT $1", "", " x -- {} ; \0\n"):
            with self.subTest(text):
                bound = Statement[Numbered, str](text).bind("a")
                self.assertEqual((bound.text, bound.values), (text, ("a",)))

    def test_the_reprs_show_the_text_and_never_a_value(self) -> None:
        statement = Statement[Numbered, str]("SELECT $1")
        self.assertIn("SELECT $1", repr(statement))
        self.assertIn("SELECT $1", repr(statement.bind(SECRET)))
        self.assertNotIn(SECRET, repr(statement.bind(SECRET)))

    def test_both_are_cheap_to_make(self) -> None:
        # ADR 0023: a bound statement is made on every call
        params = t.cast(t.Any, BoundStatement).__dataclass_params__
        self.assertEqual(
            (params.slots, params.kw_only, params.eq, params.frozen),
            (True, True, False, False),
        )
        self.assertFalse(hasattr(Statement[Numbered](""), "__dict__"))


class ErrorsTestCase(unittest.TestCase):
    def test_an_error_tells_its_message_and_context_a_pickled_one_too(self) -> None:
        bound = BoundStatement[Numbered](text="SELECT $1", values=(SECRET,))
        name = Name("a")
        refused = SqlStatementError.for_statement("rows are read", bound)
        named = SqlStatementError.for_name("a NUL in a name", name)
        self.assertIs(refused.sql, bound)
        self.assertIs(named.sql, name)
        for error, message in ((refused, "rows are read"), (named, "a NUL in a name")):
            with self.subTest(message):
                copy = pickle.loads(pickle.dumps(error))
                self.assertIs(type(copy), SqlStatementError)
                self.assertIs(type(copy.sql), type(error.sql))
                for shown in (error, copy):
                    self.assertEqual(str(shown), message)
                    self.assertNotIn(SECRET, repr(shown))

    def test_an_error_of_a_database_keeps_its_code_a_pickled_one_too(self) -> None:
        for kind in (SqlDatabaseError, SqlIntegrityError, SqlTransientError):
            with self.subTest(kind.__name__):
                copy = pickle.loads(pickle.dumps(kind.for_code("refused", "1062")))
                self.assertIs(type(copy), kind)
                self.assertEqual((str(copy), copy.code), ("refused", "1062"))
