"""The statements and the errors of the core, no database."""

import dataclasses
import importlib.util
import pickle
import typing as t
import unittest

from ingot_sql import sql as ingot_sql_sql
from ingot_sql.contrib import aiosqlite as ingot_sql_aiosqlite
from ingot_sql.sql import (
    BoundStatement,
    SqlDatabaseError,
    SqlIntegrityError,
    SqlStatementError,
    SqlTransientError,
    Statement,
    statements,
)

from .dialects import Connector, Name

SECRET = "s3cret"


class StatementTestCase(unittest.TestCase):
    def test_a_statement_bound_twice_gives_two_bound_statements_of_one_text(
        self,
    ) -> None:
        by_name = Statement[Connector, str, int]("SELECT %s, %s")
        first = by_name.bind("a", 1)
        second = by_name.bind("b", 2)
        self.assertIsNot(first, second)
        self.assertIsInstance(first, BoundStatement)
        self.assertIsInstance(second, BoundStatement)
        self.assertEqual((first.text, first.values), ("SELECT %s, %s", ("a", 1)))
        self.assertEqual((second.text, second.values), ("SELECT %s, %s", ("b", 2)))

    def test_a_statement_without_values_binds_an_empty_tuple(self) -> None:
        bound = Statement[Connector]("SELECT 1").bind()
        self.assertEqual((bound.text, bound.values), ("SELECT 1", ()))

    def test_a_statement_keeps_its_text_as_given_and_reads_nothing_of_it(
        self,
    ) -> None:
        # two marks for one value, a mark in quotes, the text of another dialect
        for text in ("SELECT ?, ?", "SELECT '%s'", "SELECT $1", "", "x -- {} ; \0"):
            with self.subTest(text):
                statement = Statement[Connector, str](text)
                self.assertEqual(statement.text, text)
                bound = statement.bind("a")
                self.assertEqual((bound.text, bound.values), (text, ("a",)))

    def test_the_repr_shows_the_text(self) -> None:
        statement = Statement[Connector, str]("SELECT %s -- 'x'")
        self.assertIn("SELECT %s -- 'x'", repr(statement))

    def test_a_statement_is_no_dataclass(self) -> None:
        self.assertFalse(dataclasses.is_dataclass(Statement))

    def test_bind_checks_nothing_at_run_time(self) -> None:
        wrong = t.cast(t.Any, Statement[Connector, str, int]("SELECT %s, %s"))
        listed = ["not", "a", "value"]
        for values in ((1, "a"), (None, None), (listed, object()), (), (1, 2, 3)):
            with self.subTest(len(values)):
                bound = wrong.bind(*values)
                self.assertIsInstance(bound.values, tuple)
                self.assertEqual(len(bound.values), len(values))
                for given, kept in zip(values, bound.values, strict=True):
                    self.assertIs(kept, given)

    def test_a_value_of_any_driver_type_comes_out_as_given(self) -> None:
        bound = Statement[Connector, str, int, float, bytes, None]("x").bind(
            "a", 1, 1.5, b"{}", None
        )
        self.assertEqual(bound.values, ("a", 1, 1.5, b"{}", None))

    def test_a_statement_has_no_dict(self) -> None:
        statement = Statement[Connector]("SELECT 1")
        self.assertFalse(hasattr(statement, "__dict__"))
        with self.assertRaises(AttributeError):
            statement.other = 1  # type: ignore[attr-defined]


class BoundStatementTestCase(unittest.TestCase):
    def test_the_repr_shows_the_text_and_never_a_value(self) -> None:
        bound = Statement[Connector, str]("SELECT %s").bind(SECRET)
        self.assertIn("SELECT %s", repr(bound))
        self.assertNotIn(SECRET, repr(bound))
        made = BoundStatement[Connector](text="SELECT %s", values=(SECRET,))
        self.assertIn("SELECT %s", repr(made))
        self.assertNotIn(SECRET, repr(made))

    def test_it_has_no_dict(self) -> None:
        bound = BoundStatement[Connector](text="SELECT 1")
        self.assertFalse(hasattr(bound, "__dict__"))
        with self.assertRaises(AttributeError):
            bound.other = 1  # type: ignore[attr-defined]

    def test_it_is_a_dataclass_of_keywords_with_no_values_by_default(self) -> None:
        self.assertTrue(dataclasses.is_dataclass(BoundStatement))
        bound = BoundStatement[Connector](text="SELECT 1")
        self.assertEqual((bound.text, bound.values), ("SELECT 1", ()))
        with self.assertRaises(TypeError):
            BoundStatement("SELECT 1")  # type: ignore[call-arg]
        with self.assertRaises(TypeError):
            BoundStatement("SELECT 1", ())  # type: ignore[call-arg]

    def test_it_is_not_compared_by_its_fields(self) -> None:
        first = BoundStatement[Connector](text="SELECT 1")
        second = BoundStatement[Connector](text="SELECT 1")
        self.assertNotEqual(first, second)
        self.assertEqual(first, first)

    def test_it_is_not_frozen(self) -> None:
        bound = BoundStatement[Connector](text="SELECT 1")
        bound.text = "SELECT 2"
        bound.values = (1,)
        self.assertEqual((bound.text, bound.values), ("SELECT 2", (1,)))

    def test_it_pickles(self) -> None:
        bound = BoundStatement[Connector](text="SELECT %s", values=(1,))
        copy = pickle.loads(pickle.dumps(bound))
        self.assertEqual((copy.text, copy.values), ("SELECT %s", (1,)))


class ExportsTestCase(unittest.TestCase):
    def test_the_statements_are_public_from_the_sql_package(self) -> None:
        for name in ("BoundStatement", "Statement"):
            with self.subTest(name):
                self.assertIn(name, ingot_sql_sql.__all__)

    def test_each_lives_in_its_module(self) -> None:
        self.assertIs(statements.Statement, Statement)
        self.assertIs(statements.BoundStatement, BoundStatement)

    def test_the_templates_are_gone_with_no_alias_left(self) -> None:
        self.assertIsNone(importlib.util.find_spec("ingot_sql.sql.template"))
        for module, name in (
            (ingot_sql_sql, "BaseSqlTemplate"),
            (ingot_sql_sql, "SqlName"),
            (ingot_sql_sql, "SqlValue"),
            (ingot_sql_aiosqlite, "SqliteTemplate"),
            (ingot_sql_aiosqlite, "create_template"),
        ):
            with self.subTest(name):
                self.assertFalse(hasattr(module, name))
                self.assertNotIn(name, getattr(module, "__all__", ()))


class ErrorsTestCase(unittest.TestCase):
    def test_an_error_pickles_with_its_context(self) -> None:
        bound = BoundStatement[Connector](text="SELECT %s", values=(SECRET,))
        error = SqlStatementError.for_statement("rows are read", bound)
        copy = pickle.loads(pickle.dumps(error))
        self.assertIs(type(copy), SqlStatementError)
        self.assertEqual(str(copy), str(error))
        self.assertIsInstance(copy.sql, BoundStatement)
        self.assertEqual(copy.sql.text, "SELECT %s")
        named = SqlStatementError.for_name("a NUL in a name", Name("a"))
        copied = pickle.loads(pickle.dumps(named))
        self.assertEqual(str(copied), str(named))
        self.assertEqual(copied.sql.get_name(), "a")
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
        bound = BoundStatement[Connector](text="SELECT 1")
        self.assertIs(SqlStatementError.for_statement("x", bound).sql, bound)
        name = Name("a")
        by_name = SqlStatementError.for_name("y", name)
        self.assertIs(by_name.sql, name)
        self.assertEqual((str(by_name), by_name.args), ("y", ("y", name)))
        error = SqlTransientError.for_code("the database is locked", "SQLITE_BUSY")
        self.assertEqual(
            (str(error), error.code), ("the database is locked", "SQLITE_BUSY")
        )

    def test_the_error_of_a_table_is_for_its_name_and_for_table_is_gone(
        self,
    ) -> None:
        self.assertFalse(hasattr(SqlStatementError, "for_table"))

    def test_an_error_of_a_runner_holds_the_statement_and_shows_no_value(
        self,
    ) -> None:
        bound = BoundStatement[Connector](text="SELECT %s", values=(SECRET,))
        error = SqlStatementError.for_statement("rows are read", bound)
        self.assertIs(error.sql, bound)
        copy = pickle.loads(pickle.dumps(error))
        for shown in (str(error), repr(error), str(copy), repr(copy)):
            self.assertNotIn(SECRET, shown)
